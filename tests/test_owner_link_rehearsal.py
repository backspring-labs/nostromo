"""The owner-link rehearsal's logic (infrastructure/jetson/rehearsal/owner-link).

The rehearsal itself needs Docker and the Spark's binaries, so it runs by hand
(infrastructure/jetson/bin/rehearse-owner-link.sh). These check what it rests on: that the stub
reads its commands once and reports usage in buzz-acp's shape, that the signed events are what the
relay and Desktop expect (a NIP-OA tag that verifies, a NIP-98 header bound to the request, Desktop's
kind:30177 record), and that the observer keeps ids and kinds but never content.
"""

import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OL = ROOT / "infrastructure" / "jetson" / "rehearsal" / "owner-link"
sys.path.insert(0, str(ROOT / "infrastructure" / "buzz" / "bin"))
import nostr_keys as nk  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(f"ol_{name}", OL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


stub = _load("stub_agent")
http = _load("nostr_http")
observer = _load("observer")

OWNER_SK = "11" * 32
AGENT_SK = "22" * 32
OWNER_PK = nk.xonly_pubkey(OWNER_SK)
AGENT_PK = nk.xonly_pubkey(AGENT_SK)
CH = "0f8e6c1a-1111-4222-8333-444455556666"
EV = "ab" * 32


def test_commands_are_read_in_order_with_their_arguments():
    text = f"Content: ol OL:REPLY:{CH}:r1 then OL:THREAD:{CH}:{EV}:t1 and OL:REACT:{EV}"
    assert stub.commands(text) == [
        ("REPLY", [CH, "r1"]), ("THREAD", [CH, EV, "t1"]), ("REACT", [EV]),
    ]


def test_a_command_seen_again_as_thread_context_does_not_run_twice():
    seen = set()
    first = stub.commands(f"OL:REPLY:{CH}:r1", seen)
    again = stub.commands(f"context: OL:REPLY:{CH}:r1\nnew: OL:MEM:m1", seen)
    assert first == [("REPLY", [CH, "r1"])]
    assert again == [("MEM", ["m1"])]


def test_each_command_maps_to_the_buzz_cli_call_an_agent_makes():
    assert stub.argv_for("REPLY", [CH, "r1"], "/b/buzz") == [
        ["/b/buzz", "messages", "send", "--channel", CH, "--content", "ol reply r1"]]
    assert stub.argv_for("MENTION", [CH, AGENT_PK, "x1"], "/b/buzz")[0][-4:] == [
        "--mention", AGENT_PK, "--content", "ol mention x1"]
    assert stub.argv_for("MEM", ["m1"], "/b/buzz") == [["/b/buzz", "mem", "set", "ol-m1", "ok"]]
    assert stub.argv_for("REPLY", ["only-one"], "/b/buzz") is None


def test_usage_is_reported_in_buzz_acps_usage_update_shape_and_grows_each_turn():
    one, two = stub.usage_notification("s1", 1), stub.usage_notification("s1", 2)
    assert one["method"] == "_goose/unstable/session/update"
    u1, u2 = one["params"]["update"], two["params"]["update"]
    assert u1["sessionUpdate"] == "usage_update" and one["params"]["sessionId"] == "s1"
    for field in ("accumulatedInputTokens", "accumulatedOutputTokens", "accumulatedTotalTokens"):
        assert u2[field] > u1[field]
    assert u1["accumulatedTotalTokens"] == u1["accumulatedInputTokens"] + u1["accumulatedOutputTokens"]


def test_the_nip_oa_tag_verifies_against_the_owner_for_that_agent():
    tag = json.loads(http.auth_tag(OWNER_SK, AGENT_PK))
    assert tag[:3] == ["auth", OWNER_PK, ""]
    msg = hashlib.sha256(f"nostr:agent-auth:{AGENT_PK}:".encode()).digest()
    assert nk.schnorr_verify(msg, OWNER_PK, tag[3])


def test_self_attestation_is_refused():
    try:
        http.auth_tag(OWNER_SK, OWNER_PK)
    except ValueError:
        return
    raise AssertionError("an owner attesting itself must be refused")


def test_the_nip98_header_binds_the_url_method_and_body():
    body = b'{"a":1}'
    header = http.nip98(OWNER_SK, "POST", "http://relay:3000/events", body)
    assert header.startswith("Nostr ")
    event = json.loads(base64.b64decode(header[6:]))
    tags = {t[0]: t[1] for t in event["tags"]}
    assert event["kind"] == 27235 and event["pubkey"] == OWNER_PK
    assert tags["u"] == "http://relay:3000/events" and tags["method"] == "POST"
    assert tags["payload"] == hashlib.sha256(body).hexdigest()
    assert tags["nonce"]
    assert nk.schnorr_verify(bytes.fromhex(event["id"]), OWNER_PK, event["sig"])


def test_the_agent_record_is_desktops_kind_30177_shape():
    content, tags = http.agent_record(AGENT_PK, "ol-agentA", "nostromo.spark/crew")
    assert json.loads(content) == {"parallelism": 1, "respond_to": "owner-only", "name": "ol-agentA"}
    assert tags == [["d", AGENT_PK], ["runtime", "nostromo.spark/crew"]]


def test_the_observer_keeps_ids_and_kinds_but_never_content_or_signatures():
    event = nk.sign_event(AGENT_SK, 24200, "secret telemetry", [["p", OWNER_PK], ["agent", AGENT_PK]])
    summary = observer.frame_summary(["EVENT", "ol", event])
    assert summary["kind"] == 24200 and summary["id"] == event["id"] and summary["pubkey"] == AGENT_PK
    assert "secret telemetry" not in json.dumps(summary) and event["sig"] not in json.dumps(summary)


def test_the_auth_answer_names_the_relay_and_the_challenge():
    e = observer.auth_event(OWNER_SK, "ws://relay:3000", "c-1")
    assert e["kind"] == 22242 and ["relay", "ws://relay:3000"] in e["tags"] and ["challenge", "c-1"] in e["tags"]


matrix = _load("matrix")


def test_the_matrix_lays_a_later_run_over_an_earlier_one(tmp_path):
    first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    first.write_text("\n".join(json.dumps(r) for r in [
        {"config": "C1", "measure": "link:agentA", "value": "none", "reading": ""},
        {"config": "C1", "measure": "24200:owner-sees", "value": "0", "reading": "bad filter"},
        {"config": "C2", "measure": "link:agentA", "value": "owner", "reading": ""},
    ]) + "\n")
    second.write_text(json.dumps({"config": "C1", "measure": "24200:owner-sees", "value": "2", "reading": ""}) + "\n")
    order, cells = matrix.merge([str(first), str(second)])
    assert order == ["link:agentA", "24200:owner-sees"]
    assert cells[("C1", "24200:owner-sees")]["value"] == "2"
    text = matrix.table(order, cells)
    assert "| `link:agentA` | none | owner | — | — | — | — |" in text
    assert "| `24200:owner-sees` | 2 | — |" in text


# --- the `all` run's exit status (review of 2026-12-20 at 2ae5fa4) ------------------------------

import os  # noqa: E402
import subprocess  # noqa: E402

SCRIPT = ROOT / "infrastructure" / "jetson" / "bin" / "rehearse-owner-link.sh"


def _run_all(tmp_path, failing):
    """Run `all` with a stand-in for each configuration that records it ran and fails as told."""
    calls = tmp_path / "calls"
    fake = tmp_path / "one-config.sh"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$1" >> "{calls}"\n'
        f'case " {" ".join(failing)} " in *" $1 "*) exit 1 ;; esac\n'
        "exit 0\n")
    fake.chmod(0o755)
    out = subprocess.run(["bash", str(SCRIPT), "all"], capture_output=True, text=True,
                         env={**os.environ, "OL_SELF": str(fake)})
    ran = calls.read_text().split() if calls.exists() else []
    return out, ran


def test_all_fails_when_every_configuration_fails(tmp_path):
    out, ran = _run_all(tmp_path, ["C1", "C2", "C3", "C4", "C5", "C6"])
    assert out.returncode != 0
    assert ran == ["C1", "C2", "C3", "C4", "C5", "C6"]
    assert "6 of 6 configurations failed" in out.stderr


def test_all_runs_the_rest_after_a_failure_and_names_the_failures(tmp_path):
    out, ran = _run_all(tmp_path, ["C2", "C5"])
    assert out.returncode != 0
    assert ran == ["C1", "C2", "C3", "C4", "C5", "C6"]
    assert "2 of 6 configurations failed: C2 C5" in out.stderr


def test_all_passes_only_when_every_configuration_completes(tmp_path):
    out, ran = _run_all(tmp_path, [])
    assert out.returncode == 0 and len(ran) == 6
    assert "all 6 configurations completed" in out.stdout
