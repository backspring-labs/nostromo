"""spend-record: every metered call is kept once, at its price, and a gap is said out loud.

The log lines have the shape of the real ones on the Spark (2026-12-24), without anything that was said.
"""
import datetime
import importlib.machinery
import importlib.util
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("spend_record", str(ROOT / "infrastructure/spark/bin/spend-record"))
_spec = importlib.util.spec_from_loader("spend_record", _loader)
sr = importlib.util.module_from_spec(_spec)
_loader.exec_module(sr)

NOW = datetime.datetime(2026, 12, 24, 22, 0, tzinfo=datetime.timezone.utc).timestamp()
GPT, OPUS = "gpt-5.6-sol", "claude-opus-5-5"
PRICES = yaml.safe_load((ROOT / "crew/prices.yaml").read_text())["models"]


FIXED = {"input": 4.0, "cached_input": 0.2, "cache_write": 5.0, "cache_write_1h": 8.0, "output": 20.0,
         "fast_input_x": 2.0, "fast_output_x": 2.0,
         "long_context_over": 272000, "long_context_input_x": 2.0, "long_context_output_x": 1.5}


def stamp(at):
    return datetime.datetime.fromtimestamp(at, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def codex(at, last_in, last_out, total, cached=0, write=0):
    usage = {"input_tokens": last_in, "cached_input_tokens": cached, "cache_write_input_tokens": write,
             "output_tokens": last_out, "reasoning_output_tokens": 0, "total_tokens": last_in + last_out}
    return {"timestamp": stamp(at), "type": "event_msg", "payload": {"type": "token_count", "info": {
        "last_token_usage": usage, "total_token_usage": {"total_tokens": total}}}}


def claude(at, mid, output, model=OPUS, **usage):
    return {"timestamp": stamp(at), "type": "assistant", "message": {"id": mid, "model": model, "usage": {
        "input_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
        "output_tokens": output, **usage}}}


class Crew:
    def __init__(self, tmp_path):
        self.home, self.state = tmp_path / "home", tmp_path / "state"

    def log(self, role, name, records, at=NOW, mode="w"):
        folder = ".codex/sessions/2026/12/24" if role != "dallas" else ".claude/projects/-home-dallas-src"
        path = self.home / role / folder / (f"rollout-{name}.jsonl" if role != "dallas" else f"{name}.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, mode) as f:
            f.writelines(json.dumps(r) + "\n" for r in records)
        os.utime(path, (at, at))
        return path

    def record(self, role, now=NOW):
        (self.state / role).mkdir(parents=True, exist_ok=True)
        return sr.record(role, self.home / role, now, self.state)

    def spent(self, role, now=NOW):
        return sr.spent(role, now, self.state)


@pytest.fixture
def crew(tmp_path):
    return Crew(tmp_path)


def test_codex_calls_are_kept_once_and_priced(crew):
    calls = [codex(NOW - 60, 100000, 1000, 101000, cached=90000), codex(NOW - 50, 0, 0, 101000), codex(NOW - 40, 2000, 10, 103010)]
    crew.log("ripley", "a", calls)
    assert crew.record("ripley") == 2, "a record written twice, with the session's total unchanged, is one call"
    p = PRICES[GPT]
    want = (10000 * p["input"] + 90000 * p["cached_input"] + 1000 * p["output"] + 2000 * p["input"] + 10 * p["output"]) / 1e6
    assert crew.spent("ripley")["usd"] == pytest.approx(want) and crew.spent("ripley")["calls"] == 2
    assert crew.record("ripley") == 0 and crew.spent("ripley")["calls"] == 2, "reading the same log again adds nothing"


def test_a_log_that_grew_adds_only_its_new_calls(crew):
    crew.log("ripley", "a", [codex(NOW - 60, 1000, 10, 1010)])
    crew.record("ripley")
    crew.log("ripley", "a", [codex(NOW + 100, 2000, 10, 3020)], at=NOW + 100, mode="a")
    assert crew.record("ripley", NOW + 300) == 1 and crew.spent("ripley", NOW + 300)["calls"] == 2


def test_a_line_still_being_written_is_taken_at_the_next_reading(crew):
    path = crew.log("ripley", "a", [codex(NOW - 60, 1000, 10, 1010)])
    whole = json.dumps(codex(NOW, 2000, 10, 3020))
    with open(path, "a") as f:
        f.write(whole[:80])
    os.utime(path, (NOW, NOW))
    assert crew.record("ripley") == 1
    with open(path, "a") as f:
        f.write(whole[80:] + "\n")
    os.utime(path, (NOW + 1, NOW + 1))
    assert crew.record("ripley", NOW + 300) == 1 and crew.spent("ripley", NOW + 300)["calls"] == 2


def test_a_claude_response_is_one_call_however_many_blocks_and_files_repeat_it(crew):
    crew.log("dallas", "one", [claude(NOW - 60, "msg_1", 5), claude(NOW - 59, "msg_1", 400), claude(NOW - 30, "msg_2", 10)])
    assert crew.record("dallas") == 2
    p = PRICES[OPUS]
    want = pytest.approx((2000 * p["input"] + 410 * p["output"]) / 1e6)
    assert crew.spent("dallas")["usd"] == want, "the last copy has the whole usage"
    crew.log("dallas", "resumed", [claude(NOW - 60, "msg_1", 400)])
    assert crew.record("dallas") == 0 and crew.spent("dallas")["usd"] == want


def test_the_figures_outlive_the_logs(crew):
    path = crew.log("dallas", "old", [claude(NOW - 60, "msg_1", 400)])
    crew.record("dallas")
    before = crew.spent("dallas")["usd"]
    path.unlink()
    crew.record("dallas", NOW + 300)
    assert crew.spent("dallas", NOW + 300)["usd"] == before > 0


def test_a_campaign_review_counts_too(crew):
    path = crew.home / "ripley/.local/state/nostromo-reviews/job_0123.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"model": GPT, "usage": {"input_tokens": 10000, "output_tokens": 500}}))
    os.utime(path, (NOW - 60, NOW - 60))
    assert crew.record("ripley") == 1 and crew.record("ripley") == 0
    assert crew.spent("ripley")["usd"] == pytest.approx((10000 * PRICES[GPT]["input"] + 500 * PRICES[GPT]["output"]) / 1e6)


def test_only_the_providers_month_counts(crew):
    first = sr.month_start(NOW)
    assert stamp(first) == "2026-12-01T00:00:00.000Z"
    crew.log("ripley", "a", [codex(first - 1, 1000, 10, 1010), codex(first, 1000, 10, 2020)])
    crew.record("ripley")
    assert crew.spent("ripley")["calls"] == 1
    crew.log("dallas", "a", [claude(first - 1, "msg_1", 5), claude(first + 1, "msg_1", 400)])
    crew.record("dallas")
    assert crew.spent("dallas")["calls"] == 0, "a response belongs to the month in which it began"


def test_a_price_change_leaves_earlier_calls_alone(crew, monkeypatch):
    crew.log("ripley", "a", [codex(NOW - 60, 1000, 10, 1010)])
    crew.record("ripley")
    before = crew.spent("ripley")["usd"]
    real = sr.crew
    monkeypatch.setattr(sr, "crew", lambda name: {"models": {GPT: {**PRICES[GPT], "input": 500.0}}} if name == "prices.yaml" else real(name))
    crew.log("ripley", "b", [codex(NOW, 1000, 0, 1000)])
    crew.record("ripley", NOW + 300)
    assert crew.spent("ripley", NOW + 300)["usd"] == pytest.approx(before + 0.5)


def test_a_model_without_a_price_is_never_counted_as_free(crew, monkeypatch, capsys):
    crew.log("dallas", "a", [claude(NOW - 60, "msg_1", 400, model="claude-new")])
    crew.record("dallas")
    row = crew.spent("dallas")
    assert row["unpriced"] == 1 and row["current"] is False
    assert sr.show(NOW, False, crew.state) == 1
    assert "dallas   $0.00 of $25, 1 call; TOO LOW: 1 without a price" in capsys.readouterr().out
    real = sr.crew
    monkeypatch.setattr(sr, "crew", lambda name: {"models": {"claude-new": PRICES[OPUS]}} if name == "prices.yaml" else real(name))
    crew.record("dallas", NOW + 300)
    row = crew.spent("dallas", NOW + 300)
    assert row["unpriced"] == 0 and row["current"] and row["usd"] == pytest.approx((1000 * PRICES[OPUS]["input"] + 400 * PRICES[OPUS]["output"]) / 1e6)


@pytest.mark.parametrize("bad", [
    {"timestamp": stamp(NOW), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"total_tokens": 9}}}},
    {"timestamp": stamp(NOW), "type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {}}}},
    {"timestamp": stamp(NOW), "type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {}, "total_token_usage": {}}}},
    codex(NOW, 100, -5, 95), codex(NOW, 100, 10, 110, cached=200),
])
def test_a_log_it_does_not_understand_fails_and_the_figure_grows_old(crew, bad):
    crew.log("ripley", "a", [codex(NOW - 60, 1000, 10, 1010)])
    crew.record("ripley")
    crew.log("ripley", "b", [codex(NOW, 1000, 10, 1010), bad], at=NOW + 60)
    with pytest.raises(ValueError):
        crew.record("ripley", NOW + 1200)
    row = crew.spent("ripley", NOW + 1200)
    assert row["calls"] == 1 and row["read_at"] == NOW and row["current"] is False


def test_show_says_old_unknown_and_current(crew, capsys):
    crew.log("ripley", "a", [codex(NOW - 60, 100000, 0, 100000), codex(NOW - 50, 100000, 0, 200000)])
    for role in ("ripley", "parker"):
        crew.record(role)
    assert sr.show(NOW + 901, False, crew.state) == 1
    out = capsys.readouterr().out
    assert f"ripley   ${PRICES[GPT]['input'] / 5:.2f} of $25, 2 calls; OLD, last read Dec 24, 5:00 pm ET" in out
    assert "dallas   UNKNOWN: no readable record" in out and "since Nov 30, 7:00 pm ET" in out
    assert sr.show(NOW, False, crew.state) == 1, "two current roles don't make up for the unknown one"
    capsys.readouterr()
    crew.record("dallas")
    assert sr.show(NOW + 900, True, crew.state) == 0
    rows = {r["role"]: r for r in json.loads(capsys.readouterr().out)["roles"]}
    assert set(rows) == {"ripley", "parker", "dallas"} and rows["parker"]["budget_usd"] == 70 and rows["parker"]["usd"] == 0


def test_a_damaged_record_is_unknown_not_zero(crew):
    (crew.state / "ripley").mkdir(parents=True)
    (crew.state / "ripley/calls.sqlite3").write_text("not a database, and long enough to be read as one" * 20)
    row = crew.spent("ripley")
    assert row["usd"] is None and row["current"] is False and "problem" in row


@pytest.mark.parametrize("role", ["mother", "brett", "ash", "nobody"])
def test_only_metered_roles_are_recorded(crew, role):
    with pytest.raises(SystemExit):
        crew.record(role)


def test_nothing_that_was_said_is_kept(crew):
    said = {"timestamp": stamp(NOW), "type": "response_item", "payload": {"type": "message", "role": "user", "content": "private words"}}
    crew.log("ripley", "a", [said, codex(NOW, 1000, 10, 1010)])
    crew.record("ripley")
    assert b"private words" not in (crew.state / "ripley/calls.sqlite3").read_bytes()
    columns = [c[1] for c in sqlite3.connect(crew.state / "ripley/calls.sqlite3").execute("PRAGMA table_info(calls)")]
    assert columns == ["key", "at", "kind", "model", "input", "cached", "write5", "write1h", "output", "reasoning", "geo", "speed", "usd"]


@pytest.mark.parametrize("call,price,want", [
    ({"input": 300000, "output": 1000}, FIXED, (300000 * 2 * 4 + 1000 * 1.5 * 20) / 1e6),
    ({"input": 1000, "output": 100, "speed": "fast"}, FIXED, (1000 * 8 + 100 * 40) / 1e6),
    ({"input": 1000, "output": 100, "geo": "us"}, FIXED, 1.1 * (1000 * 4 + 100 * 20) / 1e6),
    ({"input": 1000, "output": 0, "cached": 500, "write5": 200, "write1h": 100}, FIXED,
     (200 * 4 + 500 * 0.2 + 200 * 5 + 100 * 8) / 1e6),
])
def test_what_changes_a_call_s_price(call, price, want):
    whole = {"cached": 0, "write5": 0, "write1h": 0, "reasoning": 0, **call}
    assert sr.cost(whole, price) == pytest.approx(want)


def test_a_claude_cache_write_that_lasts_an_hour_is_told_apart():
    message = claude(NOW, "msg_1", 7, cache_read_input_tokens=300, cache_creation_input_tokens=200,
                     cache_creation={"ephemeral_1h_input_tokens": 150, "ephemeral_5m_input_tokens": 50})["message"]
    call = sr.claude_calls.__globals__["claude_call"](message)
    assert (call["input"], call["cached"], call["write5"], call["write1h"], call["output"]) == (1500, 300, 50, 150, 7)


def test_the_units_run_as_the_role_and_only_write_its_own_record():
    unit = (ROOT / "infrastructure/spark/systemd/nostromo-spend@.service").read_text()
    for line in ("User=%i", "ProtectSystem=strict", "ProtectHome=read-only", "PrivateNetwork=yes", "UMask=0027",
                 "ReadWritePaths=/opt/nostromo/state/spend/%i"):
        assert line in unit.splitlines()
    timer = (ROOT / "infrastructure/spark/systemd/nostromo-spend@.timer").read_text()
    assert "OnUnitInactiveSec=300" in timer and sr.OLD_AFTER_S == 3 * 300


def test_the_installer_stops_when_the_roles_cannot_be_read(tmp_path):
    script = (ROOT / "infrastructure/spark/bin/install-spend-record.sh").read_text()
    part = script[script.index('METERED="'):script.index("for role in")]
    ok = tmp_path / "infrastructure/spark/bin/spend-record"
    ok.parent.mkdir(parents=True)
    for body, code, says in (("exit 3", 3, ""), ("echo", 1, "no metered role"), ("echo ripley dallas", 0, "2 roles")):
        ok.write_text(f"#!/bin/sh\n{body}\n")
        ok.chmod(0o755)
        r = subprocess.run(["bash", "-c", f'set -euo pipefail; REPO={tmp_path}; die() {{ echo "$*" >&2; exit 1; }}\n{part}\necho "${{#ROLES[@]}} roles"'],
                           capture_output=True, text=True)
        assert r.returncode == code and says in r.stdout + r.stderr, (body, r)
