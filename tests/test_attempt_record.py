"""What an exercise's attempt ran on, in one document (plan §6, issue #101)."""
import hashlib
import http.client
import json
import os
import runpy
import time
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "infrastructure/spark/bin/attempt-record"
COMMIT = "6b85fca" + "0" * 33
NOW = 1798325304.0  # 2026-12-26, 5:48 pm ET
RULES = {"id": 7, "name": "main", "enforcement": "active", "updated_at": "2026-12-24T22:21:04Z", "conditions": {}, "rules": [{"type": "deletion"}]}
# As SquadOps answers (squad-ops 45b53d9a2, DeployHealthResponse).
DEPLOY = {"deploy_id": "dep_1", "recorded_at": "2026-12-27T05:19:25.639592Z", "revision": "45b53d9a2", "services": {"runtime-api": "45b53d9a2", "caddy": None},
          "verification": {"result": "matched", "role": "deploy-verifier", "at": "2026-12-27T05:30:00Z"}, "hold": None}


def since(epoch):
    return time.strftime("%a %Y-%m-%d %H:%M:%S EST", time.localtime(epoch))


@pytest.fixture
def spark(tmp_path):
    """The Spark as this script sees it: a release that is this repository's own files, a runtime, and what is asked over the network."""
    release = tmp_path / "releases" / COMMIT
    release.mkdir(parents=True)
    for name in ("crew", "instructions.md", "infrastructure"):
        (release / name).symlink_to(ROOT / name)
    (release / "RELEASE.json").write_text(json.dumps({"commit": COMMIT, "subject": "x", "merged": True}))
    (tmp_path / "current").symlink_to(f"releases/{COMMIT}")
    os.utime(tmp_path / "current", (NOW - 7200, NOW - 7200), follow_symlinks=False)
    runtime = tmp_path / "runtime/bin"
    runtime.mkdir(parents=True)
    (runtime / "buzz-acp").write_text("the build")
    (runtime / "buzz-build.commit").write_text("cc28660c\n")
    (runtime / "buzz-build.sha256").write_text(hashlib.sha256(b"the build").hexdigest() + "  buzz-acp\n")
    tool = runpy.run_path(str(TOOL))
    lock = (ROOT / "infrastructure/spark/bin/versions.lock").read_text()
    for name, key in tool["ADAPTERS"].items():
        where = tmp_path / "runtime/npm/lib/node_modules/@agentclientprotocol" / name
        where.mkdir(parents=True)
        version = next(line.split("=")[1].split()[0] for line in lock.splitlines() if line.startswith(key + "="))
        (where / "package.json").write_text(json.dumps({"version": version}))

    class Spark:
        home = tmp_path
        crew = {role: {"role": role, "active": "active", "since": since(NOW - 3600)}
                for role in ("mother", "ash", "ripley", "dallas", "parker", "brett")} | {"lambert": {"role": "lambert", "active": "inactive", "since": None}}
        spend = [{"role": "parker", "usd": 1.5, "budget_usd": 70, "read_at": NOW - 60, "current": True, "problem": None}]
        web = {"/health/agents": [{"agent_id": "max", "revision": "45b53d9a2"}], "/health/deploy": DEPLOY, "/rulesets": [{"id": 7}], "/rulesets/7": RULES}

        def record(self, held_out=()):
            def fetched(url):
                found = next(v for k, v in self.web.items() if url.endswith(k))
                if isinstance(found, Exception):
                    raise found
                return found
            tool["record"].__globals__.update(HOME=tmp_path, fetched=fetched, crewctl=lambda _release, what:
                                              {"crew": list(self.crew.values())} if what == "status" else {"roles": self.spend})
            return tool["record"](dict(held_out), NOW)
    Spark.tool = tool
    return Spark()


def test_it_names_everything_that_the_plan_lists(spark):
    out = spark.record({"s1": "a" * 64})
    assert out["attention"] == ["guarded_paths"]  # which doesn't exist before #125
    assert out["read_at"] == "2026-12-26T17:48:24-05:00"
    assert out["nostromo"]["commit"] == COMMIT and out["nostromo"]["in_use_since"] == "2026-12-26T15:48:24-05:00"
    assert out["nostromo"]["files"]["crew/manifest.yaml"] == hashlib.sha256((ROOT / "crew/manifest.yaml").read_bytes()).hexdigest()
    assert out["squadops"]["deploy"]["revision"] == "45b53d9a2" and out["squadops"]["agents"] == {"max": "45b53d9a2"}
    assert out["buzz"]["commit"] == "cc28660c" and set(out["pins"]["installed"]) == {"codex-acp", "claude-agent-acp"}
    assert out["roles"]["parker"]["model"] == "claude-sonnet-5-6" and out["roles"]["parker"]["started"] == "2026-12-26T16:48:24-05:00"
    assert out["roles"]["lambert"]["started"] is None
    assert set(out["governance"]) == {"backspring-labs/nostromo", "backspring-labs/squad-ops"}
    assert out["budget"]["parker"]["spent_usd"] == 1.5 and out["held_out"] == {"s1": "a" * 64}


def test_two_readings_of_one_configuration_differ_only_in_what_moves(spark):
    first, second = spark.record(), spark.record()
    assert first == second


@pytest.mark.parametrize("change,part,says", [
    (lambda s: s.crew["parker"].update(since=since(NOW - 9000)), "roles", "started before this release came into use: parker"),
    (lambda s: (s.home / "runtime/bin/buzz-acp").write_text("another"), "buzz", "not the build that was recorded: buzz-acp"),
    (lambda s: (s.home / "runtime/npm/lib/node_modules/@agentclientprotocol/codex-acp/package.json").write_text('{"version": "9.9.9"}'),
     "pins", "installed otherwise than pinned: codex-acp"),
    (lambda s: s.spend[0].update(current=False, problem="not read for an hour"), "budget", "parker: not read for an hour"),
], ids=["an earlier release", "another build", "another adapter", "old spending"])
def test_what_is_not_as_it_should_be_is_said_beside_what_was_found(spark, monkeypatch, change, part, says):
    monkeypatch.setattr(type(spark), "spend", [dict(r) for r in spark.spend])
    change(spark)
    out = spark.record()
    assert part in out["attention"] and out[part]["wrong"] == says and len(out[part]) > 1


@pytest.mark.parametrize("change,part", [
    (lambda s: s.web.update({"/health/agents": OSError()}), "squadops"), (lambda s: s.web.update({"/health/agents": []}), "squadops"),
    (lambda s: s.web.update({"/rulesets": OSError()}), "governance"), (lambda s: s.crew.pop("brett"), "roles"),
    (lambda s: (s.home / "runtime/bin/buzz-build.sha256").write_text(""), "buzz"), (lambda s: (s.home / "current/RELEASE.json").unlink(), "nostromo"),
    (lambda s: (s.home / "current/RELEASE.json").write_text('{"commit": "other", "merged": true}'), "nostromo"),
], ids=["squadops away", "no agent", "github away", "a role unlisted", "no build record", "no release record", "another release"])
def test_what_cannot_be_read_is_said_and_stops_nothing_else(spark, monkeypatch, change, part):
    monkeypatch.setattr(type(spark), "web", dict(spark.web))
    monkeypatch.setattr(type(spark), "crew", dict(spark.crew))
    change(spark)
    out = spark.record()
    assert out["attention"] == sorted(["guarded_paths", part], key=list(out).index) and set(out[part]) == {"unread"} and out[part]["unread"]


def says(code):
    return urllib.error.HTTPError("http://squadops/health/deploy", code, "x", {}, None)


UNVERIFIED = {"result": "none", "role": None, "at": None}
NOTHING = {"deploy_id": None, "recorded_at": None, "revision": None, "services": None, "verification": UNVERIFIED, "hold": None}


@pytest.mark.parametrize("answer", [says(404), NOTHING], ids=["a SquadOps from before the record", "one that recorded nothing"])
def test_a_squadops_without_a_deploy_record_still_names_its_agents(spark, monkeypatch, answer):
    monkeypatch.setattr(type(spark), "web", {**spark.web, "/health/deploy": answer})
    out = spark.record()
    assert out["squadops"] == {"deploy": None, "agents": {"max": "45b53d9a2"}} and "squadops" not in out["attention"]


@pytest.mark.parametrize("verification", [UNVERIFIED, DEPLOY["verification"], {**DEPLOY["verification"], "result": "not_matched"}], ids=lambda v: v["result"])
def test_a_deploy_record_is_given_with_what_its_verification_read(spark, monkeypatch, verification):
    monkeypatch.setattr(type(spark), "web", {**spark.web, "/health/deploy": {**DEPLOY, "verification": verification}})
    out = spark.record()
    assert out["squadops"]["deploy"] == {k: v for k, v in {**DEPLOY, "verification": verification}.items() if k != "hold"} and "squadops" not in out["attention"]


@pytest.mark.parametrize("answer,why", [
    (says(503), "HTTP 503"), (says(500), "HTTP 500"), (TimeoutError(), "TimeoutError"), (urllib.error.URLError("refused"), "URLError"),
    (http.client.IncompleteRead(b""), "IncompleteRead"), (ValueError(), "ValueError"),
    ({}, "the answer isn't a deploy record"), (None, "the answer isn't a deploy record"), ([DEPLOY], "the answer isn't a deploy record"), ({k: v for k, v in DEPLOY.items() if k != "services"}, "the answer isn't a deploy record"),
    ({**DEPLOY, "revision": None}, "it is incomplete"), ({**DEPLOY, "services": ["runtime"]}, "it is incomplete"), ({**DEPLOY, "services": {}}, "it is incomplete"),
    ({**DEPLOY, "services": {"runtime-api": 7}}, "it is incomplete"), ({**DEPLOY, "recorded_at": "yesterday"}, "it is incomplete"),
    ({**NOTHING, "revision": "45b53d9a2"}, "it is incomplete"),
    ({**NOTHING, "verification": DEPLOY["verification"]}, "it names no deploy, and a verification of one"),
    ({**NOTHING, "verification": {**UNVERIFIED, "at": DEPLOY["recorded_at"]}}, "it names no deploy, and a verification of one"),
    *[({**record, "verification": verification}, "it doesn't say whether it was verified")
      for record in (NOTHING, DEPLOY) for verification in (None, {}, "none", {"result": "none"})],
    *[({**DEPLOY, "verification": {**DEPLOY["verification"], **change}}, "its verification is incomplete")
      for change in ({"result": "none"}, {"result": "passed"}, {"result": None}, {"role": None}, {"role": ""}, {"at": None}, {"at": "yesterday"})],
], ids=lambda v: v if isinstance(v, str) else type(v).__name__)
def test_a_deploy_record_that_cannot_be_read_is_not_an_absent_one(spark, monkeypatch, capsys, answer, why):
    monkeypatch.setattr(type(spark), "web", {**spark.web, "/health/deploy": answer})
    out = spark.record()
    assert out["squadops"] == {"agents": {"max": "45b53d9a2"}, "unread": f"its deploy record: {why}"}
    assert out["attention"] == ["squadops", "guarded_paths"]
    spark.tool["main"].__globals__.update(record=lambda _held_out: out)
    monkeypatch.setattr("sys.argv", ["attempt-record"])
    assert spark.tool["main"]() == 1 and f"squadops: its deploy record: {why}" in capsys.readouterr().err


@pytest.mark.parametrize("text", ["s1", "s1=abc", "=" + "a" * 64, "a b=" + "a" * 64, "s1=" + "A" * 64])
def test_a_held_out_scenario_is_named_by_id_and_digest_only(text):
    tool = runpy.run_path(str(TOOL))
    with pytest.raises(Exception, match="ID=SHA256"):
        tool["scenario"](text)
