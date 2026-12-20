#!/usr/bin/env bash
# Rehearse the rollback configuration on the Mac, against a real backup set, before an upgrade relies on it.
#
# Rolling back an upgrade means the relay at the set's own pin (its upstream.lock) on the set's data,
# with the object storage the repo pins NOW. Since relay 0.3.0 that's Silo, because MinIO's images no
# longer pull from Quay, so a rollback that needed them would fail. This brings up exactly that
# configuration as a throwaway Compose project:
#   upstream compose.yml at the set's commit (its sha256 checked against the set's lock)
#   + the repo's compose.nostromo.yml (object storage) + the set's buzz.env and secrets.env
#   + a rehearsal overlay: no published ports, an internal network, the production host name.
# It restores the set's database and object volume, and shows that the relay reads objects through
# its own path. A synthetic member, added to the throwaway database only, downloads every media blob
# and thumbnail through GET /media with Blossom auth, and each download must hash to its name.
#
# Nothing here touches the Jetson. The restored copy is production data, so it lives only in
# containers on an internal network with no published port, removed on exit. No crew or owner key
# is used.
#
# Usage: rehearse-rollback.sh <backup-dir> [--bin DIR]
#   --bin DIR  the crew's linux `buzz` CLI and buzz-build.sha256 (default: copied from nostromo@spark)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BK="${1:?usage: rehearse-rollback.sh <backup-dir> [--bin DIR]}"; BK="${BK%/}"; shift
BIN_SRC=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bin) BIN_SRC="${2:?}"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
die() {
  echo "rehearse-rollback: $*" >&2
  [[ -n "${P:-}" ]] && dc logs --tail 15 relay minio 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g; s/^/   | /' >&2 || true
  exit 1
}
say() { echo "== $(date '+%H:%M:%S') $*"; }
lockval() { (source "$1" && eval "echo \$$2"); }

for f in postgres.dump minio.tgz git.tgz redis.tgz buzz.env secrets.env upstream.lock SHA256SUMS; do
  [[ -f "$BK/$f" ]] || die "$BK has no $f"
done
(cd "$BK" && shasum -a 256 -c --quiet SHA256SUMS) || die "$BK fails its own checksums"
docker info >/dev/null 2>&1 || die "Docker is not running"
COMMIT="$(lockval "$BK/upstream.lock" BUZZ_COMMIT)"
INDEX="$(lockval "$BK/upstream.lock" BUZZ_IMAGE_INDEX_DIGEST)"
COMPOSE_SHA="$(lockval "$BK/upstream.lock" SHA256_COMPOSE_YML)"
grep -q "^BUZZ_IMAGE=ghcr.io/block/buzz@${INDEX}$" "$BK/buzz.env" || die "the set's buzz.env doesn't name its own lock's image"
HOSTNAME_="$(sed -n 's/^RELAY_HOSTNAMES=//p' "$BK/buzz.env" | cut -d, -f1)"
[[ -n "$HOSTNAME_" ]] || die "the set's buzz.env has no RELAY_HOSTNAMES"
PY_IMAGE="python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"  # 3.12-slim-trixie
TAR_IMAGE="$(grep -oE 'postgres:17-alpine@sha256:[0-9a-f]{64}' "$HERE/buzz/compose.nostromo.yml" | head -1)"

P="nostromo-rollback-$$"
T="$(mktemp -d "${TMPDIR:-/tmp}/rehearse-rollback.XXXXXX")"; chmod 700 "$T"; mkdir -p "$T/bin" "$T/out"
dc() {
  docker compose -p "$P" --project-directory "$T" --env-file "$T/buzz.env" --env-file "$T/secrets.env" \
    -f "$T/compose.yml" -f "$T/compose.nostromo.yml" -f "$T/compose.rehearsal.yml" "$@"
}
cleanup() {
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  docker rm -f "$P-front" >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT
say "rollback target: relay ${COMMIT:0:10} from set $(basename "$BK"), object storage as the repo pins it now"

# --- the configuration ------------------------------------------------------------------------
gh api "repos/block/buzz/contents/deploy/compose/compose.yml?ref=$COMMIT" -H 'Accept: application/vnd.github.raw' > "$T/compose.yml"
[[ "$(shasum -a 256 "$T/compose.yml" | cut -d' ' -f1)" == "$COMPOSE_SHA" ]] || die "upstream compose.yml at ${COMMIT:0:10} doesn't match the set's lock"
cp "$HERE/buzz/compose.nostromo.yml" "$T/"
cp "$BK/buzz.env" "$BK/secrets.env" "$T/"; chmod 600 "$T"/*.env
cat > "$T/compose.rehearsal.yml" <<'EOF'
# Rehearsal only: nothing published, nothing reachable, nothing reaching out.
services:
  relay:
    ports: !reset []
networks:
  buzz-net:
    internal: true
EOF
IMAGES="$(dc config --images | sort -u)"
echo "$IMAGES" | sed 's/^/   image: /'
echo "$IMAGES" | grep -q "ghcr.io/block/buzz@${INDEX}" || die "the rollback configuration doesn't run the set's relay image"
for img in $(echo "$IMAGES" | grep -v '^caddy'); do
  docker image inspect "$img" >/dev/null 2>&1 || docker pull -q "$img" >/dev/null 2>&1 \
    || die "the rollback configuration needs $img, which is neither present nor pullable"
done
echo "   ok: every image is present or pullable; none of them is Quay's MinIO"
echo "$IMAGES" | grep -q 'quay.io/minio' && die "the rollback configuration still names Quay's MinIO"

# --- the data ---------------------------------------------------------------------------------
say "restore the set: database, and the object, git and redis volumes"
dc create postgres redis minio minio-init relay >/dev/null 2>&1 || die "could not create the rehearsal project"
vol() { docker volume ls -q --filter "label=com.docker.compose.project=$P" --filter "label=com.buzz.volume=$1"; }
for v in minio git redis; do
  [[ -n "$(vol $v)" ]] || die "no $v volume in the rehearsal project"
  docker run --rm --entrypoint sh -v "$(vol $v):/data" -v "$BK:/bk:ro" "$TAR_IMAGE" -c "tar -xzf /bk/$v.tgz -C /data"
done
dc up -d --wait postgres >/dev/null
PGU="$(sed -n 's/^POSTGRES_USER=//p' "$T/buzz.env")"; PGU="${PGU:-buzz}"
PGD="$(sed -n 's/^POSTGRES_DB=//p' "$T/buzz.env")"; PGD="${PGD:-buzz}"
dc exec -T postgres pg_restore -U "$PGU" -d "$PGD" --exit-on-error < "$BK/postgres.dump" || die "pg_restore failed"
sql() { dc exec -T postgres psql -U "$PGU" -d "$PGD" -qAtX -c "$1"; }
echo "   database: schema $(sql 'select max(version) from _sqlx_migrations where success'), events $(sql 'select count(*) from events')"

say "start the old relay on it"
t0="$(python3 -c 'import time; print(time.time())')"
dc up -d --wait relay >/dev/null || die "the rollback configuration did not become healthy"
echo "   relay healthy after $(python3 -c "import time; print(f'{time.time()-$t0:.1f}s')"), running $(docker inspect --format '{{.Config.Image}}' "$(dc ps -q relay)" | sed 's/.*@//' | cut -c1-19)"
dc logs relay 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g' | grep -iE 'conformance|probe' | tail -2 | cut -c1-200 | sed 's/^/   relay: /' || true
NET="$(docker network ls -q --filter "label=com.docker.compose.project=$P" | head -1)"

# --- a synthetic member reads through the relay -----------------------------------------------
if [[ -n "$BIN_SRC" ]]; then cp "$BIN_SRC"/{buzz,buzz-build.sha256} "$T/bin/"
else scp -q nostromo@spark:/opt/nostromo/runtime/bin/{buzz,buzz-build.sha256} "$T/bin/" || die "could not copy the crew's buzz CLI"; fi
(cd "$T/bin" && grep -E ' buzz$' buzz-build.sha256 | shasum -a 256 -c --quiet -) || die "the buzz CLI doesn't match its build record"
KEYS="$(docker run --rm --entrypoint /usr/local/bin/buzz-admin "ghcr.io/block/buzz@${INDEX}" generate-key)"
SYN_PUB="$(awk '/^Public key:/{print $3}' <<<"$KEYS")"
printf 'BUZZ_PRIVATE_KEY=%s\nBUZZ_RELAY_URL=http://%s\n' "$(awk '/^Secret key:/{print $3}' <<<"$KEYS")" "$HOSTNAME_" > "$T/syn.env"
chmod 600 "$T/syn.env"
dc exec -T relay /usr/local/bin/buzz-admin add-member --pubkey "$SYN_PUB" >/dev/null || die "add-member refused the synthetic member"
echo "   synthetic member ${SYN_PUB:0:12}… added to the throwaway database only"
# The relay binds a community by Host, so the reader must arrive as $HOSTNAME_ on port 80, as
# production arrives through Caddy. A TCP forwarder holds that name on the internal network.
cat > "$T/front.py" <<'PY'
import socket, sys, threading
def pipe(a, b):
    try:
        while (d := a.recv(65536)):
            b.sendall(d)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
srv = socket.create_server(("0.0.0.0", 80))
while True:
    c, _ = srv.accept()
    u = socket.create_connection((sys.argv[1], 3000))
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
PY
RELAY_IP="$(docker inspect --format "{{(index .NetworkSettings.Networks \"$(docker network inspect --format '{{.Name}}' "$NET")\").IPAddress}}" "$(dc ps -q relay)")"
docker run -d --name "$P-front" --network "$NET" --network-alias "$HOSTNAME_" -v "$T/front.py:/front.py:ro" \
  "$PY_IMAGE" python3 -u /front.py "$RELAY_IP" >/dev/null

say "read every media blob and thumbnail through GET /media"
# The relay serves a blob only when its community holds the blob's sidecar (_meta/<community>/<sha>.json);
# the sidecar is authoritative. So the list is every blob and thumbnail with a sidecar, and a blob
# without one is an orphan the relay refuses by design, reported apart.
tar -tzf "$BK/minio.tgz" | sed 's|^\./||; s|/xl\.meta$||' > "$T/keys"
grep -E '^[^/]+/[0-9a-f]{64}(\.[a-z0-9]+|\.thumb\.jpg)$' "$T/keys" | sed 's|^[^/]*/||' | sort > "$T/blobs"
grep -E '^[^/]+/_meta/[0-9a-f-]{36}/[0-9a-f]{64}\.json$' "$T/keys" | sed -E 's|.*/([0-9a-f]{64})\.json$|\1|' | sort -u > "$T/sidecars"
grep -F -f "$T/sidecars" "$T/blobs" > "$T/media.list" || true
ORPHANS="$(grep -v -F -f "$T/sidecars" "$T/blobs" | tr '\n' ' ')"
TOTAL="$(wc -l < "$T/media.list" | tr -d ' ')"
[[ "$TOTAL" -gt 0 ]] || die "the set holds no media blobs with a sidecar to read"
echo "   $TOTAL objects with a sidecar ($(wc -l < "$T/sidecars" | tr -d ' ') sidecars); orphans without one: ${ORPHANS:-none}"
OK=0; BAD=""
while IFS= read -r name; do
  if docker run --rm --network "$NET" --env-file "$T/syn.env" -v "$T/bin:/b:ro" -v "$T/out:/out" "$PY_IMAGE" \
       /b/buzz media get "$name" -o "/out/$name" >/dev/null 2>"$T/err"; then
    if [[ "$name" == *.thumb.jpg ]]; then
      [[ -s "$T/out/$name" ]] && OK=$((OK + 1)) || BAD="$BAD $name(empty)"
    else
      got="$(shasum -a 256 "$T/out/$name" | cut -d' ' -f1)"
      [[ "$got" == "${name%%.*}" ]] && OK=$((OK + 1)) || BAD="$BAD $name(hash)"
    fi
  else
    BAD="$BAD $name($(tail -1 "$T/err" | cut -c1-80))"
  fi
done < "$T/media.list"
echo "   read $OK of $TOTAL through the relay (blobs hash to their names; thumbnails non-empty)"
[[ -z "$BAD" ]] || die "not read:$BAD"
say "rollback rehearsal passed: relay ${COMMIT:0:10} serves the set's objects from the repo's object storage"
