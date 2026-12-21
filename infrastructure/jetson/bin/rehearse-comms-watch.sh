#!/usr/bin/env bash
# comms-watch's seeded-failure rehearsal (B0 conditions 3-5; docs/specs/b0-health-signal.md §4 step 2).
# On the Mac, in Docker, never against the live relay, the Jetson or a crew unit.
#
# The topology is rehearse-b0.sh's: a fresh, closed relay at the Jetson's pin, Postgres and Redis at
# their pins, the crew's buzz-acp and buzz copied from the Spark and checked against its build record,
# the stub agent in place of a model, and the cuttable link as the harness's only route to the relay.
# Here the link runs with LINK_FILTER=1, so it can also deafen: keep the connection and its pings up,
# and swallow the relay's events.
#
# Each tick, comms-watch's OWN code judges the role (rehearsal/comms/judge.py): its Harness, evaluate,
# newest_for_role and step, fed the harness container's log and rows from the REAL
# nostromo-relay-mentions, run against the throwaway Postgres. Bounds are shortened for the rehearsal
# (BOUNDS, below); comms-watch's 30 s CLOCK_SLACK is unchanged.
#
# The seeds, in order, each to be detected within its bound and then to recover:
#   baseline       a mention, admitted and answered: healthy, and it stays healthy for 60 s
#   not_consuming  the stub agent stopped (SIGSTOP), then a mention: admitted, no turn finished
#   not_receiving  the link deafened, then a mention: the relay holds it, the harness never hears it,
#                  and its pings go on, so it must NOT read unreachable. Recovery: hear, then drop the
#                  link so the harness reconnects and replays
#   unreachable    the harness container frozen (docker pause): no pings
# Every post step() asks for is sent with `buzz messages send` as a synthetic poster, mentioning the
# synthetic owner, and read back from the channel as the owner. ntfy is not exercised here.
#
#   rehearse-comms-watch.sh [--keep DIR] [--bin DIR]
#
# Exit status: 0 when every seed was detected as its own state within its limit, recovered, and both
# posts were read back; 1 otherwise.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
B0="$HERE/rehearsal/b0"
CW="$HERE/rehearsal/comms"
KEEP=""; BIN_SRC=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep) KEEP="${2:?}"; shift 2 ;;
    --bin)  BIN_SRC="${2:?}"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
# unreachable, not_receiving, not_consuming, in seconds. The unreachable bound must exceed the
# harness's 30 s ping interval, or a healthy harness would read unreachable between two pings.
BOUNDS="45,20,30"
IFS=, read -r B_UNREACH B_RECV B_CONSUME <<<"$BOUNDS"
MARGIN=15      # polling, the harness's own timers, and the relay's write path
RECOVER=120    # each recovery must come within this

die() {
  echo "rehearse-comms-watch: $*" >&2
  for c in relay harness link; do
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
PY_IMAGE="python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"  # as rehearse-b0.sh

N="nostromo-cw-$$"
T="$(mktemp -d "${TMPDIR:-/tmp}/rehearse-cw.XXXXXX")"
chmod 700 "$T"; mkdir -p "$T/bin" "$T/out"
cleanup() {
  docker unpause "$N-harness" >/dev/null 2>&1 || true
  for c in harness link relay pg redis; do docker rm -f -v "$N-$c" >/dev/null 2>&1 || true; done
  docker network rm "$N-back" "$N-link" >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT

# --- the crew's binaries, as the Spark runs them -------------------------------------------------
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
say "harness buzz-acp ${HARNESS_COMMIT:0:10} (checksums match the Spark's record); relay ${RELAY_COMMIT:0:10}; bounds $BOUNDS s"

# --- a fresh, closed relay ----------------------------------------------------------------------
genkey() { docker run --rm --entrypoint /usr/local/bin/buzz-admin "$RELAY_IMAGE" generate-key; }
keypair() {
  local k; k="$(genkey)"
  awk '/^Secret key:/{print $3}' <<<"$k" > "$T/$1.sec"
  awk '/^Public key:/{print $3}' <<<"$k"
}
RELAY_PUB="$(keypair relay)"; OWNER_PUB="$(keypair owner)"; AGENT_PUB="$(keypair agent)"; POSTER_PUB="$(keypair poster)"
for k in relay owner agent poster; do [[ "$(wc -c <"$T/$k.sec")" -ge 64 ]] || die "key generation failed"; done
for p in "$RELAY_PUB" "$OWNER_PUB" "$AGENT_PUB" "$POSTER_PUB"; do [[ ${#p} -eq 64 ]] || die "unexpected generate-key output"; done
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
RELAY_OWNER_PUBKEY=$OWNER_PUB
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
for k in owner agent poster; do
  printf 'BUZZ_RELAY_URL=http://relay:3000\nBUZZ_PRIVATE_KEY=%s\n' "$(cat "$T/$k.sec")" > "$T/$k.env"
done
printf 'BUZZ_PRIVATE_KEY=%s\n' "$(cat "$T/agent.sec")" > "$T/agent-harness.env"

docker network create --internal "$N-back" >/dev/null
docker network create --internal "$N-link" >/dev/null
say "starting a fresh relay at ${RELAY_IMAGE##*@} (closed: auth token and membership required)"
docker run -d --name "$N-pg" --network "$N-back" --network-alias postgres \
  -e POSTGRES_USER=buzz -e POSTGRES_DB=buzz -e POSTGRES_PASSWORD="$PGPW" "$PG_IMAGE" >/dev/null
docker run -d --name "$N-redis" --network "$N-back" --network-alias redis \
  "$REDIS_IMAGE" redis-server --requirepass "$REDISPW" >/dev/null
wait_for() {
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
for p in "$AGENT_PUB" "$POSTER_PUB"; do
  docker exec --env-file "$T/relay.env" "$N-relay" /usr/local/bin/buzz-admin add-member --pubkey "$p" >/dev/null \
    || die "add-member refused a synthetic identity"
done

cli() {  # identity, then buzz CLI arguments; stdin passes through
  local who="$1"; shift
  docker run --rm -i --network "$N-back" --env-file "$T/$who.env" -v "$T/bin:/b:ro" "$PY_IMAGE" /b/buzz "$@"
}
jget() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1]) or d.get("id") or "")' "$1"; }
CHANNEL="$(cli owner channels create --name cw-rehearsal --type stream --visibility private </dev/null | jget channel_id)"
[[ "$CHANNEL" =~ ^[0-9a-f-]{36}$ ]] || die "channel create returned no id"
for p in "$AGENT_PUB" "$POSTER_PUB"; do
  cli owner channels add-member --channel "$CHANNEL" --pubkey "$p" </dev/null >/dev/null || die "could not add a member to the channel"
done

# --- the link (filtering) and the harness -------------------------------------------------------
docker run -d --name "$N-link" --network "$N-link" --network-alias relay -e LINK_FILTER=1 -v "$B0:/s:ro" \
  "$PY_IMAGE" python3 -u /s/link_proxy.py 3000 "$N-relay" 3000 >/dev/null
docker network connect "$N-back" "$N-link"
STARTED="$(date +%s)"
# The launcher's flags for a role, less the persona; idle and turn limits far above the bounds, so the
# harness's own timers never end a stuck turn before comms-watch sees it.
docker run -d --name "$N-harness" --network "$N-link" --env-file "$T/agent-harness.env" \
  -e HOME=/tmp -e RUST_LOG=warn,buzz_acp=debug -e BUZZ_GIT_IDENTITY=user \
  -v "$T/bin:/b:ro" -v "$B0:/s:ro" -v "$CW:/cw:ro" -v "$T/out:/out" "$PY_IMAGE" \
  /b/buzz-acp --relay-url ws://relay:3000 \
    --agent-command python3 --agent-args "/s/stub_agent.py,/out/turns.jsonl" \
    --agent-owner "$OWNER_PUB" --respond-to allowlist --respond-to-allowlist "$OWNER_PUB" \
    --session-title cw-stub --multiple-event-handling queue --session-policy thread \
    --max-turn-duration 1800 --idle-timeout 900 --max-turns-per-session 12 >/dev/null
hlog() { docker logs "$N-harness" 2>&1; }
authed() { hlog | sed -E 's/\x1b\[[0-9;]*m//g' | grep -qE 'NIP-42 auth(entication)? successful'; }
wait_for 60 "the harness to authenticate" authed
sleep 3

# --- judging, posting, reading back -------------------------------------------------------------
judge() {  # -> one JSON record from comms-watch's code
  hlog > "$T/out/harness.log"
  echo "$AGENT_PUB" | NOSTROMO_RELAY_PG_CONTAINER="$N-pg" bash "$HERE/bin/nostromo-relay-mentions" > "$T/out/rows.jsonl" \
    || die "the relay query failed"
  python3 "$CW/judge.py" --log "$T/out/harness.log" --started "$STARTED" --role "$AGENT_PUB" \
    --owner "$OWNER_PUB" --rows "$T/out/rows.jsonl" --state "$T/out/state.json" --bounds "$BOUNDS"
}
field() { python3 -c 'import json,sys; v=json.loads(sys.argv[1]).get(sys.argv[2]); print("" if v is None else v)' "$1" "$2"; }
post() {  # text -> the event id, posted as the synthetic poster, mentioning the owner only
  cli poster messages send --channel "$CHANNEL" --mention "$OWNER_PUB" --content - <<<"$1" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("accepted"), d; print(d["event_id"])'
}
read_back() {  # event id -> "yes" if the owner reads it in the channel, from the poster, with its text
  cli owner messages get --channel "$CHANNEL" --limit 50 </dev/null | python3 -c '
import json, sys
want, author = sys.argv[1], sys.argv[2]
data = json.load(sys.stdin)
rows = data if isinstance(data, list) else data.get("messages") or data.get("events") or []
for r in rows:
    if r.get("id") == want or r.get("event_id") == want:
        print("yes" if (r.get("pubkey") or r.get("author")) == author else "wrong-author"); break
else:
    print("no")' "$1" "$POSTER_PUB"
}
send() {  # content -> event id, as the owner, mentioning the agent, in a new thread
  cli owner messages send --channel "$CHANNEL" --mention "$AGENT_PUB" --content "$1" </dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("accepted"), d; print(d["event_id"])'
}
RESULTS="$T/out/results.jsonl"
: > "$RESULTS"
record() { python3 -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' "$@" >> "$RESULTS"; }

# Poll until the role reads `want`; every post step() asks for along the way is sent and read back.
# Prints "<epoch> <post event id or ->" for the first tick at `want`; returns 1 on timeout. Any state
# other than `want` or healthy seen meanwhile is recorded in $T/out/seen.
await_state() {
  local want="$1" limit="$2" t0 now rec state text id=-
  t0="$(date +%s)"
  : > "$T/out/seen"
  while :; do
    rec="$(judge)"; now="$(date +%s)"
    state="$(field "$rec" state)"; text="$(field "$rec" post)"
    echo "$state" >> "$T/out/seen"
    if [[ -n "$text" ]]; then id="$(post "$text")"; echo "$id $text" >> "$T/out/posts"; fi
    if [[ "$state" == "$want" ]]; then echo "$now $id"; return 0; fi
    (( now - t0 > limit )) && { echo "$now -"; return 1; }
    sleep 2
  done
}
stub_signal() {  # STOP|CONT the stub agent's process inside the harness container (never the helper itself)
  docker exec "$N-harness" python3 /cw/signal_proc.py "$1" stub_agent.py
}
et() { TZ=America/New_York date -r "$1" '+%H:%M:%S'; }
FAILED=0
seed() {  # name, how it was seeded (epoch), want, limit, recovery command
  local name="$1" seeded="$2" want="$3" limit="$4" recover="$5" got det did rec_at rec_id seen
  got="$(await_state "$want" "$limit")" || true
  det="${got%% *}"; did="${got##* }"
  seen="$(sort -u "$T/out/seen" | tr '\n' ' ')"
  local evidence; evidence="$(field "$(cat "$T/out/state.json")" evidence)"
  if [[ "$did" == - ]]; then
    say "$name: NOT detected within ${limit}s (states seen: $seen)"; FAILED=1
    record seed "$name" seeded "$(et "$seeded")" detected "-" state "$(field "$(cat "$T/out/state.json")" state)" \
      after_s "-" posted "-" seen "$seen"
    eval "$recover"; return
  fi
  local back; back="$(read_back "$did")"
  say "$name: detected at $(et "$det"), $((det - seeded)) s after the seed; posted $did, read back: $back"
  [[ "$back" == yes ]] || FAILED=1
  eval "$recover"
  local r; r="$(await_state healthy "$RECOVER")" || true
  rec_at="${r%% *}"; rec_id="${r##* }"
  local rback=-; [[ "$rec_id" != - ]] && rback="$(read_back "$rec_id")"
  if [[ "$(field "$(cat "$T/out/state.json")" state)" != healthy ]]; then
    say "$name: did NOT recover within ${RECOVER}s"; FAILED=1
  else
    say "$name: recovered at $(et "$rec_at"); recovery post $rec_id, read back: $rback"
    [[ "$rback" == yes ]] || FAILED=1
  fi
  record seed "$name" seeded "$(et "$seeded")" detected "$(et "$det")" after_s "$((det - seeded))" state "$want" \
    evidence "$evidence" posted "$back" recovered "$(et "${rec_at:-0}")" recovery_posted "$rback" seen "$seen"
}

# 0. Baseline: a mention, admitted and answered, and 60 s of healthy.
say "baseline: one mention, answered"
send "cw baseline $(rnd 4)" >/dev/null
for _ in $(seq 1 30); do grep -q '"event_ids"' "$T/out/turns.jsonl" 2>/dev/null && break; sleep 1; done
base_seen=""
base_t0="$(date +%s)"
while (( $(date +%s) - base_t0 < 60 )); do base_seen+="$(field "$(judge)" state) "; sleep 3; done
base_states="$(tr ' ' '\n' <<<"$base_seen" | grep -v '^$' | sort -u | tr '\n' ' ')"
say "baseline: states over 60 s: $base_states"
[[ "$base_states" == "healthy " ]] || FAILED=1
record seed baseline seeded "$(et "$base_t0")" detected "-" state "$base_states" posted "-" recovered "-"

# 1. not_consuming: the agent stopped, then a mention.
say "not_consuming: stopping the stub agent ($(stub_signal STOP) process), then a mention"
t="$(date +%s)"; send "cw not_consuming $(rnd 4)" >/dev/null
seed not_consuming "$t" not_consuming $((B_CONSUME + MARGIN + 5)) 'stub_signal CONT >/dev/null'

# 2. not_receiving: deafened, then a mention. The mention must be received more than comms-watch's
# 30 s CLOCK_SLACK after the last admission, or it reads as already received.
sleep 35
say "not_receiving: deafening the link, then a mention"
docker kill -s TTIN "$N-link" >/dev/null; sleep 1
t="$(date +%s)"; send "cw not_receiving $(rnd 4)" >/dev/null
seed not_receiving "$t" not_receiving $((B_RECV + MARGIN)) \
  'docker kill -s TTOU "$N-link" >/dev/null; docker kill -s USR1 "$N-link" >/dev/null; sleep 2; docker kill -s USR2 "$N-link" >/dev/null'

# 3. unreachable: the harness frozen, so no ping.
say "unreachable: freezing the harness"
t="$(date +%s)"; docker pause "$N-harness" >/dev/null
seed unreachable "$t" unreachable $((B_UNREACH + MARGIN)) 'docker unpause "$N-harness" >/dev/null'

say "results"
cat "$RESULTS"
# The deafened stretch must never have read unreachable: pings went on.
if python3 -c 'import json,sys
for l in open(sys.argv[1]):
    r=json.loads(l)
    if r["seed"]=="not_receiving" and "unreachable" in r.get("seen",""): sys.exit(1)' "$RESULTS"; then :; else
  say "not_receiving: the deafened harness read unreachable on the way"; FAILED=1
fi
docker logs "$N-link" 2>&1 | grep -E 'deafened|hearing' | sed 's/^/   link| /'
if [[ -n "$KEEP" ]]; then
  mkdir -p "$KEEP"
  hlog > "$T/out/harness.log"
  docker logs "$N-link" > "$T/out/link.log" 2>&1
  for k in relay owner agent poster; do
    for f in harness.log link.log; do grep -qF "$(cat "$T/$k.sec")" "$T/out/$f" && die "$f holds the $k key; not kept"; done
  done
  cp "$RESULTS" "$T/out/harness.log" "$T/out/link.log" "$T/out/turns.jsonl" "$KEEP/"
  cp "$T/out/posts" "$KEEP/" 2>/dev/null || true
  echo "   kept in $KEEP"
fi
exit $FAILED
