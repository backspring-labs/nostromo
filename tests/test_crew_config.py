"""Validation of Nostromo's declarative crew configuration.

Implements the automated checks in Bootstrap Plan §7.10 and §24 against the
requirements in Platform Spec. Every test names the requirement it enforces.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CREW = ROOT / "crew"
ENV = ROOT / "runtime" / "env"

EXPECTED_AGENTS = {"mother", "ash", "ripley", "dallas", "parker", "brett", "lambert"}
SPARK_AGENTS = {"mother", "ripley", "dallas", "parker", "brett"}  # NSTR-RUN-001
# Retired 2026-09-14: no agent runs on the Mac (Operating Model §35.4), and the two roles this
# named are gaining GitHub identities, so it no longer describes anything true.
# MAC_AGENTS = {"ash", "lambert"}  # D-008
LOCAL_AGENTS = {"mother", "brett", "lambert"}  # NSTR-MOD-001, NSTR-MOD-002
REPO_WRITING_AGENTS = {"ripley", "parker"}  # NSTR-ID-006, plan §8.7

REQUIRED_AGENT_FIELDS = {
    "display_name",
    "capability",
    "host",
    "supervisor",
    "harness",
    "provider",
    "budget_profile",
    "workspace_profile",
    "respond_to",
    "buzz_pubkey",
    "nip05",
}

LANES = {  # Operating Model §23 and §24
    "a": ["IDEA_CREATED", "EXPLORING", "CONVERGING", "DESIGN_DRAFTING", "DALLAS_CHALLENGE", "REVISION", "PROPOSED", "OWNER_ACCEPTANCE",
          "ACCEPTED", "PLANNING", "IMPLEMENTING", "VERIFYING", "REVIEW", "READY_TO_MERGE", "MERGED", "OBSERVING", "CLOSED"],
    "b": ["FINDING", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING", "ESCALATED", "REVIEW", "MERGED", "OBSERVING", "CLOSED"],
}

# Secret-shaped values that must never appear in tracked files (NSTR-SEC-001, NSTR-PROJ-005).
SECRET_PATTERNS = {
    "openai/anthropic api key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "nostr secret key": re.compile(r"\bnsec1[02-9ac-hj-np-z]{58}\b"),
    "github token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "google api key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "pem private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "hex private key assignment": re.compile(r"(?i)(private_key|nsec|secret_key)\s*[=:]\s*[0-9a-f]{64}\b"),
}


@pytest.fixture(scope="session")
def manifest() -> dict:
    return yaml.safe_load((CREW / "manifest.yaml").read_text())


@pytest.fixture(scope="session")
def agents(manifest) -> dict:
    return manifest["agents"]


@pytest.fixture(scope="session")
def budgets() -> dict:
    return yaml.safe_load((CREW / "budgets.yaml").read_text())


@pytest.fixture(scope="session")
def capabilities() -> dict:
    return yaml.safe_load((CREW / "capabilities.yaml").read_text())["capabilities"]


@pytest.fixture(scope="session")
def lifecycle() -> dict:
    return yaml.safe_load((CREW / "lifecycle.yaml").read_text())


@pytest.fixture(scope="session")
def plugin() -> dict:
    return json.loads((ROOT / ".plugin" / "plugin.json").read_text())


# --- Roster (NSTR-PROJ-003, D-006) -------------------------------------------------


def test_roster_is_exactly_the_seven_canonical_agents(agents):
    assert set(agents) == EXPECTED_AGENTS


def test_every_agent_has_required_fields(agents):
    for name, agent in agents.items():
        missing = REQUIRED_AGENT_FIELDS - set(agent)
        assert not missing, f"{name} missing {sorted(missing)}"
        assert "model" in agent or "model_family" in agent, f"{name} needs model or model_family"


def test_display_names_are_unique(agents):
    names = [a["display_name"] for a in agents.values()]
    assert len(names) == len(set(names))


# The provider named first on the Buzz profile's model label (sync-profiles.sh), so a provider
# change that forgets the label fails here rather than showing a wrong model to the owner.
LABEL_PREFIX = {"anthropic": "Anthropic ", "openai": "OpenAI ", "chatgpt": "OpenAI ",
                "gemini": "Google ", "ollama": "Local ", "tensorfold": "Local "}


def test_every_agent_labels_its_model_under_its_provider(agents):
    for name, agent in agents.items():
        label = agent.get("model_label", "")
        prefix = LABEL_PREFIX.get(agent["provider"])
        assert prefix, f"{name}: no label prefix for provider {agent['provider']!r}"
        assert label.startswith(prefix) and len(label) > len(prefix), \
            f"{name}: model_label {label!r} should start {prefix!r}"


def test_metered_codex_roles_cap_their_context(agents):
    # Every model call re-sends the session so far; without these the 2026-10-01 review re-sent a
    # median 115K tokens per call. launch-role.sh writes them into ~/.codex/config.toml.
    for name, agent in agents.items():
        if agent["harness"] != "codex-acp" or agent["provider"] != "openai":
            continue
        tool = agent.get("codex_tool_output_token_limit")
        compact = agent.get("codex_auto_compact_token_limit")
        assert isinstance(tool, int) and 1000 <= tool <= 10000, f"{name}: tool output limit {tool!r}"
        assert isinstance(compact, int) and 20000 <= compact <= 200000, f"{name}: compaction limit {compact!r}"


def test_metered_claude_roles_cap_their_context(agents):
    # The same for Claude Code, whose own defaults are 30,000 characters, 25,000 tokens and a summary near 400,000.
    for name, agent in agents.items():
        if agent["harness"] != "claude-agent-acp":
            continue
        assert 1000 <= agent["claude_tool_output_token_limit"] <= 10000, name
        assert 1000 <= agent["claude_file_read_token_limit"] <= 25000, name
        assert 100000 <= agent["claude_auto_compact_token_limit"] <= 200000, name  # it takes none under 100,000
        assert agent["claude_prompt_cache_ttl"] == "1h", name  # they wait longer than five minutes, for tests and for each other


def test_metered_roles_start_fresh_after_idle(agents):
    # buzz-acp never reloads a session, so tearing the idle pool down is what gives the next message a
    # fresh one. Without it, a DM the next morning re-sends yesterday's whole session on every call.
    for name, agent in agents.items():
        if (agent["harness"], agent["provider"]) not in {("codex-acp", "openai"), ("claude-agent-acp", "anthropic")}:
            continue
        idle = agent.get("idle_pool_sleep_s")
        assert isinstance(idle, int) and 600 <= idle <= 86400, f"{name}: idle_pool_sleep_s {idle!r}"


def _codex_config_written_for(provider: str, model: str) -> dict:
    """Run launch-role.sh's own config-writing block and parse the TOML it produces."""
    try:
        import tomllib as toml_parser  # Python 3.11+
    except ImportError:
        toml_parser = pytest.importorskip("tomli")
    text = (ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh").read_text()
    block = re.search(r'\n(\s*\{\n\s*echo "# Written by launch-role\.sh.*?\n\s*\}) > "\$HOME/\.codex/config\.toml\.new"',
                      text, re.S)
    assert block, "launch-role.sh's Codex config block was not found"
    env = {"PATH": "/usr/bin:/bin", "PROVIDER": provider, "PINNED": model, "EFFORT_LEVEL": "medium",
           "CODEX_TOOL_LIMIT": "4000", "CODEX_COMPACT_LIMIT": "100000"}
    out = subprocess.run(["bash", "-c", block.group(1)], env=env, capture_output=True, text=True, check=True)
    return toml_parser.loads(out.stdout)


def test_api_key_codex_roles_use_no_websocket():
    # The built-in provider's Responses WebSocket stays open between turns; on 2026-10-03 Ripley's went
    # stale after 12 idle hours and her next request hung for the full 300 s idle timeout. The fix is a
    # provider of our own, over HTTPS, with a short idle timeout. Parsed rather than grepped: the block
    # opens a TOML table, and a top-level key written after it would silently land inside the table.
    config = _codex_config_written_for("openai", "gpt-6.2-sol")
    assert config["model"] == "gpt-6.2-sol"
    assert config["model_reasoning_effort"] == "medium"  # the adapter offers no effort for a model its Codex doesn't know
    assert config["tool_output_token_limit"] == 4000
    assert config["model_provider"] == "openai-http"
    provider = config["model_providers"]["openai-http"]
    assert provider["supports_websockets"] is False
    assert provider["env_key"] == "OPENAI_API_KEY"
    assert provider["base_url"] == "https://api.openai.com/v1"
    assert provider["stream_idle_timeout_ms"] <= 120000


def test_chatgpt_codex_role_keeps_the_builtin_provider():
    # A ChatGPT sign-in is served through the built-in provider; a provider of our own would bypass it.
    config = _codex_config_written_for("chatgpt", "gpt-6-astra")
    assert "model_provider" not in config and "model_providers" not in config


def test_metered_models_have_a_dated_price(agents):
    # token-report.sh turns tokens into dollars from crew/prices.yaml; a model with no entry would
    # report no cost at all, and an entry without a check date could not warn when it went stale.
    import datetime
    prices = yaml.safe_load((CREW / "prices.yaml").read_text())["models"]
    for name, agent in agents.items():
        if (agent["harness"], agent["provider"]) not in {("codex-acp", "openai"), ("claude-agent-acp", "anthropic")}:
            continue
        entry = prices.get(agent["model"])
        assert entry, f"{name}: no price for {agent['model']} in crew/prices.yaml"
        for key in ("input", "cached_input", "cache_write", "output"):
            assert isinstance(entry.get(key), (int, float)) and entry[key] > 0, f"{agent['model']}: {key}"
        assert isinstance(entry.get("checked"), datetime.date), f"{agent['model']}: no checked date"
        assert entry.get("source", "").startswith("https://"), f"{agent['model']}: no source"


def test_every_price_names_the_company_that_is_paid(agents):
    """The budget ledger counts each call at the company of its model, so a wrong one would count at the wrong place."""
    from runtime.budget.ledger import PAID_FROM
    from runtime.campaigns.review import MODELS as CHECKS
    prices = yaml.safe_load((CREW / "prices.yaml").read_text())["models"]
    site = {"openai": "https://developers.openai.com/", "anthropic": "https://platform.claude.com/"}
    for model, entry in prices.items():
        assert entry["source"].startswith(site[entry.get("provider")]), model
    profiles = yaml.safe_load((CREW / "budgets.yaml").read_text())["profiles"]
    for role in ("ripley", "parker", "dallas"):
        agent = agents[role]
        assert prices[agent["model"]]["provider"] == agent["provider"], role
        assert profiles[agent["budget_profile"]].get("paid_from", "cash") == PAID_FROM[agent["provider"]], role
        if role in CHECKS:
            assert prices[CHECKS[role]]["provider"] == agent["review_provider"], role


def test_model_labels_stay_out_of_display_names(agents):
    # Crew @mentions resolve on the exact display name (buzz CLI, resolve_content_mentions);
    # "Dallas (Opus 5.5)" would make "@Dallas" fail to notify.
    for name, agent in agents.items():
        assert agent["model_label"] not in agent["display_name"], name
        assert "(" not in agent["display_name"], name


# --- Identity (NSTR-ID-001, NSTR-ID-004) ---------------------------------------------


def test_public_keys_are_unique_when_set(agents, manifest):
    keys = [a["buzz_pubkey"] for a in agents.values() if a["buzz_pubkey"]]
    owner = manifest.get("owner", {}).get("buzz_pubkey")
    if owner:
        keys.append(owner)
    assert len(keys) == len(set(keys)), "duplicate Buzz public keys"


def test_public_keys_are_hex64_when_set(agents, manifest):
    hex64 = re.compile(r"^[0-9a-f]{64}$")
    candidates = {n: a["buzz_pubkey"] for n, a in agents.items()}
    candidates["owner"] = manifest.get("owner", {}).get("buzz_pubkey")
    for name, key in candidates.items():
        if key is not None:
            assert hex64.match(key), f"{name} buzz_pubkey is not a 64-char hex pubkey"


# --- NIP-05 handles (Platform Spec §20, plan §12.5) ---------------------------------

NIP05 = re.compile(r"^[a-z0-9._-]+@[a-z0-9.-]+$")


def test_nip05_handles_follow_agent_name_at_relay_host(agents, manifest):
    host = manifest["relay"]["hostname"]
    for name, agent in agents.items():
        handle = agent["nip05"]
        assert NIP05.match(handle), f"{name}: {handle} is not local@domain"
        local, domain = handle.split("@", 1)
        assert local == name, f"{name}: NIP-05 local part must equal the agent name"
        assert domain == host, f"{name}: NIP-05 domain must match relay hostname {host}"


def test_nip05_handles_are_unique_including_owner(agents, manifest):
    handles = [a["nip05"] for a in agents.values()] + [manifest["owner"]["nip05"]]
    assert len(handles) == len(set(handles))


def test_relay_is_private(manifest):
    assert manifest["relay"]["exposure"] == "private-tailnet"


# --- GitHub identity (NSTR-ID-006, plan §8.7) ----------------------------------------


def test_repo_writing_roles_declare_a_github_identity(agents):
    for name in REPO_WRITING_AGENTS:
        assert agents[name].get("github_identity"), f"{name} needs a GitHub App identity"
        assert agents[name].get("branch_namespace") == f"nostromo/{name}", name


def test_github_identities_are_unique_and_never_the_owner(agents, manifest):
    owner_login = manifest["owner"]["github_login"]
    identities = [a["github_identity"] for a in agents.values() if a.get("github_identity")]
    assert len(identities) == len(set(identities)), "duplicate GitHub identities"
    assert owner_login not in identities, "a crew member must not reuse the owner's GitHub login"


def test_a_declared_github_identity_is_backed_by_a_registered_app(agents):
    """Derive the invariant instead of listing roles.

    This replaces a test that asserted the *Mac* agents had no GitHub identity, using host as a
    proxy for read-only. Both premises expired: no agent runs on the Mac, and Operating Model §45.4
    gives Ash an App for `tests/**` and Lambert one for `education/`. A hardcoded set would have
    gone quietly wrong; this cannot.
    """
    for name, agent in agents.items():
        identity = agent.get("github_identity")
        gh = agent.get("github")
        if identity:
            assert gh, f"{name} declares github_identity {identity!r} but has no registered App"
            assert gh.get("app_id"), f"{name}: App recorded without an app_id"
            assert gh.get("bot_user_id"), f"{name}: App recorded without a bot_user_id"
        else:
            assert not gh, f"{name} has App details but no github_identity — one of the two is wrong"


def test_repo_writing_templates_carry_github_app_fields():
    wanted = {"GITHUB_APP_ID", "GITHUB_APP_INSTALLATION_ID", "GITHUB_APP_PRIVATE_KEY_FILE"}
    for name in REPO_WRITING_AGENTS:
        keys = set(_assignments((ENV / f"{name}.env.example").read_text()))
        assert wanted <= keys, f"{name}: missing {wanted - keys}"
        assert not any(k in keys for k in ("GH_TOKEN", "GITHUB_TOKEN")), f"{name}: tokens are minted, never stored"


# --- Host and supervisor (NSTR-RUN-001, NSTR-RUN-002, D-007, D-008) -----------------


def test_spark_agents_are_supervised_by_systemd(agents):
    """Bootstrap Plan §13's amendment, 2026-09-15: systemd owns existence, Herdr observes.

    This asserted `herdr` until 2026-09-23, eight days after the amendment moved every role to
    `nostromo@<role>` units. Herdr as supervisor meant one crashed server took the whole crew, a
    closed session deleted an agent, and nothing came back after a reboot.
    """
    for name in SPARK_AGENTS:
        assert agents[name]["host"] == "spark", name
        assert agents[name]["supervisor"] == "systemd", name


def test_no_agent_runs_on_the_mac(agents):
    """The Mac is a pure cockpit (Operating Model §35.4).

    This replaces an earlier test asserting Ash and Lambert run on the Mac, which was
    Platform Spec's design. Moving them to the Spark gives one agent host, one supervisor, one
    launcher path and one permission model, and lets the Mac close without crew impact. It was
    also enforced the hard way on 2026-09-13, when Buzz Desktop provisioned three agents there
    and they had to be removed.
    """
    on_mac = [n for n, a in agents.items() if a.get("host") == "mac"]
    assert not on_mac, f"these agents are on the Mac and should be on the Spark: {on_mac}"


def test_every_agent_has_its_own_unix_account(agents):
    """One account per role is what makes per-role controls deterministic rather than advisory.

    Under a shared account an agent could read any sibling's keys and act as that role, which
    would make "Dallas reviewed this" unfalsifiable.
    """
    accounts = {n: a.get("unix_account") for n, a in agents.items()}
    missing = [n for n, u in accounts.items() if not u]
    assert not missing, f"no unix_account recorded for: {missing}"
    assert all(u == n for n, u in accounts.items()), f"account must equal the role name: {accounts}"
    assert len(set(accounts.values())) == len(accounts), "two roles share a Unix account"


# --- Model and harness bindings (NSTR-MOD-001 .. NSTR-MOD-007, D-013) ---------------


def test_local_agents_use_local_inference_via_buzz_agent(agents):
    """Mother and Brett moved from OpenCode ACP to buzz-agent on 2026-09-16.

    An A/B with everything but the harness held constant showed the delivery defect was the harness
    (wp6-mother-launch-adapter-2026-09-16.md). crew/opencode/ is kept as the record of the profiles
    WP-4 §11.11 probed; the launcher does not read it, so those profiles are not what bounds either role.
    Local inference is the Spark's engine, TensorFold since 2026-10-13, with Ollama the rollback.
    """
    for name in LOCAL_AGENTS:
        assert agents[name]["provider"] in ("ollama", "tensorfold"), name
        assert agents[name]["harness"] == "buzz-agent", name
        assert agents[name]["budget_profile"] == "local", name
        # Each keeps an Ollama tag, so a rollback is a one-line provider change.
        assert agents[name].get("ollama_tag"), name


def test_tensorfold_roles_fit_the_served_window(manifest, agents):
    # The squad's recipe serves a 65,536-token window, and TensorFold refuses a request whose prompt
    # plus max_completion_tokens overflow it. launch-role.sh sets the output cap from here and the
    # context budget from what remains, so the cap must leave a usable prompt.
    tf = manifest["tensorfold"]
    assert tf["url"].startswith("http://127.0.0.1:") and tf["url"].endswith("/v1")
    assert tf["health"].startswith("http://127.0.0.1:")
    assert 1024 <= tf["max_output_tokens"] <= tf["context_tokens"] // 4
    for name, agent in agents.items():
        if agent["provider"] == "tensorfold":
            assert agent.get("model"), f"{name}: a TensorFold role names the served id"
            assert agent["harness"] == "buzz-agent", name


def test_ripley_and_parker_use_anthropic_with_distinct_boundaries(agents):
    for name in ("ripley", "parker"):
        assert agents[name]["provider"] == "anthropic", name
        assert agents[name]["harness"] == "claude-agent-acp", name
    assert agents["ripley"]["budget_profile"] != agents["parker"]["budget_profile"]
    assert agents["ripley"]["provider_boundary"] != agents["parker"]["provider_boundary"]


def test_dallas_uses_openai_independently_of_those_whose_work_dallas_reviews(agents):
    dallas = agents["dallas"]
    assert dallas["provider"] == "openai"
    assert dallas["harness"] == "codex-acp"
    for author in ("ripley", "parker"):
        assert dallas["provider"] != agents[author]["provider"], "NSTR-COL-004 model-family independence"
        assert dallas["harness"] != agents[author]["harness"]


def test_the_manifest_says_what_rules_on_a_campaign_and_what_checks_it(agents):
    # Those two are programs of the broker's with models of their own, and still of two companies.
    from runtime.campaigns.review import MODELS
    assert {name: agent["review_model"] for name, agent in agents.items() if "review_model" in agent} == MODELS
    assert agents["ripley"]["review_provider"] != agents["dallas"]["review_provider"]


def test_ash_is_subscription_backed(agents):
    assert agents["ash"]["provider"] == "chatgpt"
    assert agents["ash"]["budget_profile"] == "chatgpt-plus"


# --- Author policy (NSTR-SEC-003, NSTR-ID-005, D-019) --------------------------------


def test_no_agent_responds_to_anyone(agents):
    for name, agent in agents.items():
        assert agent["respond_to"] != "anyone", name


def test_every_agent_uses_allowlist(agents):
    for name, agent in agents.items():
        assert agent["respond_to"] == "allowlist", name


# --- Capability routing (NSTR-COL-003, plan §16.4) -----------------------------------


def test_capability_map_resolves_to_valid_agents(capabilities, agents):
    for capability, agent in capabilities.items():
        assert agent in agents, f"{capability} -> {agent} is not a crew member"


def test_each_capability_routes_to_exactly_one_agent():
    """Mother resolves by name and must never have to choose.

    yaml.safe_load keeps the last of two duplicate keys without a word, so a capability declared
    twice would route silently to whichever came second. Read the keys from the text instead.
    """
    text = (CREW / "capabilities.yaml").read_text().split("capabilities:", 1)[1]
    keys = re.findall(r"(?m)^  ([a-z_]+):", text)
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    assert not dupes, f"declared more than once: {dupes}"


def test_every_agent_is_routable_by_its_primary_capability(capabilities, agents):
    """An agent may hold several capabilities; the manifest names its primary one.

    This replaced a one-capability-per-agent bijection on 2026-09-23. That rule broke when Brett
    gained repository_evidence (2026-09-20), and Operating Model §45.1 gives Ash five and Lambert
    two. What still has to hold: every agent is reachable, and its primary routes back to it.
    """
    assert set(capabilities.values()) == set(agents), "an agent no capability routes to"
    for name, agent in agents.items():
        primary = agent["capability"]
        assert capabilities.get(primary) == name, f"{name}: primary {primary!r} routes to {capabilities.get(primary)!r}"


def test_brett_holds_no_concluding_capability(capabilities):
    """Operating Model §2.1, owner decision: Brett implements and never concludes.

    Mother routes by capability name, so a concluding name on Brett is a routing bug, not a label.
    `verification` was that name until 2026-09-23.
    """
    concluding = {"verification", "qa", "review", "adversarial_review", "approval", "acceptance"}
    held = {c for c, a in capabilities.items() if a == "brett"}
    assert not held & concluding, f"brett holds {sorted(held & concluding)}"


@pytest.mark.parametrize("role", ["brett", "lambert"])
def test_a_local_workers_turn_is_bounded_and_the_instructions_say_the_same(agents, role):
    """The owner's figures: the rounds of 2026-12-27, the minutes of 2026-12-30.

    They read them in the prompt, and the launcher takes them from the manifest."""
    agent = agents[role]
    assert (agent["max_rounds"], agent["max_turn_duration"]) == (80, 1500)
    prompt = " ".join((ROOT / f"crew/prompts/base-{role}.md").read_text().split())
    assert f"{agent['max_rounds']} model rounds per turn and a {agent['max_turn_duration'] // 60}-minute turn bound" in prompt


def test_every_role_has_a_session_for_each_thread(agents):
    """The harness's default is one for the whole channel: a task then begins with every earlier thread's history."""
    assert {name: a.get("session_policy") for name, a in agents.items()} == dict.fromkeys(agents, "thread")


def test_every_role_s_session_ends_and_bretts_after_one_turn(agents):
    """Unset means never. Brett's local window is the smallest, and a session that got stuck must not take the next message."""
    turns = {name: a.get("max_turns_per_session", 0) for name, a in agents.items()}
    assert min(turns.values()) > 0 and turns["brett"] == 1, turns


def test_bretts_ended_sessions_are_cleared_when_he_is_idle(agents):
    """buzz-agent keeps every ended session and its tool process until its worker ends (outside review, 2026-12-30)."""
    brett = agents["brett"]
    assert brett["harness"] == "buzz-agent" and 0 < brett["idle_pool_sleep_s"] <= 600


def test_brett_gives_a_test_run_more_than_the_tools_two_minutes_and_less_than_the_idle_limit(agents):
    """The shell tool kills a command after 120 s by default; the harness ends a turn that is silent for `idle_timeout`."""
    prompt = " ".join((ROOT / "crew/prompts/base-brett.md").read_text().split())
    allowed = int(re.search(r"`timeout_ms` (\d+) on the shell call, and `-n 3` for pytest", prompt)[1]) / 1000
    assert 120 < allowed < agents["brett"].get("idle_timeout", 600)


def test_brett_is_told_to_keep_the_list_that_holds_a_turn_open():
    """Without a list, the launcher's MCP_HOOK_SERVERS has nothing to hold on to. An open one must not push past a refusal."""
    prompt = " ".join((ROOT / "crew/prompts/base-brett.md").read_text().split())
    assert "Keep the task's steps in the `todo` tool" in prompt
    assert "down to the last steps: push, pull request, report" in prompt
    assert "When something stops you, post it and empty the list" in prompt


# --- Budgets (NSTR-BUD-001 .. NSTR-BUD-005, D-017) -----------------------------------


def _configured_envelope(budgets) -> int:
    return sum(
        p["amount_usd"]
        for p in budgets["profiles"].values()
        if p["type"] in {"fixed", "provider_hard_limit"} and "paid_from" not in p
    )


def test_configured_cash_envelope_is_45_under_150_ceiling(budgets):
    envelope = _configured_envelope(budgets)
    ceiling = budgets["monthly_incremental_ceiling_usd"]
    assert envelope == 45
    assert ceiling == 150
    assert envelope < ceiling


def test_ripley_and_parker_are_paid_from_the_claude_credits_and_each_is_within_them(budgets):
    """A profile outside the cash ceiling has to be one of Anthropic's (D-N24). Together the two may add up to more than
    the credits (D-N25): the ledger holds them within them (test_budget_ledger.py), and so does Anthropic's limit."""
    credited = {name: p for name, p in budgets["profiles"].items() if "paid_from" in p}
    assert set(credited) == {"ripley", "parker"}
    assert all(p["paid_from"] == "claude_credits" and p["provider"] == "anthropic" for p in credited.values())
    assert max(p["amount_usd"] for p in credited.values()) < budgets["monthly_claude_credits_usd"] == 100


def test_role_caps_match_specification(budgets):
    profiles = budgets["profiles"]
    assert profiles["parker"]["amount_usd"] == 45
    assert profiles["ripley"]["amount_usd"] == 75
    assert profiles["dallas"]["amount_usd"] == 25
    assert profiles["chatgpt-plus"]["amount_usd"] == 20


def test_every_budget_profile_referenced_exists(agents, budgets):
    for name, agent in agents.items():
        assert agent["budget_profile"] in budgets["profiles"], name


def test_hard_limit_profiles_name_their_boundary(budgets, agents):
    for profile_name, profile in budgets["profiles"].items():
        if profile["type"] == "provider_hard_limit":
            assert agents[profile_name]["provider"] == profile["provider"]
            assert agents[profile_name]["provider_boundary"] == profile["boundary"]


# --- Lifecycle (Platform Spec §14) ------------------------------------------------------


def test_the_two_lifecycles_match_the_operating_model(lifecycle):
    assert {name: list(lane["states"]) for name, lane in lifecycle["lanes"].items()} == LANES
    assert {name: lane["initial"] for name, lane in lifecycle["lanes"].items()} == {"a": "IDEA_CREATED", "b": "FINDING"}


# --- Persona Pack manifest (D-022) -----------------------------------------------------


def test_plugin_personas_match_roster(plugin, agents):
    listed = {Path(p).name.removesuffix(".persona.md") for p in plugin["personas"]}
    assert listed == set(agents)
    assert plugin["pack_instructions"] == "instructions.md"
    assert (ROOT / plugin["pack_instructions"]).exists()


def test_plugin_defaults_do_not_bind_a_model(plugin):
    # Runtime bindings come from the Nostromo launcher, not pack defaults (D-023).
    assert "model" not in plugin.get("defaults", {})


# --- Environment templates (NSTR-PROJ-005, NSTR-MOD-006, NSTR-BUD-007) ---------------


def _assignments(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def test_every_agent_has_an_env_template_with_buzz_key(agents):
    for name in agents:
        path = ENV / f"{name}.env.example"
        assert path.exists(), path
        assert "BUZZ_PRIVATE_KEY" in _assignments(path.read_text()), name


def test_ash_template_defines_no_api_key(agents):
    keys = _assignments((ENV / "ash.env.example").read_text())
    assert "OPENAI_API_KEY" not in keys
    assert "CODEX_API_KEY" not in keys


def test_local_agent_templates_define_no_provider_keys():
    for name in LOCAL_AGENTS:
        keys = _assignments((ENV / f"{name}.env.example").read_text())
        forbidden = {k for k in keys if k.endswith("_API_KEY")}
        assert not forbidden, f"{name}: {forbidden}"


def test_cloud_templates_carry_only_their_own_provider_key():
    expected = {
        "ripley": {"ANTHROPIC_API_KEY"},
        "parker": {"ANTHROPIC_API_KEY"},
        "dallas": {"OPENAI_API_KEY"},
    }
    for name, wanted in expected.items():
        keys = {k for k in _assignments((ENV / f"{name}.env.example").read_text()) if k.endswith("_API_KEY")}
        assert keys == wanted, f"{name}: {keys}"


def test_templates_contain_placeholders_only():
    for path in ENV.glob("*.env.example"):
        for key, value in _assignments(path.read_text()).items():
            is_placeholder = (value.startswith("<") and value.endswith(">")) or value.startswith("wss://<")
            assert is_placeholder, f"{path.name}: {key} does not look like a placeholder"


# --- Secret scan over every tracked file (NSTR-SEC-001, plan §18.3) ---------------------


def _tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    return [ROOT / p for p in out.decode().split("\0") if p]


def test_no_secret_shaped_values_in_tracked_files():
    findings = []
    for path in _tracked_files():
        if path.suffix in {".png", ".jpg", ".gif", ".lock"} or not path.is_file():
            continue
        text = path.read_text(errors="ignore")
        for label, pattern in SECRET_PATTERNS.items():
            for match in pattern.finditer(text):
                findings.append(f"{path.relative_to(ROOT)}: {label}: {match.group(0)[:12]}...")
    assert not findings, "\n".join(findings)


GITHUB_IDENTITY_FIELDS = {
    "app_slug",
    "app_id",
    "installation_id",
    "bot_login",
    "bot_user_id",
    "commit_email",
    "installed_on",
    "permissions",
}


def test_repo_writing_roles_carry_a_resolved_github_identity(agents):
    """WP-1 §8.7: slug, App id, installation id and bot login are recorded non-secret."""
    for name in REPO_WRITING_AGENTS:
        gh = agents[name].get("github")
        assert gh, f"{name}: no resolved github block"
        assert GITHUB_IDENTITY_FIELDS <= set(gh), f"{name}: missing {GITHUB_IDENTITY_FIELDS - set(gh)}"
        assert gh["app_slug"] == f"nostromo-{name}"
        assert gh["bot_login"] == f"nostromo-{name}[bot]"
        assert isinstance(gh["app_id"], int) and isinstance(gh["installation_id"], int)


def test_bot_commit_email_matches_the_bot_user_id(agents):
    """The launcher sets GIT_AUTHOR_EMAIL from this; a mismatch misattributes every commit."""
    for name in REPO_WRITING_AGENTS:
        gh = agents[name]["github"]
        assert gh["commit_email"] == f"{gh['bot_user_id']}+{gh['bot_login']}@users.noreply.github.com"


def test_crew_apps_are_installed_only_on_squad_ops(agents):
    """An App reaching a second repository is a boundary this design does not grant."""
    for name in REPO_WRITING_AGENTS:
        assert agents[name]["github"]["installed_on"] == ["backspring-labs/squad-ops"]


def test_crew_apps_hold_no_administrative_permission(agents):
    """Administration, workflows or actions would let an agent alter the rules that constrain it."""
    allowed = {"contents", "issues", "pull_requests", "metadata"}
    for name in REPO_WRITING_AGENTS:
        perms = agents[name]["github"]["permissions"]
        assert set(perms) <= allowed, f"{name}: unexpected {set(perms) - allowed}"
        assert perms["metadata"] == "read"


def _thread_context(role, manifest=None, env=None):
    """launch-role.sh's own lines on the thread context, with its own reader of the manifest."""
    text = (ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh").read_text()
    reader = re.search(r"^yaml_agent\(\) \{.*?^\}$", text, re.M | re.S)[0]
    lines = re.search(r'^CONTEXT_MESSAGES=.*?^\[\[ -n "\$CONTEXT_MESSAGES" \]\][^\n]*$', text, re.M | re.S)[0]
    script = f'set -uo pipefail\ndie() {{ echo "$*" >&2; exit 1; }}\n{reader}\n{lines}\necho ${{CONTEXT_ARG[@]+"${{CONTEXT_ARG[@]}}"}}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30,
                          env={"PATH": os.environ["PATH"], "ROLE": role, "MANIFEST": str(manifest or ROOT / "crew" / "manifest.yaml"), **(env or {})})


def test_mothers_thread_context_is_set_in_the_manifest_and_reaches_the_harness():
    # Plan §2.2, issue #56. The other roles keep the harness's own default.
    assert _thread_context("mother").stdout.strip() == "--context-message-limit 12"
    assert _thread_context("ripley").stdout.strip() == ""
    launcher = (ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh").read_text()
    assert '${CONTEXT_ARG[@]+"${CONTEXT_ARG[@]}"} \\\n' in launcher[launcher.rindex("--max-turns-per-session"):]


@pytest.mark.parametrize("value,passes", [("0", True), ("100", True), ("101", False), ("-1", False), ("many", False)])
def test_a_thread_context_that_the_harness_would_refuse_stops_the_launch_with_the_reason(value, passes):
    done = _thread_context("mother", env={"NOSTROMO_CONTEXT_MESSAGES": value})
    assert (done.returncode == 0) is passes
    assert passes or "context_message_limit must be 0 to 100" in done.stderr


def test_mother_has_forty_rounds_and_is_told_how_a_command_outlives_her_turn():
    """The owner's figure of 2027-01-01: at 24, two of her three turns in one app build were cut off."""
    assert yaml.safe_load((CREW / "manifest.yaml").read_text())["agents"]["mother"]["max_rounds"] == 40
    told = (CREW / "prompts" / "base-mother.md").read_text()
    assert "setsid nohup bash" in told and "< /dev/null &" in told
