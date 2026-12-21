#!/usr/bin/env bash
# B0's first two conditions, measured on the Mac (plan §2.2): drop a role's relay connection while
# events addressed to it are published, restore it, and check what reached the agent.
#   1. Every event sent during the disconnection is received after the reconnect, exactly once.
#   2. A replayed event already processed does not start a second turn. The quiet reconnect must
#      show the replay happened: the link records every EVENT the relay sends the harness, and the
#      harness logs each duplicate it drops. With no replay seen, condition 2 is INCONCLUSIVE.
#
# It runs the crew's ACTUAL harness — buzz-acp and the buzz CLI copied from the Spark and checked
# against the Spark's own build record — against a FRESH relay at the Jetson's pinned image, in
# closed mode as production runs it. A stub agent stands in for the model: every prompt is logged
# and answered at once, so nothing is spent. Keys are generated for the run and never leave its
# temporary directory; no crew or owner key is used, nothing touches the Jetson or a crew unit.
#
#   rehearse-b0.sh [--cut drop|blackhole] [--handling steer|queue] [--keep DIR] [--bin DIR]
#
#   --cut       drop: the link closes the sockets (a peer reset, a lost route). Default.
#               blackhole: the link swallows bytes silently; the harness finds out by its own ping.
#   --handling  the harness's --multiple-event-handling: steer as the metered roles run, or queue as
#               Mother and Brett do. Default steer.
#   --keep DIR  copy the turn log, the run record, the verdict and the harness log there.
#   --bin DIR   use binaries already copied (DIR must hold buzz, buzz-acp and buzz-build.sha256).
#
# Exit status: 0 both pass, 1 a condition failed, 2 nothing failed but condition 2 is inconclusive.
#
# Topology: the harness's only network holds the link (a TCP proxy aliased `relay`), so cutting the
# link cuts the harness off while the relay and the harness both stay up. The publisher, as the
# synthetic owner, talks to the relay directly.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
B0="$HERE/rehearsal/b0"
CUT=drop; HANDLING=steer; KEEP=""; BIN_SRC=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --cut)      CUT="${2:?}"; shift 2 ;;
    --handling) HANDLING="${2:?}"; shift 2 ;;
    --keep)     KEEP="${2:?}"; shift 2 ;;
    --bin)      BIN_SRC="${2:?}"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
[[ "$CUT" == drop || "$CUT" == blackhole ]] || { echo "--cut is drop or blackhole" >&2; exit 2; }
[[ "$HANDLING" == steer || "$HANDLING" == queue ]] || { echo "--handling is steer or queue" >&2; exit 2; }
die() {
  echo "rehearse-b0: $*" >&2
  for c in relay harness link; do  # whatever exists by now, for the diagnosis
    docker logs --tail 25 "${N:-none}-$c" 2>&1 | sed -E "s/\x1b\[[0-9;]*m//g; s/^/   $c| /" >&2 || true
  done
  exit 1
}
say() { echo "== $(date '+%H:%M:%S') $*"; }
docker info >/dev/null 2>&1 || die "Docker is not running"

lockval() { (source "$1" && eval "echo \$$2"); }
RELAY_IMAGE="ghcr.io/block/buzz@$(lockval "$HERE/buzz/upstream.lock" BUZZ_IMAGE_INDEX_DIGEST)"
RELAY_COMMIT="$(lockval "$HERE/buzz/upstream.lock" BUZZ_COMMIT)"
pin() { grep -oE "$1@sha256:[0-9a-f]{64}" "$HERE/buzz/compose.nostromo.yml" | head -1; }
PG_IMAGE="$(pin 'postgres:17-alpine')"; REDIS_IMAGE="$(pin 'redis:7-alpine')"
[[ -n "$PG_IMAGE" && -n "$REDIS_IMAGE" ]] || die "a pinned image is missing from compose.nostromo.yml"
# No object storage: B0 needs none, and the relay starts without it once its git conformance probe,
# which writes there, is off. (The MinIO images pinned when this was written no longer pulled from
# quay.io; the relay now pins Silo, which this still doesn't start.)
# The harness, the stub and the link run here. Debian 13: glibc 2.41, new enough for binaries built
# on the Spark's Ubuntu 24.04 (glibc 2.39), and it has the Python the stub and the link need.
PY_IMAGE="python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"  # 3.12-slim-trixie, arm64+amd64

N="nostromo-b0-$$"
T="$(mktemp -d "${TMPDIR:-/tmp}/rehearse-b0.XXXXXX")"
chmod 700 "$T"; mkdir -p "$T/bin" "$T/out"
cleanup() {
  for c in harness link relay pg redis; do docker rm -f -v "$N-$c" >/dev/null 2>&1 || true; done
  docker network rm "$N-back" "$N-link" >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT

# --- the crew's binaries, as the Spark runs them ---------------------------------------------
if [[ -n "$BIN_SRC" ]]; then
  cp "$BIN_SRC"/{buzz,buzz-acp,buzz-build.sha256} "$T/bin/"
  cp "$BIN_SRC/buzz-build.commit" "$T/bin/" 2>/dev/null || true
else
  scp -q nostromo@spark:/opt/nostromo/runtime/bin/{buzz,buzz-acp,buzz-build.sha256,buzz-build.commit} "$T/bin/" \
    || die "could not copy the crew's binaries from nostromo@spark"
fi
(cd "$T/bin" && grep -E ' (buzz|buzz-acp)$' buzz-build.sha256 | shasum -a 256 -c --quiet -) \
  || die "the binaries do not match the Spark's build record"
HARNESS_COMMIT="$(cat "$T/bin/buzz-build.commit" 2>/dev/null || echo unrecorded)"
say "harness buzz-acp ${HARNESS_COMMIT:0:10} (checksums match the Spark's record); relay ${RELAY_COMMIT:0:10}"

# --- a fresh, closed relay --------------------------------------------------------------------
genkey() { docker run --rm --entrypoint /usr/local/bin/buzz-admin "$RELAY_IMAGE" generate-key; }
keypair() {  # name -> writes $T/<name>.sec, echoes the public key
  local k; k="$(genkey)"
  awk '/^Secret key:/{print $3}' <<<"$k" > "$T/$1.sec"
  awk '/^Public key:/{print $3}' <<<"$k"
}
RELAY_PUB="$(keypair relay)"; OWNER_PUB="$(keypair owner)"; AGENT_PUB="$(keypair agent)"
for k in relay owner agent; do [[ "$(wc -c <"$T/$k.sec")" -ge 64 ]] || die "key generation failed"; done
[[ ${#RELAY_PUB} -eq 64 && ${#OWNER_PUB} -eq 64 && ${#AGENT_PUB} -eq 64 ]] || die "unexpected generate-key output"
rnd() { openssl rand -hex "$1"; }
PGPW="$(rnd 16)"; REDISPW="$(rnd 16)"; S3K="$(rnd 10)"; S3S="$(rnd 20)"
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
RELAY_OWNER_PUBKEY=$OWNER_PUB
BUZZ_RELAY_PRIVATE_KEY=$(cat "$T/relay.sec")
BUZZ_GIT_HOOK_HMAC_SECRET=$(rnd 32)
DATABASE_URL=postgres://buzz:$PGPW@postgres:5432/buzz
REDIS_URL=redis://:$REDISPW@redis:6379
# Unreachable on purpose (see above); media is never touched.
BUZZ_S3_ENDPOINT=http://minio:9000
BUZZ_S3_ADDRESSING_STYLE=path
BUZZ_S3_ACCESS_KEY=$S3K
BUZZ_S3_SECRET_KEY=$S3S
BUZZ_S3_BUCKET=buzz-media
RUST_LOG=buzz_relay=info,buzz_db=warn,buzz_auth=info,buzz_pubsub=warn
EOF
printf 'BUZZ_RELAY_URL=http://relay:3000\nBUZZ_PRIVATE_KEY=%s\n' "$(cat "$T/owner.sec")" > "$T/owner.env"
printf 'BUZZ_PRIVATE_KEY=%s\n' "$(cat "$T/agent.sec")" > "$T/agent.env"

# Both networks are internal: nothing here reaches or is reachable from outside Docker.
docker network create --internal "$N-back" >/dev/null
docker network create --internal "$N-link" >/dev/null
say "starting a fresh relay at ${RELAY_IMAGE##*@} (closed: auth token and membership required)"
docker run -d --name "$N-pg" --network "$N-back" --network-alias postgres \
  -e POSTGRES_USER=buzz -e POSTGRES_DB=buzz -e POSTGRES_PASSWORD="$PGPW" "$PG_IMAGE" >/dev/null
docker run -d --name "$N-redis" --network "$N-back" --network-alias redis \
  "$REDIS_IMAGE" redis-server --requirepass "$REDISPW" >/dev/null
wait_for() {  # seconds description command...
  local n="$1" what="$2"; shift 2
  for _ in $(seq 1 "$n"); do "$@" >/dev/null 2>&1 && return 0; sleep 1; done
  die "timed out waiting for $what"
}
wait_for 60 postgres docker exec "$N-pg" pg_isready -h 127.0.0.1 -U buzz -d buzz -q
docker run -d --name "$N-relay" --network "$N-back" --network-alias relay --env-file "$T/relay.env" "$RELAY_IMAGE" >/dev/null
relay_ready() {
  docker exec "$N-relay" bash -ec 'exec 3<>/dev/tcp/127.0.0.1/8080; printf "GET /_readiness HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n" >&3; grep -q "200 OK" <&3'
}
wait_for 120 "the relay's readiness" relay_ready
docker exec --env-file "$T/relay.env" "$N-relay" /usr/local/bin/buzz-admin add-member --pubkey "$AGENT_PUB" >/dev/null \
  || die "add-member refused the synthetic agent"

owner() {  # buzz CLI as the synthetic owner, straight to the relay
  docker run --rm --network "$N-back" --env-file "$T/owner.env" -v "$T/bin:/b:ro" "$PY_IMAGE" /b/buzz "$@"
}
jget() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1]) or d.get("id") or "")' "$1"; }
CHANNEL="$(owner channels create --name b0-rehearsal --type stream --visibility private | jget channel_id)"
[[ "$CHANNEL" =~ ^[0-9a-f-]{36}$ ]] || die "channel create returned no id"
owner channels add-member --channel "$CHANNEL" --pubkey "$AGENT_PUB" >/dev/null || die "could not add the agent to the channel"

# --- the link and the harness -----------------------------------------------------------------
docker run -d --name "$N-link" --network "$N-link" --network-alias relay -v "$B0:/s:ro" -v "$T/out:/out" \
  "$PY_IMAGE" python3 -u /s/link_proxy.py 3000 "$N-relay" 3000 /out/wire.jsonl >/dev/null
docker network connect "$N-back" "$N-link"
# Flags as the launcher passes them to a metered role, less the persona and prompts, which a stub
# does not read. One worker, thread-scoped sessions, the owner admitted as the launcher admits it.
docker run -d --name "$N-harness" --network "$N-link" --env-file "$T/agent.env" \
  -e HOME=/tmp -e RUST_LOG=buzz_acp=debug -e BUZZ_GIT_IDENTITY=user \
  -v "$T/bin:/b:ro" -v "$B0:/s:ro" -v "$T/out:/out" "$PY_IMAGE" \
  /b/buzz-acp --relay-url ws://relay:3000 \
    --agent-command python3 --agent-args "/s/stub_agent.py,/out/turns.jsonl" \
    --agent-owner "$OWNER_PUB" --respond-to allowlist --respond-to-allowlist "$OWNER_PUB" \
    --session-title b0-stub --multiple-event-handling "$HANDLING" --session-policy thread \
    --max-turn-duration 120 --idle-timeout 60 --max-turns-per-session 12 >/dev/null
hlog() { docker logs "$N-harness" 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g'; }
auths() { hlog | grep -cE 'NIP-42 auth(entication)? successful' || true; }
turns() { [[ -f "$T/out/turns.jsonl" ]] && wc -l <"$T/out/turns.jsonl" | tr -d ' ' || echo 0; }
lines() { [[ -f "$1" ]] && wc -l <"$1" | tr -d ' ' || echo 0; }
dup_drops() { hlog | grep -c 'dropping duplicate event' || true; }
delivered() { [[ -f "$T/out/turns.jsonl" ]] && grep -c "$1" "$T/out/turns.jsonl" || true; }
# Predicates for wait_for: each re-reads its state on every poll.
auths_over() { [[ "$(auths)" -gt "$1" ]]; }
was_delivered() { [[ "$(delivered "$1")" -ge 1 ]]; }
wait_for 60 "the harness to authenticate" auths_over 0
sleep 3  # its subscriptions are written just after AUTH

send() {  # content [reply-to] -> event id
  local args=(messages send --channel "$CHANNEL" --mention "$AGENT_PUB" --content "$1")
  [[ -n "${2:-}" ]] && args+=(--reply-to "$2")
  owner "${args[@]}" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("accepted"), d; print(d["event_id"])'
}
mark() {  # phase -> the turn log's, the wire log's and the harness's duplicate-drop counts now
  python3 - "$T/out/run.json" "$1" "$(turns)" "$(lines "$T/out/wire.jsonl")" "$(dup_drops)" <<'PY'
import json, sys
p, k = sys.argv[1], sys.argv[2]
d = json.load(open(p))
for key, v in zip(("marks", "wire_marks", "dup_marks"), sys.argv[3:6]):
    d.setdefault(key, {})[k] = int(v)
json.dump(d, open(p, "w"))
PY
}

# --- the run ----------------------------------------------------------------------------------
say "baseline: one mention, one turn (cut=$CUT, handling=$HANDLING)"
BASE="$(send "b0 baseline $(rnd 4)")"
printf '{"baseline": "%s", "gap": [], "marks": {}, "cut": "%s", "handling": "%s"}' "$BASE" "$CUT" "$HANDLING" > "$T/out/run.json"
wait_for 60 "the baseline turn" was_delivered "$BASE"
sleep 3; mark baseline

A0="$(auths)"
case "$CUT" in drop) docker kill -s USR1 "$N-link" >/dev/null ;; blackhole) docker kill -s HUP "$N-link" >/dev/null ;; esac
say "link cut ($CUT); publishing five events addressed to the agent: three in the channel, two in the baseline's thread"
sleep 1
GAP=()
for i in 1 2 3; do GAP+=("$(send "b0 gap channel $i $(rnd 4)")"); done
for i in 4 5; do GAP+=("$(send "b0 gap thread $i $(rnd 4)" "$BASE")"); done
python3 - "$T/out/run.json" "${GAP[@]}" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["gap"] = sys.argv[2:]; json.dump(d, open(sys.argv[1], "w"))
PY
for g in "${GAP[@]}"; do echo "   sent ${g:0:16}"; done
sleep 2; mark cut
docker kill -s USR2 "$N-link" >/dev/null
say "link restored; waiting for the reconnect and the replay"
wait_for 120 "the harness to re-authenticate" auths_over "$A0"
all_in() { for g in "${GAP[@]}"; do was_delivered "$g" || return 1; done; }
for _ in $(seq 1 60); do all_in && break; sleep 1; done
sleep 10; mark restored

A1="$(auths)"
say "second cut with nothing new sent: a reconnect must not start a turn"
docker kill -s USR1 "$N-link" >/dev/null; sleep 3; docker kill -s USR2 "$N-link" >/dev/null
wait_for 120 "the second re-authentication" auths_over "$A1"
sleep 20; mark quiet

say "verdict"
set +e
python3 "$B0/verdict.py" "$T/out/turns.jsonl" "$T/out/run.json" "$T/out/wire.jsonl" > "$T/out/verdict.txt"
RC=$?
set -e
cat "$T/out/verdict.txt"
echo "   reconnects seen by the harness: $(( $(auths) - 1 ))"
if [[ -n "$KEEP" ]]; then
  mkdir -p "$KEEP"
  cp "$T/out/turns.jsonl" "$T/out/run.json" "$T/out/verdict.txt" "$KEEP/"
  cp "$T/out/wire.jsonl" "$KEEP/" 2>/dev/null || true
  # The relay's log is not kept. The harness's is, once it is shown to hold none of the run's keys.
  hlog > "$T/out/harness.log"
  for k in relay owner agent; do
    grep -qF "$(cat "$T/$k.sec")" "$T/out/harness.log" && die "the harness log holds the $k key; not kept"
  done
  cp "$T/out/harness.log" "$KEEP/"
  echo "   kept in $KEEP"
fi
exit $RC
