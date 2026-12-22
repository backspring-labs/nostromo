# shellcheck shell=bash
# How the comms-watch rehearsal judges a seed. Sourced by rehearse-comms-watch.sh, and by its tests, which
# supply their own clock, ticks and channel.
#
# The caller defines:
#   T, CW            the run's scratch directory, and this one
#   POSTER_PUB       the poster's key
#   vm_ms            the one clock, in ms: the Docker VM's, which stamps the relay and the harness's log
#   judge            one tick: a JSON summary on stdout, and a line in $T/out/ledger.jsonl under $PHASE
#   read_channel     the channel's messages, as the owner, on stdout
#   et, say, record  formatting an epoch, narrating, and writing a result row
FAILED=0
RECOVER=120      # seconds from removing the fault to the recovery's post
PHASE=""         # which part of the run a tick belongs to
LAST=""          # the last tick's summary
AT=0             # when await_state returned, in ms
EXPECT=()        # each phase, and the state it should have posted, for the check of the whole run

field() { python3 -c 'import json,sys; v=json.loads(sys.argv[1]).get(sys.argv[2]); print("" if v is None else (json.dumps(v) if isinstance(v,(dict,list,bool)) else v))' "$1" "$2"; }
posted_ids() { python3 -c 'import json,sys; print(" ".join(p["id"] for p in json.loads(sys.argv[1])["posted"]))' "$1"; }
et_ms() { et "$(( $1 / 1000 ))"; }
secs() { printf '%d.%d' "$(( $1 / 1000 ))" "$(( $1 % 1000 / 100 ))"; }

begin() {  # phase, and the state it should post (none: it should post nothing)
  PHASE="$1"; EXPECT+=(--expect "$1${2:+=$2}")
}
tick() {  # not in a subshell, so that a judge that dies ends the run
  judge "$@" > "$T/out/last.json"
  LAST="$(cat "$T/out/last.json")"
}
check() {  # checks.py's arguments: 1, and the run has failed, if it finds a problem
  read_channel > "$T/out/channel.json"
  if python3 "$CW/checks.py" "$@" --ledger "$T/out/ledger.jsonl" --channel "$T/out/channel.json" \
      --poster "$POSTER_PUB" > "$T/out/check.json"; then return 0; fi
  FAILED=1
  say "   POSTS NOT AS EXPECTED: $(cat "$T/out/check.json")"
  return 1
}

# Tick until the role reads `want` and its notification has been delivered, no later than `limit` seconds
# after `start`. The clock is read after the tick, so the time counted includes the delivery. The deadline
# comes first: a state that arrives late isn't accepted. Sets AT, and lists every state in $T/out/seen.
await_state() {  # want, start (ms), limit (s)
  local want="$1" start="$2" limit="$3" state
  : > "$T/out/seen"
  while :; do
    tick; AT="$(vm_ms)"
    state="$(field "$LAST" state)"
    echo "$state" >> "$T/out/seen"
    (( AT - start > limit * 1000 )) && return 1
    [[ "$state" == "$want" && -n "$(posted_ids "$LAST")" ]] && return 0
    sleep 2
  done
}

# One tick with the relay unreadable. Expect `degraded`, nothing posted, and the incident as it was.
degraded_tick() {  # label, "open" or "none" (whether an incident should still be open after it)
  local label="$1" want_incident="$2" now state ids inc ok=yes
  tick unreadable; now="$(vm_ms)"
  state="$(field "$LAST" state)"; ids="$(posted_ids "$LAST")"; inc="$(field "$LAST" incident)"
  [[ "$state" == degraded && -z "$ids" ]] || ok=no
  if [[ "$want_incident" == open ]]; then [[ -n "$inc" ]] || ok=no; else [[ -z "$inc" ]] || ok=no; fi
  say "degraded ($label): state $state, posted '${ids:-nothing}', incident ${inc:-none}: $ok"
  [[ "$ok" == yes ]] || FAILED=1
  record seed "degraded ($label)" at "$(et_ms "$now")" state "$state" \
    evidence "$(field "$LAST" evidence)" posted "${ids:-nothing}" incident "${inc:-none}" pass "$ok"
}

# A seed already made at `seeded`: detected within `limit` s of it, then recovered within RECOVER s of
# removing the fault, with exactly one failure post and one recovery post in the phase.
seed() {  # name, seeded (ms), want, limit (s), recovery command
  local name="$1" seeded="$2" want="$3" limit="$4" recover="$5"
  local detected=no recovered=no posts=no det after seen evidence pending removed rec_after
  if await_state "$want" "$seeded" "$limit"; then detected=yes; fi
  det="$AT"; after="$(secs $(( det - seeded )))"
  seen="$(sort -u "$T/out/seen" | tr '\n' ' ')"
  evidence="$(field "$LAST" evidence)"; pending="$(field "$LAST" pending)"
  if [[ "$detected" == yes ]]; then
    say "$name: detected and posted at $(et_ms "$det"), $after s after the seed (limit $limit s)"
  else
    # Still recover, and wait for it, so the next seed starts from a healthy role.
    say "$name: NOT detected within $limit s (stopped waiting at $after s; states seen: $seen)"; FAILED=1
  fi
  removed="$(vm_ms)"
  eval "$recover"
  if await_state healthy "$removed" "$RECOVER"; then recovered=yes; fi
  rec_after="$(secs $(( AT - removed )))"
  if [[ "$recovered" == yes ]]; then
    say "$name: recovered at $(et_ms "$AT"), $rec_after s after removing the fault (limit $RECOVER s)"
  else
    say "$name: did NOT recover within $RECOVER s"; FAILED=1
  fi
  if check phase --phase "$PHASE" --want "$want"; then posts=yes; fi
  say "$name: exactly one failure and one recovery posted, both read back: $posts ($(field "$(cat "$T/out/check.json")" ids))"
  record seed "$name" seeded "$(et_ms "$seeded")" detected "$detected" at "$(et_ms "$det")" after_s "$after" \
    limit_s "$limit" state "$want" evidence "$evidence" pending_at_detection "$pending" seen "$seen" \
    recovered "$recovered" recovered_at "$(et_ms "$AT")" recovered_after_s "$rec_after" \
    one_failure_one_recovery_read_back "$posts"
}
