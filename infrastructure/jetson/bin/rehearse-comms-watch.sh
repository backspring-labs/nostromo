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
# Each tick, comms-watch's OWN code runs (rehearsal/comms/judge.py, the one adapter): tick_state()
# advances its persisted state from the relay rows and the new harness log lines, and deliver() sends
# its outbox in order. The rows come from the REAL nostromo-relay-mentions, run against the throwaway
# Postgres, read before the log as the service reads them. Bounds are shortened for the rehearsal
# (BOUNDS, below); comms-watch's 30 s CLOCK_SLACK is unchanged.
#
# The seeds, in order, each to be detected within its bound and then to recover:
#   baseline       a mention, admitted and answered: healthy for 60 s, every mention matched and no
#                  work outstanding; then one tick with the relay unreadable: degraded, nothing posted
#   not_consuming  the stub agent stopped (SIGSTOP), then a mention: admitted, no turn finished. In its
#                  recovery, once the stub has answered, one tick with the relay unreadable: degraded,
#                  the incident still open, no recovery posted
#   not_receiving  the link deafened, then a mention: the relay holds it, the harness never hears it,
#                  and its pings go on, so it must NOT read unreachable. Recovery: hear, then drop the
#                  link so the harness reconnects and replays
#   unreachable    the harness container frozen (docker pause): no pings
# Each post the outbox delivers goes out with `buzz messages send` as a synthetic poster, mentioning
# the synthetic owner, and the failure and recovery posts are read back from the channel as the
# owner. ntfy is not exercised: a push would only go to a local file.
#
#   caffeinate -s -i rehearse-comms-watch.sh [--keep DIR] [--bin DIR]
#
# Under caffeinate: a Mac that sleeps mid-run invalidates every timer, and the run is stopped as invalid.
#
# Exit status: 0 when every seed was detected as its own state within its limit and recovered, each
# failure and recovery post was read back, and every degraded check held; 1 otherwise.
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
# One clock for everything judged: the Docker VM's, which stamps the relay's received_at and the
# harness's log lines, as the Spark's one clock stamps the journal and comms-watch's "now" in
# production. The Mac's clock is not it: in a run on 2026-12-20 the VM fell about 12 s behind the Mac
# within a minute, then resynced, which shortened every detection by the skew.
vm_now() { docker exec "$N-link" python3 -c 'import time, sys; print(time.time() if sys.argv[1:] else int(time.time()))' "$@"; }
skew() { local m v; m="$(date +%s)"; v="$(vm_now)"; echo $((m - v)); }
SKEW_START="$(skew)"
STARTED="$(vm_now)"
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
# The poster: each outbox text on stdin, the event id out, as the synthetic poster, mentioning the owner.
cat > "$T/post.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
docker run --rm -i --network "$N-back" --env-file "$T/poster.env" -v "$T/bin:/b:ro" "$PY_IMAGE" \\
  /b/buzz messages send --channel "$CHANNEL" --mention "$OWNER_PUB" --content - \\
  | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("accepted"), d; print(d["event_id"])'
EOF
chmod 700 "$T/post.sh"
judge() {  # [unreadable] -> one JSON summary from comms-watch's own tick; delivers its outbox
  # Ticks come every few seconds; the longest planned gap is about 15 s. A gap over 30 s means the
  # host itself was suspended (2026-12-20: the Mac slept lid-closed for 15 minutes mid-run, and every
  # timer was judged across the gap). That run is evidence of nothing, so it stops here. Run it under
  # `caffeinate -s -i`. The last tick is kept in a file: judge runs in a subshell.
  local tick_at last; tick_at="$(vm_now)"
  last="$(cat "$T/out/last_tick" 2>/dev/null || true)"
  if [[ -n "$last" ]] && (( tick_at - last > 30 )); then
    echo "the host was suspended for $((tick_at - last)) s at $(et "$last")" >> "$T/out/invalid"
    die "the host was suspended for $((tick_at - last)) s between two ticks; this run is invalid"
  fi
  echo "$tick_at" > "$T/out/last_tick"
  # The relay first, then the log, as the service reads them.
  local extra=()
  if [[ "${1:-}" == unreadable ]]; then
    extra=(--relay-unreadable)
  else
    echo "$AGENT_PUB" | NOSTROMO_RELAY_PG_CONTAINER="$N-pg" bash "$HERE/bin/nostromo-relay-mentions" > "$T/out/rows.jsonl" \
      || die "the relay query failed"
  fi
  hlog > "$T/out/harness.log"
  local out
  out="$(python3 "$CW/judge.py" --log "$T/out/harness.log" --rows "$T/out/rows.jsonl" --state "$T/out/state.json" \
    --started "$STARTED" --role "$AGENT_PUB" --owner "$OWNER_PUB" --post-cmd "$T/post.sh" \
    --push-log "$T/out/push.log" --bounds "$BOUNDS" --now "$(vm_now precise)" ${extra[@]+"${extra[@]}"} 2>>"$T/out/judge.log")" \
    || die "the judge failed (see judge.log)"
  # One JSON object, or the run stops: an unreadable tick must never read as an empty state.
  python3 -c 'import json,sys; json.loads(sys.argv[1])' "$out" 2>/dev/null || die "the judge printed no summary: $out"
  printf '%s\n' "$out"
}
field() { python3 -c 'import json,sys; v=json.loads(sys.argv[1]).get(sys.argv[2]); print("" if v is None else (json.dumps(v) if isinstance(v,(dict,list,bool)) else v))' "$1" "$2"; }
posted_ids() { python3 -c 'import json,sys; print(" ".join(p["id"] for p in json.loads(sys.argv[1])["posted"]))' "$1"; }
read_back() {  # event id -> "yes" if the owner reads it in the channel, from the poster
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
send() {  # content -> event id, as the owner, mentioning the agent
  cli owner messages send --channel "$CHANNEL" --mention "$AGENT_PUB" --content "$1" </dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("accepted"), d; print(d["event_id"])'
}
RESULTS="$T/out/results.jsonl"
: > "$RESULTS"; : > "$T/out/posts"
record() { python3 -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' "$@" >> "$RESULTS"; }
LAST=""   # the last tick's summary

# Tick until the role reads `want`. Every post the outbox delivers on the way is logged to
# $T/out/posts. Prints "<epoch> <ids posted on that tick, or ->"; returns 1 on timeout. Every state
# seen is listed in $T/out/seen.
await_state() {
  local want="$1" limit="$2" t0 now state ids
  t0="$(vm_now)"
  : > "$T/out/seen"
  while :; do
    LAST="$(judge)"; now="$(vm_now)"
    printf '%s\n' "$LAST" > "$T/out/last.json"
    state="$(field "$LAST" state)"; ids="$(posted_ids "$LAST")"
    echo "$state" >> "$T/out/seen"
    [[ -n "$ids" ]] && echo "$(et "$now") $state $ids" >> "$T/out/posts"
    if [[ "$state" == "$want" ]]; then echo "$now ${ids:--}"; return 0; fi
    (( now - t0 > limit )) && { echo "$now -"; return 1; }
    sleep 2
  done
}
stub_signal() {  # STOP|CONT the stub agent's process inside the harness container (never the helper itself)
  docker exec "$N-harness" python3 /cw/signal_proc.py "$1" stub_agent.py
}
et() { TZ=America/New_York date -r "$1" '+%H:%M:%S'; }
FAILED=0
# One tick with the relay unreadable. Expect `degraded`, nothing posted, and the incident as it was.
degraded_tick() {  # label, "open" or "none" (whether an incident should still be open after it)
  local label="$1" want_incident="$2" rec now state ids inc ok=yes
  rec="$(judge unreadable)"; now="$(vm_now)"
  state="$(field "$rec" state)"; ids="$(posted_ids "$rec")"; inc="$(field "$rec" incident)"
  [[ "$state" == degraded && -z "$ids" ]] || ok=no
  if [[ "$want_incident" == open ]]; then [[ -n "$inc" ]] || ok=no; else [[ -z "$inc" ]] || ok=no; fi
  say "degraded ($label): state $state, posted '${ids:-nothing}', incident ${inc:-none}: $ok"
  [[ "$ok" == yes ]] || FAILED=1
  record seed "degraded ($label)" seeded "$(et "$now")" detected "$(et "$now")" state "$state" \
    evidence "$(field "$rec" evidence)" posted "${ids:-nothing}" incident "${inc:-none}" pass "$ok"
}
seed() {  # name, seeded (epoch), want, limit, recovery command
  local name="$1" seeded="$2" want="$3" limit="$4" recover="$5" got det ids seen evidence pending
  got="$(await_state "$want" "$limit")" || true
  det="${got%% *}"; ids="${got#* }"
  seen="$(sort -u "$T/out/seen" | tr '\n' ' ')"
  LAST="$(cat "$T/out/last.json")"
  evidence="$(field "$LAST" evidence)"; pending="$(field "$LAST" pending)"
  local back=-
  if [[ "$ids" == - || "$(field "$LAST" state)" != "$want" ]]; then
    # Still recover, and wait for it, so the next seed starts from a healthy role.
    say "$name: NOT detected (or posted) within ${limit}s (states seen: $seen)"; FAILED=1
    det="$seeded"
  else
    back="$(read_back "${ids%% *}")"
    say "$name: detected at $(et "$det"), $((det - seeded)) s after the seed; posted ${ids%% *}, read back: $back"
    [[ "$back" == yes ]] || FAILED=1
  fi
  eval "$recover"
  local r rec_at rec_ids rback=-
  r="$(await_state healthy "$RECOVER")" || true
  rec_at="${r%% *}"; rec_ids="${r#* }"
  LAST="$(cat "$T/out/last.json")"
  if [[ "$(field "$LAST" state)" != healthy || "$rec_ids" == - ]]; then
    say "$name: did NOT recover (with a recovery post) within ${RECOVER}s"; FAILED=1
  else
    rback="$(read_back "${rec_ids%% *}")"
    say "$name: recovered at $(et "$rec_at"); recovery post ${rec_ids%% *}, read back: $rback"
    [[ "$rback" == yes ]] || FAILED=1
  fi
  record seed "$name" seeded "$(et "$seeded")" detected "$(et "$det")" after_s "$((det - seeded))" state "$want" \
    evidence "$evidence" pending_at_detection "$pending" posted "$back" recovered "$(et "${rec_at:-0}")" \
    recovery_posted "$rback" seen "$seen"
}

# 0. Baseline: a mention, admitted and answered; 60 s of healthy; every mention matched, nothing
# outstanding; then one tick with the relay unreadable, which must post nothing.
say "baseline: one mention, answered"
send "cw baseline $(rnd 4)" >/dev/null
for _ in $(seq 1 30); do grep -q '"event_ids"' "$T/out/turns.jsonl" 2>/dev/null && break; sleep 1; done
base_seen=""
base_t0="$(vm_now)"
while (( $(vm_now) - base_t0 < 60 )); do LAST="$(judge)"; base_seen+="$(field "$LAST" state) "; sleep 3; done
base_states="$(tr ' ' '\n' <<<"$base_seen" | grep -v '^$' | sort -u | tr '\n' ' ')"
b_pending="$(field "$LAST" pending)"; b_credits="$(field "$LAST" credits)"; b_out="$(field "$LAST" outstanding)"
b_posts="$(wc -l < "$T/out/posts" | tr -d ' ')"
say "baseline: states over 60 s: $base_states; mentions outstanding $b_pending, admissions unmatched $b_credits, work outstanding $b_out, posts $b_posts"
[[ "$base_states" == "healthy " && "$b_pending" == 0 && "$b_credits" == 0 && "$b_out" == false && "$b_posts" == 0 ]] || FAILED=1
record seed baseline seeded "$(et "$base_t0")" detected "-" state "$base_states" pending "$b_pending" \
  credits "$b_credits" outstanding "$b_out" posted "$b_posts"
degraded_tick "healthy role" none
LAST="$(judge)"
say "after the degraded tick: $(field "$LAST" state), posted '$(posted_ids "$LAST")'"
[[ "$(field "$LAST" state)" == healthy && -z "$(posted_ids "$LAST")" ]] || FAILED=1

# 1. not_consuming: the agent stopped, then a mention. Its recovery has one degraded tick first, once
# the stub has answered: that tick must not close the incident or post a recovery.
say "not_consuming: stopping the stub agent ($(stub_signal STOP) process), then a mention"
t="$(vm_now)"; send "cw not_consuming $(rnd 4)" >/dev/null
answered_after_cont() {
  stub_signal CONT >/dev/null
  for _ in $(seq 1 20); do hlog | grep -q 'agent_returned' && [[ "$(hlog | grep -c agent_returned)" -ge 2 ]] && break; sleep 1; done
  degraded_tick "open incident, stub answered" open
}
seed not_consuming "$t" not_consuming $((B_CONSUME + MARGIN + 5)) answered_after_cont

# 2. not_receiving: deafened, then a mention, with no wait: mentions are matched per channel, and the
# earlier admissions are already matched (measured: the pending count at detection is recorded).
say "not_receiving: deafening the link, then a mention"
docker kill -s TTIN "$N-link" >/dev/null; sleep 1
t="$(vm_now)"; send "cw not_receiving $(rnd 4)" >/dev/null
seed not_receiving "$t" not_receiving $((B_RECV + MARGIN)) \
  'docker kill -s TTOU "$N-link" >/dev/null; docker kill -s USR1 "$N-link" >/dev/null; sleep 2; docker kill -s USR2 "$N-link" >/dev/null'

# 3. unreachable: the harness frozen, so no ping.
say "unreachable: freezing the harness"
t="$(vm_now)"; docker pause "$N-harness" >/dev/null
seed unreachable "$t" unreachable $((B_UNREACH + MARGIN)) 'docker unpause "$N-harness" >/dev/null'

# 4. not_receiving again, within comms-watch's 30 s CLOCK_SLACK of an admission in the same channel:
# a mention answered, then the link deafened and a second mention 5 s after the first. Matching is
# per mention, so the earlier admission, already matched to its own mention, must not hide this one.
say "not_receiving within the slack: a mention answered, then deafened and a second mention 5 s later"
returned_before="$(hlog | grep -c agent_returned || true)"
t_first="$(vm_now)"; send "cw close-first $(rnd 4)" >/dev/null
for _ in $(seq 1 20); do [[ "$(hlog | grep -c agent_returned || true)" -gt "$returned_before" ]] && break; sleep 0.5; done
docker kill -s TTIN "$N-link" >/dev/null
while (( $(vm_now) - t_first < 5 )); do sleep 0.2; done
t="$(vm_now)"; send "cw close-second $(rnd 4)" >/dev/null
say "   the second mention went $((t - t_first)) s after the first"
seed "not_receiving (within the slack)" "$t" not_receiving $((B_RECV + MARGIN)) \
  'docker kill -s TTOU "$N-link" >/dev/null; docker kill -s USR1 "$N-link" >/dev/null; sleep 2; docker kill -s USR2 "$N-link" >/dev/null'

LAST="$(judge)"
f_pending="$(field "$LAST" pending)"; f_credits="$(field "$LAST" credits)"; f_undel="$(field "$LAST" undelivered)"
say "at the end: $(field "$LAST" state); mentions outstanding $f_pending, admissions unmatched $f_credits, outbox undelivered $f_undel; pushes $(wc -l < "$T/out/push.log" 2>/dev/null | tr -d ' ' || echo 0)"
record seed end state "$(field "$LAST" state)" pending "$f_pending" credits "$f_credits" undelivered "$f_undel"

if [[ -f "$T/out/invalid" ]]; then
  say "INVALID RUN: $(cat "$T/out/invalid")"; FAILED=1
fi
SKEW_END="$(skew)"
say "clock skew, Mac minus Docker VM: ${SKEW_START} s at the start, ${SKEW_END} s at the end"
record seed clock skew_start_s "$SKEW_START" skew_end_s "$SKEW_END"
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
  cp "$T/out/posts" "$T/out/state.json" "$KEEP/" 2>/dev/null || true
  cp "$T/out/push.log" "$T/out/judge.log" "$KEEP/" 2>/dev/null || true
  echo "   kept in $KEEP"
fi
exit $FAILED
