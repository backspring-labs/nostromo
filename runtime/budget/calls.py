"""What each model call used, read from a harness's own session log, and what it cost.

Used by spend-record, which keeps the figures, by token-report.sh, which prints them, and by turn-limit,
which stops a role whose open turn costs too much (turns.py).
token-report.sh sends this file to the Spark ahead of its own script, so it holds functions only: it
imports nothing outside the standard library and does nothing when loaded.

A call is a dict: model; input (all of it, cached and written included); cached; write5 and write1h
(cache writes that last five minutes and an hour); output (reasoning included); reasoning; and for
Claude geo and speed, which change the price.
"""
import datetime
import fnmatch
import json
import os

# Where each harness keeps its logs, below the role's home. Claude Code gives each helper agent a log of its
# own, a folder deeper than the session's; Codex keeps a helper's beside the others.
LOGS = {"codex-acp": (".codex/sessions/*/*/*/rollout-*.jsonl",),
        "claude-agent-acp": (".claude/projects/*/*.jsonl", ".claude/projects/*/*/subagents/*.jsonl")}
TOKENS = ("input", "cached", "write5", "write1h", "output", "reasoning")
WRITTEN_WITHIN_S = 900  # a last line without its end is still being written only if the log changed this recently


class UnreadableLog(ValueError):
    """A log says something this reader doesn't understand. Guessing would understate the spend."""


def changed(home, patterns, since):
    """The files below `home` that changed at `since` or later. A folder that isn't there has none, as before a
    role's first turn. One that can't be read is an error: glob would pass over it, and nobody would know that
    its calls are missing."""
    try:
        return sorted(p for pattern in patterns for p in matching(home, pattern.split("/")) if os.path.getmtime(p) >= since)
    except OSError as error:
        raise UnreadableLog(f"{os.path.relpath(error.filename, home)}: {type(error).__name__}") from error


def matching(folder, parts):
    """The paths below `folder` that match the parts of a pattern, one part for each folder on the way."""
    try:
        names = [n for n in os.listdir(folder) if fnmatch.fnmatchcase(n, parts[0])]
    except (FileNotFoundError, NotADirectoryError):
        return
    for name in names:
        if len(parts) == 1:
            yield os.path.join(folder, name)
        else:
            yield from matching(os.path.join(folder, name), parts[1:])


def epoch(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def checked(call):
    for name in TOKENS:
        if type(call[name]) is not int or call[name] < 0:
            raise UnreadableLog(f"{name} isn't a token count")
    if call["cached"] + call["write5"] + call["write1h"] > call["input"]:
        raise UnreadableLog("a call's cached input is more than its input")
    return call


def codex_call(usage, model):
    return checked({
        "model": model, "input": usage.get("input_tokens", 0), "cached": usage.get("cached_input_tokens", 0),
        "write5": usage.get("cache_write_input_tokens", 0) or 0, "write1h": 0,
        "output": usage.get("output_tokens", 0), "reasoning": usage.get("reasoning_output_tokens", 0)})


def claude_call(message):
    u = message["usage"]
    write = u.get("cache_creation_input_tokens", 0) or 0
    hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0) or 0
    cached = u.get("cache_read_input_tokens", 0) or 0
    return checked({
        "model": message["model"], "input": (u.get("input_tokens", 0) or 0) + cached + write,
        "cached": cached, "write5": write - hour, "write1h": hour, "output": u.get("output_tokens", 0) or 0,
        "reasoning": (u.get("output_tokens_details") or {}).get("thinking_tokens", 0) or 0,
        "geo": u.get("inference_geo"), "speed": u.get("speed")})


def cost(call, price):
    """US dollars, at one entry of crew/prices.yaml (per million tokens)."""
    into = out = 1.0
    if price.get("long_context_over") and call["input"] > price["long_context_over"]:
        into, out = price.get("long_context_input_x", 1.0), price.get("long_context_output_x", 1.0)
    if call.get("speed") == "fast":
        into, out = into * price.get("fast_input_x", 2.0), out * price.get("fast_output_x", 2.0)
    geo = 1.1 if call.get("geo") == "us" else 1.0
    plain = call["input"] - call["cached"] - call["write5"] - call["write1h"]
    cost_in = (plain * price["input"] + call["cached"] * price["cached_input"]
               + call["write5"] * price["cache_write"]
               + call["write1h"] * price.get("cache_write_1h", price["input"] * 2)) * into
    return geo * (cost_in + call["output"] * price["output"] * out) / 1e6


def lines(path, now):
    """The log's records. Each line has to be one: a damaged line could hide a call, and nobody would
    know that the spend reads too low. Only the last line may be in pieces, while it is still being
    written; the next reading has it whole."""
    with open(path, errors="replace", newline="\n") as log:
        for number, line in enumerate(log, 1):
            try:
                record = json.loads(line)
            except ValueError:
                record = None
            if isinstance(record, dict):
                yield record
            elif line.endswith("\n") or now - os.fstat(log.fileno()).st_mtime > WRITTEN_WITHIN_S:
                raise UnreadableLog(f"line {number} is damaged")


def codex_reading(record):
    """A Codex usage record's (last call, session total), or None for any other record."""
    payload = record.get("payload")
    if record.get("type") != "event_msg" or not isinstance(payload, dict) \
            or payload.get("type") != "token_count" or not payload.get("info"):
        return None
    last, total = (payload["info"].get(k) for k in ("last_token_usage", "total_token_usage"))
    if not isinstance(last, dict) or not isinstance(total, dict) or type(total.get("total_tokens")) is not int:
        raise UnreadableLog("a Codex usage record has no last call or no total")
    return last, total["total_tokens"]


def codex_calls(records, session, model):
    """(key, time, call) for each call in the records of one Codex session.

    Codex now and then writes a call's record twice, with the session's total unchanged. Nine of
    Ripley's 1,123 were such copies (2026-12-24); without them the calls add up to Codex's own totals
    exactly."""
    before = None
    for record in records:
        payload = record.get("payload")
        if record.get("type") == "turn_context" and isinstance(payload, dict) and payload.get("model"):
            model = payload["model"]  # what Codex actually ran, recorded per turn
        reading = codex_reading(record)
        if reading is None or reading[1] == before:
            continue
        before = reading[1]
        yield f"codex:{session}:{record['timestamp']}:{before}", epoch(record["timestamp"]), codex_call(reading[0], model)


def claude_calls(records):
    """(key, time, call) for each response in the records of one Claude Code log.

    Claude Code writes a response once per content block, each copy with the response's usage: the
    first copy gives the time and the last one the usage. A resumed session can repeat an earlier
    one's responses in a new file, so the response's own id names the call."""
    first, last = {}, {}
    for record in records:
        message = record.get("message")
        if record.get("type") != "assistant" or not isinstance(message, dict) \
                or message.get("model") in (None, "<synthetic>") or not message.get("usage"):
            continue
        key = message.get("id") or record.get("requestId") or record.get("uuid")
        if not key:
            raise UnreadableLog("a Claude response has no id")
        first.setdefault(key, record["timestamp"])
        last[key] = message
    for key, message in last.items():
        yield f"claude:{key}", epoch(first[key]), claude_call(message)
