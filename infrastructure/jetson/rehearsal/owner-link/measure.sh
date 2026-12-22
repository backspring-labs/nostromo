# The owner-link rehearsal’s measurements. Sourced by bin/rehearse-owner-link.sh once the
# configuration is applied and both harnesses have authenticated; it shares that script’s state.
# Each result is one JSON line in $T/out/results.jsonl: {"config", "measure", "value", "reading"}.
# Revocation runs last, because it removes and then bans the synthetic owner.

# OL_ONLY=<section,...> runs only those sections: state delivery dms usage observe effects restart revoke.
want() { [[ -z "${OL_ONLY:-}" || ",$OL_ONLY," == *",$1,"* ]]; }
R() {  # measure value reading
  python3 - "$CONFIG" "$1" "$2" "$3" >> "$T/out/results.jsonl" <<'PY'
import json, sys
c, m, v, r = sys.argv[1:]
print(json.dumps({"config": c, "measure": m, "value": v, "reading": r}, ensure_ascii=False))
PY
  printf '   %-28s %-10s %s\n' "$1" "$2" "${3:0:150}"
}
A="$(pub agentA)"; B="$(pub agentB)"; O="$(pub owner)"; X="$(pub outsider)"
send() {  # identity channel content [mention] [reply-to] -> event id
  local who="$1" ch="$2" content="$3" args=()
  [[ -n "${4:-}" ]] && args+=(--mention "$4")
  [[ -n "${5:-}" ]] && args+=(--reply-to "$5")
  cli "$who" messages send --channel "$ch" --content "$content" "${args[@]+"${args[@]}"}" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("event_id","") if d.get("accepted") else "")'
}
delivered() { [[ -f "$T/out/turns-$1.jsonl" ]] && grep -q "$2" "$T/out/turns-$1.jsonl"; }
acted() { [[ -f "$T/out/actions-$1.jsonl" ]] && grep -q "\"$2\"" "$T/out/actions-$1.jsonl" && grep "\"$2\"" "$T/out/actions-$1.jsonl" | grep -q "$3"; }
action_rc() {  # agent verb token -> the rc of that action’s (last) CLI call, or "none"
  python3 - "$T/out/actions-$1.jsonl" "$2" "$3" <<'PY'
import json, sys
path, verb, token = sys.argv[1:]
rc = "none"
try:
    for line in open(path):
        r = json.loads(line)
        if r.get("verb") != verb or token not in json.dumps(r.get("args")):
            continue
        if "results" in r:
            rc = str(r["results"][-1].get("rc"))
        elif "send" in r:
            rc = str(r["send"].get("rc"))
        elif r.get("phase") == "post":
            rc = str(r.get("rc"))
        elif "error" in r:
            rc = r["error"]
except FileNotFoundError:
    pass
print(rc)
PY
}
action_out_id() {  # agent verb token [send|send_late] -> the event id the action’s send returned
  python3 - "$T/out/actions-$1.jsonl" "$2" "$3" "${4:-send}" <<'PY'
import json, sys
path, verb, token, which = sys.argv[1:]
out = ""
try:
    for line in open(path):
        r = json.loads(line)
        if r.get("verb") != verb or token not in json.dumps(r.get("args")):
            continue
        for part in [*(r.get("results") or []), r.get(which) or {}]:
            try:
                d = json.loads(part.get("out") or "{}")
                out = d.get("event_id") or out
            except ValueError:
                pass
except FileNotFoundError:
    pass
print(out)
PY
}
until_true() { local n="$1"; shift; for _ in $(seq 1 "$n"); do "$@" && return 0; sleep 1; done; return 1; }
owner_messages() { cli owner messages get --channel "$1" --limit 100 2>/dev/null || echo '[]'; }
has_message() {  # channel author content-substring -> 0 if the owner can read it
  owner_messages "$1" | python3 -c 'import json,sys
a, s = sys.argv[1], sys.argv[2]
d = json.load(sys.stdin)
msgs = d if isinstance(d, list) else d.get("messages", [])
sys.exit(0 if any(m.get("pubkey") == a and s in (m.get("content") or "") for m in msgs) else 1)' "$2" "$3"
}

link_of() { psql_ "select coalesce(encode(agent_owner_pubkey,'hex'),'') from users where encode(pubkey,'hex')='$1'"; }
count_q() {  # identity filter -> count, or "error"
  local q; q="$(pyrun /s/nostr_http.py query http://relay:3000 "/t/$1.sec" "$2" 2>/dev/null || true)"
  python3 -c 'import json,sys
try:
    d = json.loads(sys.argv[1]); b = d.get("body"); print(len(b) if isinstance(b, list) else "error:" + str(d.get("status")))
except Exception: print("error")' "$q"
}

if want state; then
say "state"
for a in agentA agentB; do
  l="$(link_of "$(pub $a)")"
  R "link:$a" "$([[ "$l" == "$O" ]] && echo owner || { [[ -z "$l" ]] && echo none || echo other; })" "users.agent_owner_pubkey=${l:0:12}"
done
MEMBERS="$(admin_cli list-members 2>/dev/null || true)"
for a in agentA agentB; do
  R "member:$a" "$(grep -q "$(pub $a)" <<<"$MEMBERS" && echo yes || echo no)" "buzz-admin list-members"
done
if [[ $RECORDS == 1 ]]; then
  for a in agentA agentB; do
    R "record:$a" "$(python3 -c 'import json,sys; print("accepted" if json.load(open(sys.argv[1]))["status"]<300 else "refused")' "$T/out/record-$a.json")" \
      "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["status"], d["body"][:120])' "$T/out/record-$a.json")"
  done
  q="$(pyrun /s/nostr_http.py query http://relay:3000 /t/owner.sec "[{\"kinds\":[30177],\"authors\":[\"$O\"]}]" 2>/dev/null || true)"
  R "record:readback" "$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); b=d.get("body"); print(len(b) if isinstance(b,list) else "error")' "$q" 2>/dev/null || echo error)" "the owner’s kind:30177 records read back"
fi

fi
if want delivery; then
say "channel delivery, both ways"
M1="$(send owner "$CHANNEL" "ol m1 OL:REPLY:$CHANNEL:r1" "$A")"
until_true 60 delivered agentA "$M1"; R "deliver:owner->A" "$(delivered agentA "$M1" && echo yes || echo no)" "mention ${M1:0:12} in agentA’s turn log"
until_true 30 acted agentA REPLY r1 || true
R "reply:A->channel" "$(action_rc agentA REPLY r1)" "agentA’s buzz messages send rc (0 = accepted)"
until_true 20 has_message "$CHANNEL" "$A" "ol reply r1" || true
R "read:owner<-A" "$(has_message "$CHANNEL" "$A" "ol reply r1" && echo yes || echo no)" "the owner reads agentA’s channel reply"
M2="$(send owner "$CHANNEL" "ol m2 OL:THREAD:$CHANNEL:$M1:t1 OL:REACT:$M1 OL:MEM:m1" "$A")"
until_true 60 delivered agentA "$M2" || true
until_true 30 acted agentA MEM m1 || true
R "thread:A" "$(action_rc agentA THREAD t1)" "agentA’s thread reply rc"
R "react:A" "$(action_rc agentA REACT "$M1")" "agentA’s reaction rc"
R "mem-set:A" "$(action_rc agentA MEM m1)" "agentA’s buzz mem set (NIP-AE core memory) rc"
M3="$(send owner "$CHANNEL" "ol m3 OL:MENTION:$CHANNEL:$B:x1" "$A")"
until_true 60 acted agentA MENTION x1 || true
AB="$(action_out_id agentA MENTION x1)"
until_true 60 delivered agentB "${AB:-none}" || true
R "deliver:A->B channel" "$([[ -n "$AB" ]] && delivered agentB "$AB" && echo yes || echo no)" "agentA’s mention ${AB:0:12} in agentB’s turn log"

fi
if want dms; then
say "DMs"
DM_OA="$(cli owner dms open --pubkey "$A" | jfield dm_id || true)"
sleep 8   # let agentA subscribe to the new DM channel: the harness does on the membership notification
D1="$( [[ -n "$DM_OA" ]] && send owner "$DM_OA" "ol d1 OL:REPLY:$DM_OA:d1" || true)"
D1M="$( [[ -n "$DM_OA" ]] && send owner "$DM_OA" "ol d1m OL:REPLY:$DM_OA:d1m" "$A" || true)"
until_true 60 delivered agentA "${D1M:-none}" || true
R "dm:owner->A plain" "$([[ -n "$D1" ]] && delivered agentA "$D1" && echo yes || echo no)" "DM ${D1:0:12}, no mention, sent 8 s after opening, in agentA’s turn log"
R "dm:owner->A mention" "$([[ -n "$D1M" ]] && delivered agentA "$D1M" && echo yes || echo no)" "DM ${D1M:0:12} with agentA mentioned, in agentA’s turn log"
until_true 30 acted agentA REPLY d1 || true
until_true 30 acted agentA REPLY d1m || true
R "dm:A->owner" "$(action_rc agentA REPLY d1m)" "agentA’s reply in the DM (rc)"
M4="$(send owner "$CHANNEL" "ol m4 OL:DM:$B:d2" "$A")"
until_true 60 acted agentA DM d2 || true
AD="$(action_out_id agentA DM d2)"; AD2="$(action_out_id agentA DM d2 send_late)"
until_true 30 delivered agentB "${AD2:-none}" || true
R "dm:A->B plain, at once" "$([[ -n "$AD" ]] && delivered agentB "$AD" && echo yes || echo no)" "agentA’s DM ${AD:0:12}, no mention, sent right after opening, in agentB’s turn log"
R "dm:A->B mention, 8s" "$([[ -n "$AD2" ]] && delivered agentB "$AD2" && echo yes || echo no)" "agentA’s DM ${AD2:0:12}, agentB mentioned, sent 8 s later, in agentB’s turn log"
SIB="$(hlog agentB | { grep -iE 'sibling' || true; } | tail -3 | cut -c1-220 | tr '\n' ' ')"
R "siblings:B-log" "$([[ -n "$SIB" ]] && echo logged || echo silent)" "${SIB:-no sibling line in agentB’s journal}"

fi
if want usage; then
say "usage accounting (NIP-AM kind:44200)"
sleep 5
F44="[{\"kinds\":[44200],\"#p\":[\"$O\"]}]"   # the relay serves kind:44200 only to #p=self
R "44200:owner-reads" "$(count_q owner "$F44")" "kind:44200 with #p=owner, read as the owner"
R "44200:outsider-reads" "$(count_q outsider "$F44")" "the same query as a non-owner member"
for a in agentA agentB; do
  R "44200:$a-refusals" "$(hlog $a | grep -c 'NIP-AM: publish failed' || true)" "$(hlog $a | grep -m1 'NIP-AM' | cut -c1-160)"
done

fi
if want observe; then
say "live observation (NIP-AO kind:24200), owner and outsider subscribed for 30s"
OBS() {  # identity: subscribe as it to kind:24200 addressed to it. The relay closes a 24200 REQ
  # whose filters aren't all #p=self ("p-gated events require #p matching your pubkey").
  python3 -c 'import json,sys; print(json.dumps([{"kinds":[24200],"#p":[sys.argv[1]]}]))' \
    "$(pub "$1")" > "$T/obs-$1.filters"
  docker run -d --name "$N-obs-$1" --network "$N-back" -v "$KEYS_DIR:/k:ro" -v "$OL:/s:ro" -v "$T:/t" -v "$T/wheels:/w:ro" \
    -e NOSTR_KEYS_DIR=/k -e "WHO=$1" "$PY_IMAGE" \
    sh -c 'pip install --quiet --no-index /w/*.whl >/dev/null 2>&1 && python3 /s/observer.py ws://relay:3000 "/t/$WHO.sec" "$(cat /t/obs-$WHO.filters)" 30 "/t/out/observer-$WHO.jsonl"' >/dev/null
}
OBS owner; OBS outsider; sleep 6
send owner "$CHANNEL" "ol m5 observed turn OL:REPLY:$CHANNEL:o1" "$A" >/dev/null
sleep 30
for w in owner outsider; do docker wait "$N-obs-$w" >/dev/null 2>&1 || true; docker rm -f "$N-obs-$w" >/dev/null 2>&1 || true
  R "24200:$w-sees" "$({ grep -c '"kind": 24200' "$T/out/observer-$w.jsonl" 2>/dev/null || true; } | head -1)" \
    "$(grep -m1 -E 'SUBSCRIBED|CLOSED|NOTICE' "$T/out/observer-$w.jsonl" 2>/dev/null | cut -c1-140)"
done
R "24200:A-frames-refused" "$(hlog agentA | grep -c 'observer frame is not authorized' || true)" "$(hlog agentA | grep -oE 'accepted=false message=[^"]*' | sort | uniq -c | head -2 | tr '\n' ';' | cut -c1-180)"

fi
if want effects; then
say "side effects"
R "13534:lists-agents" "$(count_q owner "[{\"kinds\":[13534]}]")" "kind:13534 membership-list events the owner can read"
CM="$(cli owner channels members --channel "$CHANNEL" 2>/dev/null || true)"
R "channel-members:A,B" "$(grep -q "$A" <<<"$CM" && grep -q "$B" <<<"$CM" && echo both || echo missing)" "the channel’s member list"
for a in agentA agentB; do
  R "add-policy:$a" "$(psql_ "select coalesce(channel_add_policy::text,'') from users where encode(pubkey,'hex')='$(pub $a)'" 2>/dev/null || echo unreadable)" "users.channel_add_policy"
done
R "relay:rate-or-kind-refusals" "$(docker logs "$N-relay" 2>&1 | grep -ciE 'rate.limit|restricted:' || true)" "$(docker logs "$N-relay" 2>&1 | grep -iE 'rate.limit|restricted:' | tail -1 | cut -c1-160)"
R "no-duplicate:A-processes" "$(docker ps --format '{{.Names}}' | grep -c "^$N-agentA$")" "one harness container holds agentA’s key"
R "no-credentials:elsewhere" "$(grep -rl "$(cat "$T/agentA.sec")" "$T/out" 2>/dev/null | wc -l | tr -d ' ')" "files under the run’s output holding agentA’s key (0 = none)"

fi
if want restart; then
say "reconnection and restart"
b="$(auths agentA)"; c="$(auths agentB)"
docker restart "$N-relay" >/dev/null; wait_for 120 "the relay after restart" relay_ready
until_true 120 auths_over agentA "$b" || true; until_true 120 auths_over agentB "$c" || true
R "relay-restart:A-reauth" "$( auths_over agentA "$b" && echo yes || echo no)" "agentA re-authenticated after a relay restart"
M6="$(send owner "$CHANNEL" "ol m6 after relay restart" "$A")"
until_true 60 delivered agentA "${M6:-none}" || true
R "relay-restart:deliver" "$([[ -n "$M6" ]] && delivered agentA "$M6" && echo yes || echo no)" "a mention after the relay restart reached agentA"
docker restart "$N-agentA" >/dev/null; sleep 2
until_true 90 auths_over agentA 0 || true
M7="$(send owner "$CHANNEL" "ol m7 after harness restart" "$A")"
until_true 60 delivered agentA "${M7:-none}" || true
R "harness-restart:deliver" "$([[ -n "$M7" ]] && delivered agentA "$M7" && echo yes || echo no)" "a mention after agentA’s harness restart reached it"
for a in agentA agentB; do
  l="$(link_of "$(pub $a)")"
  R "link-after-restarts:$a" "$([[ "$l" == "$O" ]] && echo owner || { [[ -z "$l" ]] && echo none || echo other; })" "users.agent_owner_pubkey after the restarts"
done

fi
if want revoke; then
say "revocation, synthetic owner only: roster removal, then a ban"
revoke() {  # label action...
  local label="$1"; shift
  local tok="s-$label" before running
  send owner "$CHANNEL" "ol in-flight OL:SLEEP:20:$CHANNEL:$tok" "$A" >/dev/null
  until_true 60 acted agentA SLEEP "$tok" || true
  before="$(hlog agentA | wc -l | tr -d ' ')"
  "$@" >/dev/null 2>&1 || R "revoke:$label:action" "refused" "the revocation command was refused"
  sleep 45
  local after; after="$(hlog agentA | tail -n +"$((before + 1))")"
  R "revoke:$label:socket-closed" "$(grep -qiE 'connection lost|relay closed|event stream ended|reconnect' <<<"$after" && echo yes || echo no)" \
    "$(grep -iE 'connection lost|relay closed|event stream ended' <<<"$after" | head -1 | cut -c1-140)"
  R "revoke:$label:reauth" "$(grep -cE 'NIP-42 auth(entication)? successful' <<<"$after" || true)" \
    "$(grep -iE 'auth(entication)? (fail|denied)|not a relay member|banned' <<<"$after" | head -1 | cut -c1-140)"
  R "revoke:$label:refusals" "$(grep -c 'accepted=false' <<<"$after" || true)" \
    "$(grep -oE 'accepted=false message=[^"]*' <<<"$after" | sort | uniq -c | head -3 | tr '\n' ';' | cut -c1-200)"
  running="$(docker inspect -f '{{.State.Running}}' "$N-agentA" 2>/dev/null || echo gone)"
  R "revoke:$label:process" "$running" "agentA’s harness container state 45 s after"
  R "revoke:$label:tool-step" "$(grep "$tok" "$T/out/actions-agentA.jsonl" 2>/dev/null | grep -c 'tool-done' || true)" "the in-flight local tool step finished (1 = yes)"
  R "revoke:$label:post-after" "$(action_rc agentA SLEEP "$tok")" \
    "$(python3 -c 'import json,sys
for l in open(sys.argv[1]):
    r = json.loads(l)
    if r.get("phase") == "post" and sys.argv[2] in json.dumps(r.get("args")): print((r.get("err") or r.get("out") or "")[:160].replace("\n"," "))' "$T/out/actions-agentA.jsonl" "$tok" 2>/dev/null | tail -1)"
}
# Three revocations of the synthetic owner, each from a restored owner:
#   roster        buzz-admin remove-member: the operator CLI, a database write outside the relay process
#   roster-event  the NIP-43 kind:9031 an admin publishes through the relay (docs/admin, "9031 Remove member")
#   ban           buzz moderation ban (kind:9040)
revoke roster admin_cli remove-member --pubkey "$O"
admin_cli add-member --pubkey "$O" >/dev/null 2>&1 || true
sleep 30
R "revoke:roster:recovered-after-readd" "$(auths agentA)" "agentA’s total authentications once the owner was a member again"
revoke roster-event pyrun /s/nostr_http.py publish http://relay:3000 /t/admin.sec 9031 "" "[\"p\",\"$O\"]"
admin_cli add-member --pubkey "$O" >/dev/null 2>&1 || true
sleep 30
R "revoke:roster-event:recovered-after-readd" "$(auths agentA)" "agentA’s total authentications once the owner was a member again"
revoke ban cli admin moderation ban --pubkey "$O" --reason ol-rehearsal

fi
say "results"
if [[ -n "$KEEP" ]]; then
  mkdir -p "$KEEP/$CONFIG"
  for a in agentA agentB; do hlog "$a" > "$T/out/harness-$a.log"; done
  docker logs "$N-relay" 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g' > "$T/out/relay.log"
  for k in relay admin owner agentA agentB outsider; do
    grep -rlF "$(cat "$T/$k.sec")" "$T/out" >/dev/null 2>&1 && die "a kept file holds the $k key; not kept"
  done
  cp "$T/out"/*.jsonl "$T/out"/*.log "$KEEP/$CONFIG/" 2>/dev/null || true
  echo "   kept in $KEEP/$CONFIG"
fi
