#!/usr/bin/env bash
# What a metered role's turns cost, in tokens and dollars, from its own session logs. From the Mac.
#
#   token-report.sh <role> [--since YYYY-MM-DD] [--turns] [--usd IN,CACHED,OUT[,CACHE_WRITE]]
#
#   --since   sessions with activity on or after this date (default: seven days ago)
#   --turns   one row per turn, labelled with who asked and what — the per-review cost
#   --usd     override the prices, per million tokens (cache writes default to 1.25x input)
#
# Reads whichever harness the role runs (crew/manifest.yaml):
#   codex-acp         ~/.codex/sessions/**/rollout-*.jsonl    (Dallas, Ash)
#   claude-agent-acp  ~/.claude/projects/*/*.jsonl            (Ripley, Parker; a helper agent has a row of its own)
# Every call re-sends the session so far, so cost tracks calls x context, not the length of the
# answer: "peak ctx" is the largest context one call re-sent, "big out" the largest tool output that
# then rode along on every later call. Each session row also names the model the API actually ran —
# which is how Dallas was found running claude-opus-5 while the manifest said claude-opus-5-5.
#
# Dollars come from crew/prices.yaml, priced call by call by the model each log recorded, with
# long-context, US-only (1.1x) and fast-mode rates where they apply. A flat-rate subscription (Ash)
# has no per-token cost; its report shows the plan's 5-hour and weekly usage windows instead, which
# are shared with any other use of the same account. Every run prints where and when the prices were checked, and warns once they are stale: an
# estimate, not the provider's bill.
#
# Reads as the role: the logs live in its 700 home, and nothing is copied off. From the Mac it does
# so over ssh <role>@spark. Run by the role itself on the Spark, it reads directly: a role that
# ssh'd to its own host failed host-key verification (N1, 2026-12-16). Run on the Spark as anyone
# else, it refuses, because another role's home is not readable there and should not be.
set -euo pipefail
ROLE="${1:-}"; [[ -n "$ROLE" && "$ROLE" != -* ]] || { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
shift
SINCE="$(date -u -v-7d +%F 2>/dev/null || date -u -d '7 days ago' +%F)"; TURNS=0; USD=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --since) SINCE="${2:?--since needs a date}"; shift 2 ;;
    --turns) TURNS=1; shift ;;
    --usd)   USD="${2:?--usd needs IN,CACHED,OUT}"; shift 2 ;;
    *)       echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
[[ "$SINCE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "--since wants YYYY-MM-DD" >&2; exit 2; }
[[ -z "$USD" || "$USD" =~ ^[0-9.]+,[0-9.]+,[0-9.]+(,[0-9.]+)?$ ]] \
  || { echo "--usd wants IN,CACHED,OUT or IN,CACHED,OUT,CACHE_WRITE" >&2; exit 2; }

SPARK_REPO="${NOSTROMO_SPARK_REPO:-/opt/nostromo/nostromo-src}"
# How a call is read and priced is shared with spend-record. It travels with this script, so the
# report doesn't depend on which release the Spark has.
CALLS_PY="$(base64 < "$(dirname "${BASH_SOURCE[0]}")/../../../runtime/budget/calls.py" | tr -d '\n')"
reader() {  # the Python below, as the role
  # Local only when both hold: this is the role, and this is the Spark. An account elsewhere that
  # happens to share the role's name goes over ssh like any other.
  if [[ "$(id -un)" == "$ROLE" && -d "$SPARK_REPO" ]]; then
    python3 - "$ROLE" "$SINCE" "$TURNS" "$USD" "$CALLS_PY"
  elif [[ -d "$SPARK_REPO" ]]; then   # on the Spark, as someone else
    echo "token-report: on the Spark, run this as $ROLE itself (or from the Mac); $(id -un) cannot read $ROLE's home" >&2
    return 2
  else
    ssh "$ROLE@spark" "python3 - '$ROLE' '$SINCE' '$TURNS' '$USD' '$CALLS_PY'"
  fi
}
reader <<'PY'
import base64, datetime, json, os, re, sys, time, types
import yaml

role, since, show_turns, usd = sys.argv[1], sys.argv[2], sys.argv[3] == "1", sys.argv[4]
shared = types.ModuleType("calls")
exec(base64.b64decode(sys.argv[5]), shared.__dict__)
REPO = "/opt/nostromo/nostromo-src/crew"
agent = yaml.safe_load(open(f"{REPO}/manifest.yaml"))["agents"].get(role, {})
harness, pinned = agent.get("harness", "?"), agent.get("model", "?")
# A flat-rate subscription has no per-token cost; what it spends is the plan's usage windows.
SUBSCRIPTION = agent.get("provider") in ("chatgpt", "gemini")
try: PRICES = yaml.safe_load(open(f"{REPO}/prices.yaml"))["models"]
except FileNotFoundError: PRICES = {}
OVERRIDE = None
if usd:
    v = [float(x) for x in usd.split(",")]
    OVERRIDE = {"input": v[0], "cached_input": v[1], "output": v[2], "cache_write": v[3] if len(v) > 3 else v[0] * 1.25}
cutoff = datetime.datetime.fromisoformat(since).timestamp()
unpriced = set()

def price_for(model):
    return OVERRIDE or PRICES.get(model)

def call_cost(c):
    if SUBSCRIPTION and not OVERRIDE:
        return 0.0
    p = price_for(c["model"])
    if not p:
        unpriced.add(c["model"]); return 0.0
    return shared.cost(c, p)

def blank(label=""):
    return {"label": label, "calls": 0, "input": 0, "cached": 0, "output": 0, "reasoning": 0,
            "peak": 0, "big_out": 0, "compactions": 0, "usd": 0.0, "models": set(),
            "limits_first": None, "limits_last": None}

def add(acc, c):
    acc["calls"] += 1; acc["input"] += c["input"]; acc["cached"] += c["cached"]
    acc["output"] += c["output"]; acc["reasoning"] += c["reasoning"]
    acc["peak"] = max(acc["peak"], c["input"]); acc["usd"] += call_cost(c); acc["models"].add(c["model"])

def turn_label(ts, txt):
    ev = txt[txt.rfind("<buzz-event"):]
    who = re.search(r"From: (\S+)", ev); what = re.search(r"Content: (.*?)\n", ev)
    when = (ts or "")[5:16].replace("T", " ")
    return f"{when} {who.group(1) if who else '?'}: {(what.group(1) if what else '').strip()}"[:40]

def text_of(content):
    if isinstance(content, str): return content
    return " ".join(x.get("text", "") for x in (content or [])
                    if isinstance(x, dict) and x.get("type") in ("text", "input_text"))

def size_of(o):
    return len(o if isinstance(o, str) else json.dumps(o))

def parse_codex(f):
    sess, turns, cur, model, before = blank(), [], None, pinned, None
    for d in shared.lines(f, time.time()):
        t, p = d.get("type"), d.get("payload") or {}
        if not isinstance(p, dict): p = {}
        if t == "turn_context" and p.get("model"):
            model = p["model"]  # what Codex actually ran, recorded per turn
        if t == "compacted":
            for a in (sess, cur):
                if a is not None: a["compactions"] += 1
        elif t == "response_item" and p.get("type") == "message" and p.get("role") == "user":
            txt = text_of(p.get("content"))
            if "<buzz-event" in txt:  # the first turn arrives bundled with the base prompt
                cur = blank(turn_label(d.get("timestamp"), txt)); turns.append(cur)
        elif t == "response_item" and p.get("type") in ("custom_tool_call_output", "function_call_output"):
            for a in (sess, cur):
                if a is not None: a["big_out"] = max(a["big_out"], size_of(p.get("output")) // 4)
        elif t == "event_msg" and p.get("type") == "token_count" and p.get("rate_limits") and not p.get("info"):
            sess["limits_first"] = sess["limits_first"] or p["rate_limits"]; sess["limits_last"] = p["rate_limits"]
        elif t == "event_msg" and p.get("type") == "token_count" and p.get("info"):
            if p.get("rate_limits"):
                sess["limits_first"] = sess["limits_first"] or p["rate_limits"]; sess["limits_last"] = p["rate_limits"]
            last, total = shared.codex_reading(d)
            if total == before: continue  # Codex wrote the same call's record twice
            before, c = total, shared.codex_call(last, model)
            add(sess, c)
            if cur is not None: add(cur, c)
    return os.path.basename(f)[8:24].replace("T", " "), sess, turns

def parse_claude(f):
    # Claude Code writes a response once per content block, each copy carrying the same usage: keep the
    # last copy of each message id, attributed to the turn in which it first appeared.
    sess, turns, cur, first_ts = blank(), [], None, None
    calls, order, turn_of = {}, [], {}
    for d in shared.lines(f, time.time()):
        first_ts = first_ts or d.get("timestamp")
        m = d.get("message") or {}
        if d.get("isCompactSummary") or d.get("type") == "summary":
            for a in (sess, cur):
                if a is not None: a["compactions"] += 1
        if d.get("type") == "user":
            content = m.get("content")
            txt = text_of(content)
            if "<buzz-event" in txt:
                cur = blank(turn_label(d.get("timestamp"), txt)); turns.append(cur)
            if isinstance(content, list):
                for x in content:
                    if isinstance(x, dict) and x.get("type") == "tool_result":
                        for a in (sess, cur):
                            if a is not None: a["big_out"] = max(a["big_out"], size_of(x.get("content")) // 4)
        elif d.get("type") == "assistant" and m.get("model") not in (None, "<synthetic>") and m.get("usage"):
            mid = m.get("id") or d.get("requestId") or d.get("uuid")
            if mid not in calls: order.append(mid); turn_of[mid] = cur
            calls[mid] = m
    for mid in order:
        c = shared.claude_call(calls[mid])
        add(sess, c)
        if turn_of[mid] is not None: add(turn_of[mid], c)
    return (first_ts or "")[:16].replace("T", " "), sess, turns

if harness == "codex-acp":
    parse = parse_codex
elif harness == "claude-agent-acp":
    parse = parse_claude
else:
    print(f"{role} runs {harness}: not a metered harness this reads (local and subscription roles bill no tokens)")
    sys.exit(0)
try:
    files = sorted(shared.changed(os.path.expanduser("~"), shared.LOGS[harness], cutoff), key=os.path.getmtime)
    worker_files = shared.changed(os.path.expanduser("~"), [".local/state/nostromo-reviews/job_*.json"], cutoff)
except shared.UnreadableLog as error:
    sys.exit(f"token-report: {error}. There is no report, because its total would be too low.")
entries = [(f, parse) for f in files]
if worker_files:
    sys.path.insert(0, os.path.dirname(REPO))
    from runtime.campaigns.usage import observed
    def parse_review(f):
        sess = blank()
        add(sess, observed(json.load(open(f))))
        return "bounded review " + os.path.basename(f)[4:16], sess, []
    entries.extend((f, parse_review) for f in worker_files)
if not entries:
    print(f"no {harness} sessions for {role} since {since}"); sys.exit(0)

def limits_line(first, last):
    """How much of the plan's usage windows a session moved, from Codex's own rate-limit readings."""
    def window(name, label):
        a, b = (first or {}).get(name) or {}, (last or {}).get(name) or {}
        if not b: return None
        at = b.get("resets_at")
        when = dt_utc(at).strftime("%m-%d %H:%M UTC") if at else "?"
        return f"{label} {a.get('used_percent', '?')}% -> {b.get('used_percent', '?')}% (resets {when})"
    parts = [w for w in (window("primary", "5-hour window"), window("secondary", "weekly")) if w]
    return f"plan {(last or {}).get('plan_type', '?')}: " + ", ".join(parts)

def dt_utc(epoch): return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)

def k(n): return f"{n/1000:,.0f}K" if n >= 1000 else str(n)
def row(a):
    pct = f"{100 * a['cached'] / a['input']:.0f}%" if a["input"] else "-"
    return (f"{a['calls']:>5}  {k(a['input']):>7}  {pct:>4}  {k(a['output']):>6}  {k(a['reasoning']):>6}"
            f"  {k(a['peak']):>6}  {k(a['big_out']):>6}  {a['compactions']:>4}  ${a['usd']:6.2f}")

print(f"{role} — {harness}, manifest model {pinned}" + ("; prices from --usd" if OVERRIDE else ""))
if SUBSCRIPTION and not OVERRIDE:
    print("  flat-rate subscription: no per-token cost. What it spends is the plan's usage windows, shown per\n"
          "  session — shared with any other use of the same account, so a session's change can include yours.")
print()
print(f"{'':42}{'calls':>5}  {'input':>7}  {'cach':>4}  {'output':>6}  {'reason':>6}  {'peak':>6}  {'big':>6}  {'cmpt':>4}  {'est.$':>7}")
print(f"{'':42}{'':>5}  {'tokens':>7}  {'ed':>4}  {'':>6}  {'':>6}  {'ctx':>6}  {'out*':>6}")
total = blank()
for f, parser in entries:
    try: start, sess, turns = parser(f)
    except shared.UnreadableLog as error:
        sys.exit(f"token-report: {f}: {error}. The report stops here, because its total would be too low.")
    models = ",".join(sorted(sess["models"])) or "no calls"
    label = f"session {start}, {len(turns)} turn{'s' if len(turns) != 1 else ''}"
    print(f"{label:42}{row(sess)}  [{models}]")
    if SUBSCRIPTION and sess["limits_last"]:
        print("  " + limits_line(sess["limits_first"], sess["limits_last"]))
    if show_turns:
        for tr in turns: print(f"  {tr['label']:40}{row(tr)}")
    for key in ("calls", "input", "cached", "output", "reasoning", "compactions", "usd"): total[key] += sess[key]
    total["peak"] = max(total["peak"], sess["peak"]); total["big_out"] = max(total["big_out"], sess["big_out"])
    total["models"] |= sess["models"]
print(f"{'total since ' + since:42}{row(total)}")
if worker_files:
    print("  Includes observed bounded-review usage. Failed/unknown calls may have no usage record; inspect campaignctl automation retained reservations.")

print("\n* big out: the largest tool output as logged, in tokens (about 4 characters each). Codex logs an output in full\n"
      "  but sends the model at most codex_tool_output_token_limit of it: on 2026-10-03 a 41K-character output grew\n"
      "  Ripley's next call by 931 tokens. Watch peak ctx for what was actually re-sent.")
if not OVERRIDE and not SUBSCRIPTION:
    today = datetime.date.today()
    for m in sorted(total["models"]):
        p = PRICES.get(m)
        if not p: continue
        line = (f"  prices for {m}: ${p['input']:.2f} input, ${p['cached_input']:.2f} cached, "
                f"${p['cache_write']:.2f} cache write, ${p['output']:.2f} output per 1M; "
                f"checked {p.get('checked')} at {p.get('source', '?')}")
        if p.get("promotional_until"): line += f"; promotional until {p['promotional_until']}"
        print(line)
        checked, promo = p.get("checked"), p.get("promotional_until")
        if (checked and (today - checked).days > 45) or (promo and today > promo):
            print(f"  WARNING: the {m} prices are stale — re-check them and update crew/prices.yaml")
if unpriced:
    print(f"  NO PRICE in crew/prices.yaml for: {', '.join(sorted(unpriced))} — those calls count as $0 above")
if total["models"] and pinned not in total["models"]:
    print(f"  NOTE: the manifest says {pinned}, but the API recorded {', '.join(sorted(total['models']))}")
PY
