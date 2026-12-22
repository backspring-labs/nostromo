#!/usr/bin/env bash
# Rehearse the object-storage half of a relay upgrade on the Mac, against a real backup set.
#
# Relay 0.3.0 bundles Silo, a maintained MinIO fork, in place of MinIO (block/buzz #8023). Silo says it
# reuses a MinIO data volume in place (silo.pgsty.com/compatibility/migration/). This measures that
# on our own data, rather than trusting it:
#   1. The set's minio.tgz is restored into a throwaway volume.
#   2. The object inventory is read from the archive itself: every xl.meta outside .minio.sys is one
#      object.
#   3. The pinned Silo starts on the volume, with the set's own credentials. Upstream's minio-init
#      runs against it: an idempotent `mb` and `anonymous set none`.
#   4. Every object must be listed through S3 and read back whole, and the bucket must stay private.
#
# Nothing here touches the Jetson. The volume holds production media, so it lives only in throwaway
# containers with no published port, and is removed on exit. Credentials never reach argv or output.
#
# Usage: rehearse-object-store.sh <backup-dir>     images: the minio/minio-init pins in compose.nostromo.yml
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BK="${1:?usage: rehearse-object-store.sh <backup-dir>}"
BK="${BK%/}"
die() { echo "rehearse-object-store: $*" >&2; exit 1; }
say() { echo "== $*"; }

[[ -f "$BK/minio.tgz" && -f "$BK/secrets.env" && -f "$BK/SHA256SUMS" ]] || die "$BK has no minio.tgz or secrets.env"
(cd "$BK" && shasum -a 256 -c --quiet SHA256SUMS) || die "$BK fails its own checksums"
docker info >/dev/null 2>&1 || die "Docker is not running"
OVERLAY="$HERE/buzz/compose.nostromo.yml"
SERVER="$(awk '/^  minio:/{f=1;next} f&&/image:/{print $2; exit}' "$OVERLAY")"
CLIENT="$(awk '/^  minio-init:/{f=1;next} f&&/image:/{print $2; exit}' "$OVERLAY")"
TAR_IMAGE="$(grep -oE 'postgres:17-alpine@sha256:[0-9a-f]{64}' "$OVERLAY" | head -1)"
[[ "$SERVER" == *@sha256:* && "$CLIENT" == *@sha256:* ]] || die "minio images are not digest-pinned in $OVERLAY"
BUCKET="$(sed -n 's/^BUZZ_S3_BUCKET=//p' "$BK/buzz.env")"; BUCKET="${BUCKET:-buzz-media}"
say "backup $(basename "$BK"): server ${SERVER%%@*}, client ${CLIENT%%@*}, bucket $BUCKET"

N="nostromo-objrehearsal-$$"
TMP="$(mktemp -d)"; chmod 700 "$TMP"
cleanup() {
  docker rm -f -v "$N-silo" >/dev/null 2>&1 || true
  docker volume rm "$N-data" >/dev/null 2>&1 || true
  docker network rm "$N" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

# The credentials, as env files only: one for the server, one for the client's MC_HOST URL.
python3 -I - "$BK/secrets.env" "$TMP" "$N-silo" <<'PY'
import sys, urllib.parse, pathlib
env = {}
for line in pathlib.Path(sys.argv[1]).read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
user, secret = env.get("BUZZ_S3_ACCESS_KEY"), env.get("BUZZ_S3_SECRET_KEY")
if not user or not secret:
    sys.exit("secrets.env has no BUZZ_S3_ACCESS_KEY / BUZZ_S3_SECRET_KEY")
tmp = pathlib.Path(sys.argv[2])
(tmp / "server.env").write_text(f"MINIO_ROOT_USER={user}\nMINIO_ROOT_PASSWORD={secret}\n")
q = lambda s: urllib.parse.quote(s, safe="")
(tmp / "client.env").write_text(f"MC_HOST_local=http://{q(user)}:{q(secret)}@{sys.argv[3]}:9000\n")
PY
chmod 600 "$TMP"/*.env

say "inventory from the archive"
tar -tzf "$BK/minio.tgz" | sed 's|^\./||' | grep -E '/xl\.meta$' | grep -v '^\.minio\.sys/' \
  | sed 's|/xl\.meta$||' | sort > "$TMP/archive.keys"
ARCH_N="$(wc -l < "$TMP/archive.keys" | tr -d ' ')"
echo "   $ARCH_N objects; buckets: $(cut -d/ -f1 "$TMP/archive.keys" | sort -u | tr '\n' ' ')"
tar -xzOf "$BK/minio.tgz" ./.minio.sys/format.json 2>/dev/null \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("   format:", d.get("format"), d.get("xl",{}).get("version"), d.get("xl",{}).get("distributionAlgo"))' \
  || echo "   format.json not read"

say "restore into a throwaway volume"
docker network create "$N" >/dev/null
docker volume create "$N-data" >/dev/null
docker run --rm --entrypoint sh -v "$N-data:/data" -v "$BK:/bk:ro" "$TAR_IMAGE" -c 'tar -xzf /bk/minio.tgz -C /data'

say "start Silo on it"
t0="$(python3 -c 'import time; print(time.time())')"
docker run -d --name "$N-silo" --network "$N" --env-file "$TMP/server.env" -v "$N-data:/data" \
  "$SERVER" server /data --console-address ":9001" >/dev/null
for _ in $(seq 1 60); do docker exec "$N-silo" curl -fsS -o /dev/null http://127.0.0.1:9000/minio/health/live 2>/dev/null && break; sleep 1; done
docker exec "$N-silo" curl -fsS -o /dev/null http://127.0.0.1:9000/minio/health/live || { docker logs "$N-silo" 2>&1 | tail -20; die "Silo did not become healthy on the restored volume"; }
echo "   healthy after $(python3 -c "import time; print(f'{time.time()-$t0:.1f}s')")"
docker logs "$N-silo" 2>&1 | grep -iE 'error|fatal|corrupt|unformatted|heal' | head -5 | sed 's/^/   log: /' || true

mc() { docker run --rm --network "$N" --env-file "$TMP/client.env" "$CLIENT" "$@"; }

say "upstream's minio-init, against existing data"
mc mb --ignore-existing "local/$BUCKET" | sed 's/^/   /'
mc anonymous set none "local/$BUCKET" | sed 's/^/   /'

say "every object listed and read back through S3"
mc ls --recursive --json local/ > "$TMP/ls.json"
python3 -c '
import json, sys
for line in open(sys.argv[1]):
    d = json.loads(line)
    if d.get("type") == "file":
        print(d["key"])
' "$TMP/ls.json" | sort > "$TMP/s3.keys"
S3_N="$(wc -l < "$TMP/s3.keys" | tr -d ' ')"
echo "   listed $S3_N objects"
if ! diff -q "$TMP/archive.keys" "$TMP/s3.keys" >/dev/null; then
  echo "   archive-only: $(comm -23 "$TMP/archive.keys" "$TMP/s3.keys" | wc -l | tr -d ' ')  s3-only: $(comm -13 "$TMP/archive.keys" "$TMP/s3.keys" | wc -l | tr -d ' ')"
  comm -3 "$TMP/archive.keys" "$TMP/s3.keys" | head -5 | sed 's/^/   differs: /'
  die "the S3 listing doesn't match the archive's inventory"
fi
echo "   ok: the listing matches the archive's inventory"
READ=0
while IFS= read -r key; do
  mc cat "local/$key" | shasum -a 256 >/dev/null || die "could not read $key"
  READ=$((READ + 1))
done < "$TMP/s3.keys"
echo "   ok: read back $READ of $S3_N objects whole"
POLICY="$(mc anonymous get "local/$BUCKET" 2>&1 | tail -1)"
echo "   anonymous access on $BUCKET: $POLICY"
[[ "$POLICY" == *"none"* || "$POLICY" == *"private"* ]] || die "bucket $BUCKET is not private"
say "object-store rehearsal passed"
