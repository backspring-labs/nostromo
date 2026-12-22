#!/usr/bin/env bash
# The owner-link rehearsal, relay side: docs/specs/buzz-1-0-alignment.md §4, configurations C1–C6.
#
# Each configuration runs on its own FRESH, closed relay at the Jetson's pinned image, built here and
# thrown away. Synthetic identities only, generated for the run and never leaving its temporary
# directory: an admin (the relay's owner), an owner, two agents and an outsider. No crew or owner
# key, nothing on the Jetson, no crew unit, no Desktop. The agents run the crew's ACTUAL harness
# (buzz-acp and buzz, copied from the Spark and checked against its build record) with flags as the
# launcher passes them, over a model-free stub that reports usage and acts through the buzz CLI.
#
#   rehearse-owner-link.sh <C1..C6|all> [--keep DIR] [--bin DIR]
#
#   Exit status: 0 when every configuration asked for completed. `all` runs all six even if some
#   fail, and exits 1 if any did, naming them.
#
#   C1  direct members, untagged profiles, no link (today)
#   C2  membership removed: admitted through the owner's tag (ViaOwner), link recorded
#   C3  C2 plus profiles signed with the tag
#   C4  C3 plus an owner-signed kind:30177 per agent, runtime nostromo.spark/crew
#   C5  C4, then direct membership restored and the agents reconnected
#   C6  C1 plus the kind:30177: no link, untagged profiles, direct members
#
# Every configuration change goes through a supported path, as it would live: buzz-admin
# add-member/remove-member, the buzz CLI, or an event signed and posted to the relay's HTTP bridge.
# Database reads (psql in the throwaway container) verify; nothing writes the database by hand.
# The admin is a separate identity from the owner so that the owner can be removed and banned;
# in production the owner is also the relay's owner, which the evidence notes.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OL="$HERE/rehearsal/owner-link"
KEYS_DIR="$(cd "$HERE/../buzz/bin" && pwd)"
CONFIG="${1:-}"; shift || true
KEEP=""; BIN_SRC=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep) KEEP="${2:?}"; shift 2 ;;
    --bin)  BIN_SRC="${2:?}"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
case "$CONFIG" in C1|C2|C3|C4|C5|C6|all) ;; *) awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit 2 ;; esac
if [[ "$CONFIG" == all ]]; then
  # Every configuration runs even when one fails, and the run fails if any did: a configuration that
  # ended with an error measured nothing, so `all` must not read as a complete matrix.
  # OL_SELF stands in for this script in the tests; it is not for operators.
  SELF="${OL_SELF:-$0}"
  FAILED=()
  for c in C1 C2 C3 C4 C5 C6; do
    rc=0
    "$SELF" "$c" ${KEEP:+--keep "$KEEP"} ${BIN_SRC:+--bin "$BIN_SRC"} || rc=$?
    if (( rc != 0 )); then
      echo "== $c ended with an error (exit $rc)" >&2
      FAILED+=("$c")
    fi
  done
  if (( ${#FAILED[@]} )); then
    echo "== ${#FAILED[@]} of 6 configurations failed: ${FAILED[*]}" >&2
    exit 1
  fi
  echo "== all 6 configurations completed"
  exit 0
fi

die() {
  echo "rehearse-owner-link [$CONFIG]: $*" >&2
  for c in relay agentA agentB; do
    docker logs --tail 20 "${N:-none}-$c" 2>&1 | sed -E "s/\x1b\[[0-9;]*m//g; s/^/   $c| /" >&2 || true
  done
  exit 1
}
say() { echo "== $(date '+%H:%M:%S') [$CONFIG] $*"; }
docker info >/dev/null 2>&1 || die "Docker is not running"

lockval() { (source "$1" && eval "echo \$$2"); }
RELAY_IMAGE="ghcr.io/block/buzz@$(lockval "$HERE/buzz/upstream.lock" BUZZ_IMAGE_INDEX_DIGEST)"
RELAY_COMMIT="$(lockval "$HERE/buzz/upstream.lock" BUZZ_COMMIT)"
pin() { grep -oE "$1@sha256:[0-9a-f]{64}" "$HERE/buzz/compose.nostromo.yml" | head -1; }
PG_IMAGE="$(pin 'postgres:17-alpine')"; REDIS_IMAGE="$(pin 'redis:7-alpine')"
[[ -n "$PG_IMAGE" && -n "$REDIS_IMAGE" ]] || die "a pinned image is missing from compose.nostromo.yml"
PY_IMAGE="python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"  # as rehearse-b0.sh
RUNTIME="nostromo.spark/crew"   # a type no Desktop installs (strategy §3)
WS_WHEEL="websockets-14.1-cp312-cp312-manylinux_2_17_aarch64.manylinux2014_aarch64.whl"
WS_SHA256=9777564c0a72a1d457f0848977a1cbe15cfa75fa2f67ce267441e465717dcf1a

N="nostromo-ol-$CONFIG-$$"
T="$(mktemp -d "${TMPDIR:-/tmp}/rehearse-ol.XXXXXX")"
chmod 700 "$T"; mkdir -p "$T/bin" "$T/out" "$T/wheels"
cleanup() {
  for c in agentA agentB relay pg redis obs; do docker rm -f -v "$N-$c" >/dev/null 2>&1 || true; done
  docker network rm "$N-back" >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT

# --- binaries and the observer's one dependency -------------------------------------------------
if [[ -n "$BIN_SRC" ]]; then
  cp "$BIN_SRC"/{buzz,buzz-acp,buzz-build.sha256} "$T/bin/"; cp "$BIN_SRC/buzz-build.commit" "$T/bin/" 2>/dev/null || true
else
  scp -q nostromo@spark:/opt/nostromo/runtime/bin/{buzz,buzz-acp,buzz-build.sha256,buzz-build.commit} "$T/bin/" \
    || die "could not copy the crew's binaries from nostromo@spark"
fi
(cd "$T/bin" && grep -E ' (buzz|buzz-acp)$' buzz-build.sha256 | shasum -a 256 -c --quiet -) \
  || die "the binaries do not match the Spark's build record"
HARNESS_COMMIT="$(cat "$T/bin/buzz-build.commit" 2>/dev/null || echo unrecorded)"
WHEELS="${OL_WHEELS:-$HOME/.nostromo/cache/wheels}"
if [[ ! -f "$WHEELS/$WS_WHEEL" ]]; then
  mkdir -p "$WHEELS"
  docker run --rm -v "$WHEELS:/w" "$PY_IMAGE" pip download --quiet --no-deps --only-binary=:all: websockets==14.1 -d /w >/dev/null 2>&1 \
    || die "could not fetch the websockets wheel"
fi
[[ "$(shasum -a 256 "$WHEELS/$WS_WHEEL" | cut -d' ' -f1)" == "$WS_SHA256" ]] || die "the websockets wheel does not match its pinned hash"
cp "$WHEELS/$WS_WHEEL" "$T/wheels/"

# --- a fresh, closed relay ----------------------------------------------------------------------
genkey() { docker run --rm --entrypoint /usr/local/bin/buzz-admin "$RELAY_IMAGE" generate-key; }
keypair() {  # name -> $T/<name>.sec, $T/<name>.pub
  local k; k="$(genkey)"
  awk '/^Secret key:/{print $3}' <<<"$k" > "$T/$1.sec"
  awk '/^Public key:/{print $3}' <<<"$k" > "$T/$1.pub"
  [[ "$(wc -c <"$T/$1.pub" | tr -d ' ')" -ge 64 ]] || die "key generation failed for $1"
}
for k in relay admin owner agentA agentB outsider; do keypair "$k"; done
pub() { cat "$T/$1.pub"; }
rnd() { openssl rand -hex "$1"; }
PGPW="$(rnd 16)"; REDISPW="$(rnd 16)"
cat > "$T/relay.env" <<EOF
RELAY_URL=ws://relay:3000
RELAY_HOSTNAMES=relay:3000
BUZZ_DOMAIN=relay
BUZZ_MEDIA_BASE_URL=http://relay:3000/media
BUZZ_MEDIA_SERVER_DOMAIN=relay
BUZZ_BIND_ADDR=0.0.0.0:3000
BUZZ_HEALTH_PORT=8080
BUZZ_METRICS_PORT=9102
BUZZ_REQUIRE_AUTH_TOKEN=true
BUZZ_REQUIRE_RELAY_MEMBERSHIP=true
BUZZ_ALLOW_NIP_OA_AUTH=true
BUZZ_AUTO_MIGRATE=true
BUZZ_GIT_CONFORMANCE_PROBE=false
BUZZ_GIT_REPO_PATH=/data/git
RELAY_OWNER_PUBKEY=$(pub admin)
BUZZ_RELAY_PRIVATE_KEY=$(cat "$T/relay.sec")
BUZZ_GIT_HOOK_HMAC_SECRET=$(rnd 32)
DATABASE_URL=postgres://buzz:$PGPW@postgres:5432/buzz
REDIS_URL=redis://:$REDISPW@redis:6379
BUZZ_S3_ENDPOINT=http://minio:9000
BUZZ_S3_ADDRESSING_STYLE=path
BUZZ_S3_ACCESS_KEY=$(rnd 10)
BUZZ_S3_SECRET_KEY=$(rnd 20)
BUZZ_S3_BUCKET=buzz-media
RUST_LOG=buzz_relay=info,buzz_db=warn,buzz_auth=info,buzz_pubsub=warn
EOF
docker network create --internal "$N-back" >/dev/null
say "fresh relay ${RELAY_COMMIT:0:10} (closed, NIP-OA on); harness ${HARNESS_COMMIT:0:10}"
docker run -d --name "$N-pg" --network "$N-back" --network-alias postgres \
  -e POSTGRES_USER=buzz -e POSTGRES_DB=buzz -e POSTGRES_PASSWORD="$PGPW" "$PG_IMAGE" >/dev/null
docker run -d --name "$N-redis" --network "$N-back" --network-alias redis "$REDIS_IMAGE" redis-server --requirepass "$REDISPW" >/dev/null
wait_for() { local n="$1" what="$2"; shift 2; for _ in $(seq 1 "$n"); do "$@" >/dev/null 2>&1 && return 0; sleep 1; done; die "timed out waiting for $what"; }
wait_for 60 postgres docker exec "$N-pg" pg_isready -h 127.0.0.1 -U buzz -d buzz -q
docker run -d --name "$N-relay" --network "$N-back" --network-alias relay --env-file "$T/relay.env" "$RELAY_IMAGE" >/dev/null
relay_ready() { docker exec "$N-relay" bash -ec 'exec 3<>/dev/tcp/127.0.0.1/8080; printf "GET /_readiness HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n" >&3; grep -q "200 OK" <&3'; }
wait_for 120 "the relay's readiness" relay_ready
admin_cli() { docker exec --env-file "$T/relay.env" "$N-relay" /usr/local/bin/buzz-admin "$@"; }
psql_() { docker exec -i "$N-pg" psql -U buzz -d buzz -qAtX -v ON_ERROR_STOP=1 -c "$1"; }
for k in owner agentA agentB outsider; do admin_cli add-member --pubkey "$(pub "$k")" >/dev/null || die "add-member $k"; done

# The owner's NIP-OA tags for the agents: what mint-auth-tags.py makes for the crew (no conditions).
pyrun() {  # helper as an identity: pyrun <script> args... (sees /k nostr_keys, /s helpers, /t keys)
  docker run --rm --network "$N-back" -v "$KEYS_DIR:/k:ro" -v "$OL:/s:ro" -v "$T:/t" -e NOSTR_KEYS_DIR=/k "$PY_IMAGE" python3 "$@"
}
for a in agentA agentB; do pyrun /s/nostr_http.py authtag /t/owner.sec "$(pub $a)" > "$T/$a.tag"; done
cli() {  # cli <identity> [--tag] buzz-args...: the buzz CLI as that identity, straight to the relay
  local who="$1"; shift; local tagged=0; [[ "${1:-}" == "--tag" ]] && { tagged=1; shift; }
  local env=(-e BUZZ_RELAY_URL=http://relay:3000 -e "BUZZ_PRIVATE_KEY=$(cat "$T/$who.sec")")
  [[ $tagged == 1 ]] && env+=(-e "BUZZ_AUTH_TAG=$(cat "$T/$who.tag")")
  docker run --rm --network "$N-back" "${env[@]}" -v "$T/bin:/b:ro" "$PY_IMAGE" /b/buzz "$@"
}
jfield() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1]) or d.get("id") or "")' "$1"; }

CHANNEL="$(cli owner channels create --name ol-rehearsal --type stream --visibility private | jfield channel_id)" \
  || die "the owner could not create a channel"
[[ "$CHANNEL" =~ ^[0-9a-f-]{36}$ ]] || die "channel create returned no id"
for k in agentA agentB outsider; do cli owner channels add-member --channel "$CHANNEL" --pubkey "$(pub "$k")" >/dev/null || die "channel add $k"; done

# --- the configuration --------------------------------------------------------------------------
TAGGED_PROFILES=0; RECORDS=0; VIA_OWNER=0; RESTORE=0
case "$CONFIG" in
  C2) VIA_OWNER=1 ;;
  C3) VIA_OWNER=1; TAGGED_PROFILES=1 ;;
  C4) VIA_OWNER=1; TAGGED_PROFILES=1; RECORDS=1 ;;
  C5) VIA_OWNER=1; TAGGED_PROFILES=1; RECORDS=1; RESTORE=1 ;;
  C6) RECORDS=1 ;;
esac
for a in agentA agentB; do
  if [[ $TAGGED_PROFILES == 1 ]]; then cli "$a" --tag users set-profile --name "ol-$a" >/dev/null || die "tagged profile $a"
  else cli "$a" users set-profile --name "ol-$a" >/dev/null || die "profile $a"; fi
done
if [[ $RECORDS == 1 ]]; then
  for a in agentA agentB; do
    pyrun /s/nostr_http.py record http://relay:3000 /t/owner.sec "$(pub $a)" "ol-$a" "$RUNTIME" > "$T/out/record-$a.json" \
      || echo "   FINDING: the owner's kind:30177 for $a was refused: $(cat "$T/out/record-$a.json")"
  done
fi
if [[ $VIA_OWNER == 1 ]]; then
  for a in agentA agentB; do admin_cli remove-member --pubkey "$(pub $a)" >/dev/null || die "remove-member $a"; done
fi

# --- the harnesses ------------------------------------------------------------------------------
start_agent() {  # name: buzz-acp as the launcher runs it, over the stub
  local a="$1" other; [[ "$a" == agentA ]] && other=agentB || other=agentA
  docker run -d --name "$N-$a" --network "$N-back" \
    -e HOME=/tmp -e RUST_LOG=warn,buzz_acp=debug -e BUZZ_GIT_IDENTITY=user \
    -e BUZZ_RELAY_URL=http://relay:3000 -e "BUZZ_PRIVATE_KEY=$(cat "$T/$a.sec")" -e "BUZZ_AUTH_TAG=$(cat "$T/$a.tag")" \
    -e BUZZ_ACP_RELAY_OBSERVER=true -e BUZZ_BIN=/b/buzz \
    -v "$T/bin:/b:ro" -v "$OL:/s:ro" -v "$T/out:/out" "$PY_IMAGE" \
    /b/buzz-acp --relay-url ws://relay:3000 \
      --agent-command python3 --agent-args "/s/stub_agent.py,/out/turns-$a.jsonl,/out/actions-$a.jsonl" \
      --agent-owner "$(pub owner)" --respond-to allowlist --respond-to-allowlist "$(pub owner),$(pub $other)" \
      --allowed-respond-to owner-only,allowlist --session-title "ol-$a" \
      --multiple-event-handling queue --session-policy thread \
      --max-turn-duration 120 --idle-timeout 60 --max-turns-per-session 24 >/dev/null
}
hlog() { docker logs "$N-$1" 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g'; }
auths() { hlog "$1" | grep -cE 'NIP-42 auth(entication)? successful' || true; }
auths_over() { [[ "$(auths "$1")" -gt "$2" ]]; }
start_agent agentA; start_agent agentB
wait_for 90 "agentA to authenticate" auths_over agentA 0
wait_for 90 "agentB to authenticate" auths_over agentB 0
sleep 3
if [[ $RESTORE == 1 ]]; then
  say "C5: the links are recorded; restoring direct membership and reconnecting"
  for a in agentA agentB; do admin_cli add-member --pubkey "$(pub $a)" >/dev/null || die "add-member $a"; done
  for a in agentA agentB; do b="$(auths $a)"; docker restart "$N-$a" >/dev/null; wait_for 90 "$a to re-authenticate" auths_over "$a" "$b"; done
  sleep 3
fi

# The measurements follow (sourced, so a run is one file of state).
# shellcheck source=../rehearsal/owner-link/measure.sh
source "$OL/measure.sh"
