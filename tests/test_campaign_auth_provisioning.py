"""The broker's five SquadOps clients: what they may hold, what is done about one that holds more, and
which prepared keys the installer takes (prepare-campaign-auth.py, install-campaign-control.sh).

`Realm` answers the few Keycloak admin routes the script uses. How it treats composites, scope mappings
and repeated grants was read from Keycloak 24.0.5, the version SquadOps runs.
"""
import base64
import datetime
import importlib.util
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure" / "spark" / "bin" / "prepare-campaign-auth.py"
INSTALLER = SCRIPT.with_name("install-campaign-control.sh")
SOMEBODY = pwd.getpwnam("nobody").pw_uid  # an account every machine has, with an ID the installer takes for an owner's
spec = importlib.util.spec_from_file_location("prepare_campaign_auth", SCRIPT)
provisioning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provisioning)

EXPECTED = {"campaign-operations": {"campaign-supervisor"}, "campaign-review": {"campaign-supervisor"},
            "campaign-evidence": {"campaign-triage"}, "crew-deploy-operations": {"deployer"}, "crew-deploy-verification": {"deploy-verifier"}}
PRINCIPALS = {"control": "campaign-operations", "review": "campaign-review", "read": "campaign-evidence",
              "deploy": "crew-deploy-operations", "verify": "crew-deploy-verification"}
SCOPES = {"campaign-supervisor": {"campaigns:supervise", "cycles:read"}, "campaign-triage": {"campaigns:read"},
          "deployer": {"deploys:read", "deploys:execute"}, "deploy-verifier": {"deploys:read", "deploys:verify"},
          "operator": {"cycles:write"}}  # enough of SquadOps's role table for what is tested here


class Realm:
    """Clients by name, each with the roles its service account holds and its scope mappings allow."""

    def __init__(self):
        self.clients, self.writes, self.composites = {}, [], {}
        self.now, self.wrote_at = lambda: 0, 0
        self.people = {"squadops-admin": {"admin", "viewer"}, "squadops-supervisor": {"campaign-supervisor"}}
        self.about, self.settings = {"squadops-admin": {"email": "before@private.example"}}, {}
        self.scope_mappings = [{"clientScope": "offline_access", "roles": ["offline_access"]}]

    def add(self, name, key, roles):
        self.clients[name] = SimpleNamespace(held=set(roles), allowed=set(roles), body={
            "id": "id-" + name, "clientId": name,
            "attributes": {"nostromo.managed_by": "campaign-broker-v1", "jwt.credential.public.key": key}})

    def token_roles(self, name):
        """A token carries a role only if the account holds it and the scope mappings allow it."""
        return self.expand(self.clients[name].held) & self.expand(self.clients[name].allowed)

    def expand(self, roles):
        return set(roles).union(*(self.composites.get(r, set()) for r in roles))

    def export(self):
        """Keycloak's partial export, in the shape 24.0.5 gives it: a client's grants are in two places, neither in the client."""
        named = sorted(self.clients.items())
        return {"realm": "squadops-local", "accessTokenLifespan": 600, **self.settings, "clients": [{**c.body, "secret": "**********"} for _, c in named],
                "roles": {"realm": [{"id": "r-" + r, "name": r, "composite": r in self.composites} for r in [*SCOPES, *self.composites]]},
                "users": [{"id": "account-" + c.body["id"], "username": "service-account-" + n, "serviceAccountClientId": n,
                           "realmRoles": sorted(c.held | {"default-roles-squadops-local"}), "groups": []} for n, c in named],
                "scopeMappings": [{"client": n, "roles": sorted(c.allowed)} for n, c in named] + self.scope_mappings}

    def __call__(self, method, path, body=None):
        if (method, path) == ("POST", "/partial-export?exportClients=true&exportGroupsAndRoles=true"):
            return self.export()  # it changes nothing, so it isn't one of the writes
        if path == "/users?max=100000":
            return [{"id": f"person-{i}", "username": name, **self.about.get(name, {})} for i, name in enumerate(self.people)]
        for i, (name, roles) in enumerate(self.people.items()):
            if path.startswith("/users/" + self.about.get(name, {}).get("id", f"person-{i}") + "/"):
                return [] if path.endswith("/groups") else {"realmMappings": [{"id": "r-" + r, "name": r} for r in sorted(roles)]}
        if method != "GET":
            self.writes.append((method, path, body))
            self.wrote_at = self.now()
        named = {c.body["id"]: c for c in self.clients.values()}
        parts = path.strip("/").split("/")
        out = lambda roles: [{"name": r} for r in sorted(roles)]
        usual = {"default-roles-squadops-local", "offline_access", "uma_authorization"}
        if path.startswith("/clients?clientId="):
            found = self.clients.get(path.split("=")[1])
            return [found.body] if found else []
        if (method, path) == ("POST", "/clients"):
            self.add(body["clientId"], body["attributes"]["jwt.credential.public.key"], ())
            return None
        if parts[0] == "roles":
            return {"name": parts[1]}
        client = named[parts[1].removeprefix("account-")]
        rest = "/".join(parts[2:])
        if (method, rest) == ("DELETE", ""):
            del self.clients[client.body["clientId"]]
            return None
        if rest == "service-account-user":
            return {"id": "account-" + client.body["id"]}
        if rest == "role-mappings/realm/composite":
            return out(self.expand(client.held) | usual)
        if rest == "evaluate-scopes/scope-mappings/squadops-local/granted":
            return out(self.expand(client.allowed))
        roles = {"role-mappings/realm": client.held, "scope-mappings/realm": client.allowed}[rest]
        if method == "GET":
            return out(roles)
        {"POST": roles.update, "DELETE": roles.difference_update}[method](r["name"] for r in body)
        return None


@pytest.fixture(scope="module")
def signing_key(tmp_path_factory):
    pem = tmp_path_factory.mktemp("key") / "key.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(pem)],
                   capture_output=True, check=True)
    public = subprocess.run(["openssl", "pkey", "-in", str(pem), "-pubout"], capture_output=True, text=True, check=True).stdout
    return pem, "".join(line for line in public.splitlines() if not line.startswith("---"))


NOW = 1_797_976_800  # 5 PM Eastern on 2026-12-22. Only the tests move their clock.


def held(minutes, by="operator", since="2026-12-22T21:55:42Z"):
    """SquadOps's answer on its box, held until `minutes` from NOW. It names the last holder even after that has run out."""
    until = datetime.datetime.fromtimestamp(NOW + round(minutes * 60), datetime.UTC)
    return {"holder": by, "held_by": "the-owner", "campaign_id": None, "acquired_at": since, "expires_at": until.isoformat().replace("+00:00", "Z")}


GIVEN_BACK = held(0, "squad", since="2026-12-22T22:01:07Z") | {"expires_at": None}
TAKEN_AGAIN = held(60, since="2026-12-22T22:01:07Z")

# All that the evidence of a removal may say, whatever Keycloak and SquadOps answer. It is written out again here, so that
# the script can't come to say more without a change here too.
CLIENT, AT = "campaign-(?:operations|review|evidence)", r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [A-Z]{3,4}"
NAME = "(?:campaign-supervisor|campaign-triage|operator|agents:read|campaigns:(?:control|manage|read|supervise)|cycles:(?:read|write)|" \
       "memory:(?:read|replay)|scenarios:(?:draft|read)|tasks:(?:read|write)|workers:read)"
NAMES = rf"(?:|{NAME}(?:, {NAME})*|(?:{NAME}(?:, {NAME})* and )?\d+ not named here)"
KIND = "(?:clients|client scopes|groups|people|roles|scope mappings|service accounts|other settings of the realm)"
MAY_SAY = re.compile("|".join([
    "", "Before:", "After:", CLIENT, rf"  (?:service account |scope mappings  |fresh token     |SquadOps permits) {NAMES}",
    rf"  token issued     {AT}, for \d+ min",
    rf"At {AT} no Campaign was running, and SquadOps's box was held, since {AT} and until {AT}\.",
    "Removed operator from its (?:service account|scope mappings)",
    r"campaign-review has no operator grant of its own left to remove\. An earlier run may have just removed it, so this waits too\.",
    r"The whole realm was compared, before and after: \d+ settings and grants\. What changed:", "  nothing",
    "  gone  /(?:users/campaign-review/realmRoles|scopeMappings/campaign-review/roles): operator",
    rf"(?:  |WRONG  )not part of the removal, in {KIND}: \d+ gone, \d+ new",
    rf"Waiting until {AT}, always 12 minutes\. By then SquadOps takes no token from before this, if it lasts 10 minutes or less\.",
    rf"SquadOps's box was held throughout, since {AT}\. This doesn't give it back: the hold ends by itself, at {AT}\.",
    "WRONG  SquadOps's box was not held throughout, so a Campaign may have begun while an older token still worked",
    rf"WRONG  {CLIENT}: (?:not in the realm|SquadOps permits it {NAMES}|(?:extra|missing) in its (?:service account|scope mappings|fresh token): {NAMES})",
    r"Every client has exactly the roles it should\.", r"Stopped before the end(?:\. A removal may be missing above|, with nothing changed)\."]))


@pytest.fixture
def spark(tmp_path, monkeypatch, signing_key, capsys):
    """The owner's staging folder, a realm whose five clients are right, and SquadOps with no Campaign."""
    pem, public = signing_key
    staging = tmp_path / "campaign-provision"
    staging.mkdir(mode=0o700)
    realm = Realm()
    for principal, name in PRINCIPALS.items():
        shutil.copy(pem, staging / (principal + ".pem"))
        realm.add(name, public, EXPECTED[name])
    s = SimpleNamespace(realm=realm, staging=staging, campaigns=[], scopes=dict(SCOPES), asked=[], answer="remove", tty=True, lease=held(60), slept=[],
                        clock=NOW, life=600, during=lambda path: None, evidence=[])

    class API:
        """Like the broker's own client, it keeps the first token it takes, with the roles of that moment."""
        def __init__(self, config):
            self.config, self.tokens, self.opener = config, {}, SimpleNamespace(open=self.userinfo)

        def token(self, principal):
            if principal not in self.tokens:
                claims = {"iat": s.clock, "exp": s.clock + s.life, "roles": sorted(realm.token_roles(PRINCIPALS[principal]))}
                self.tokens[principal] = "h." + base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode() + ".s"
            return self.tokens[principal]

        def userinfo(self, request, timeout):
            assert request.full_url.endswith("/auth/userinfo")
            claims = request.get_header("Authorization").split(".")[1]
            roles = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["roles"]
            body = json.dumps({"roles": roles, "scopes": sorted(set().union(*(s.scopes[r] for r in roles)))}).encode()
            return _Answer(body)

        def __call__(self, principal, method, path, body, query=None):
            assert method == "GET"
            s.during(path)
            if path == "/api/v1/deploys/current":
                assert self.config["clients"][principal]["api_url"] == "http://127.0.0.1:8010"
                return {}
            assert "api_url" not in self.config["clients"][principal]
            if path == "/api/v1/projects":
                return [{"project_id": "empty"}, {"project_id": "group_run"}]
            if (principal, path) == ("read", "/api/v1/box/lease"):
                return {"lease": s.lease, "log": []}
            assert (principal, path) == ("read", "/api/v1/campaigns")
            rows = s.campaigns if query["project_id"] == "group_run" else []
            return rows[int(query["offset"]):][:int(query["limit"])]

    def ask(prompt):
        s.asked.append(prompt)
        return s.answer() if callable(s.answer) else s.answer

    def sleep(seconds):
        s.slept.append((seconds, len(realm.writes)))
        s.clock += seconds
    realm.now = lambda: s.clock
    monkeypatch.setattr(provisioning, "API", API)
    monkeypatch.setattr(provisioning, "connect", lambda args: realm)
    monkeypatch.setattr(provisioning.time, "time", lambda: s.clock)
    monkeypatch.setattr(provisioning.time, "sleep", sleep)
    monkeypatch.setattr(provisioning.pwd, "getpwnam", lambda role: SimpleNamespace(pw_uid=9000 + len(role)))
    monkeypatch.setattr(provisioning.sys, "stdin", SimpleNamespace(isatty=lambda: s.tty))
    monkeypatch.setattr("builtins.input", ask)

    def run(*mode):
        monkeypatch.setattr(provisioning.sys, "argv", ["prepare-campaign-auth.py", "--staging", str(staging), *mode])
        began, printed = s.clock, capsys.readouterr()
        try:
            code = provisioning.main()
        finally:
            now = capsys.readouterr()
            sys.stdout.write(printed.out + now.out), sys.stderr.write(printed.err + now.err)  # for the test to read
        # As the owner's script takes it from what is printed: by how a line begins, after the last return in it.
        lines = [line.rsplit("\r", 1) for line in (now.out + now.err).split("\n")]
        s.evidence = [line[-1].removeprefix(provisioning.MARK) for line in lines if line[-1].startswith(provisioning.MARK)]
        assert not [line for line in lines if len(line) == 1 and line[0].startswith(provisioning.MARK)]  # a key pressed before it would hide it
        if mode == ("--remove-operator",):
            assert [line for line in s.evidence if not MAY_SAY.fullmatch(line)] == []
            assert code or s.clock - max(began, realm.wrote_at) >= 720  # no success without the whole wait
        else:
            assert s.evidence == []
        return code

    def box_taken_again():
        """What the owner's script does first, each time: it holds the box for another hour, and SquadOps keeps since when."""
        s.lease = held((s.clock - NOW) / 60 + 60)
    s.box_taken_again = box_taken_again
    s.run = run
    return s


class _Answer:
    def __init__(self, body):
        self.read = lambda: body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


PREPARE = ("--channels", "11111111-1111-1111-1111-111111111111")


def overprivileged(spark):
    """What provisioning gave campaign-review on 2026-10-24: `operator` too, in both places."""
    review = spark.realm.clients["campaign-review"]
    review.held.add("operator")
    review.allowed.add("operator")
    return review


def test_no_client_holds_more_than_its_one_role():
    # `operator` on the review client let it answer an escalated plan gate the campaign never delegated. And SquadOps keeps a
    # deployer and a verifier apart by the client, so one client with both roles could verify its own deploy.
    assert provisioning.CLIENTS == {"control": ("campaign-operations", ["campaign-supervisor"]),
                                    "review": ("campaign-review", ["campaign-supervisor"]),
                                    "read": ("campaign-evidence", ["campaign-triage"]),
                                    "deploy": ("crew-deploy-operations", ["deployer"]),
                                    "verify": ("crew-deploy-verification", ["deploy-verifier"])}


def test_operator_can_be_removed_before_the_deploy_clients_exist(spark, capsys):
    # Preparation refuses while the review client holds it, so the two can't be made first.
    overprivileged(spark)
    for principal in ("deploy", "verify"):
        del spark.realm.clients[PRINCIPALS[principal]]
        (spark.staging / (principal + ".pem")).unlink()
    assert spark.run(*PREPARE) == 1 and "crew-deploy-operations" not in spark.realm.clients
    assert spark.run("--remove-operator") == 0
    assert spark.run(*PREPARE) == 0 and set(spark.realm.clients) == set(EXPECTED)


@pytest.mark.parametrize("mode", [PREPARE, ("--check",)])
@pytest.mark.parametrize("where, said", [
    ("both", ["extra in its service account: operator", "extra in its scope mappings: operator"]),
    ("held", ["extra in its service account: operator"]),
    ("allowed", ["extra in its scope mappings: operator"]),
    ("composite", ["extra in its service account: bundle, operator"]),
])
def test_an_existing_client_that_holds_operator_is_refused_and_left_alone(spark, capsys, mode, where, said):
    # The script merged in #94 passed this client, and printed that it held campaign-supervisor alone.
    review = overprivileged(spark)
    if where == "held":
        review.allowed.discard("operator")
    if where == "allowed":
        review.held.discard("operator")
    if where == "composite":
        review.held.symmetric_difference_update({"operator", "bundle"})
        spark.realm.composites["bundle"] = {"operator"}
    assert spark.run(*mode) == 1
    captured = capsys.readouterr()
    for words in said:
        assert "campaign-review: " + words in captured.out + captured.err
    assert spark.realm.writes == [] and not (spark.staging / "config.json").exists()


def test_a_missing_role_is_refused_too_and_never_quietly_granted(spark, capsys):
    spark.realm.clients["campaign-evidence"].held.clear()
    assert spark.run(*PREPARE) == 1
    assert "campaign-evidence: missing in its service account: campaign-triage" in capsys.readouterr().err
    assert spark.realm.writes == []


def test_clients_that_are_right_pass_without_a_write(spark, capsys):
    assert spark.run("--check") == 0
    assert "Every client has exactly the roles it should." in capsys.readouterr().out
    assert not (spark.staging / "config.json").exists()
    assert spark.run(*PREPARE) == 0
    assert spark.realm.writes == []
    config = json.loads((spark.staging / "config.json").read_text())
    assert config["control_principal"] == "account-id-campaign-operations"
    assert {p: c["client_id"] for p, c in config["clients"].items()} == PRINCIPALS


def test_a_new_realm_gets_exactly_the_roles_listed(spark):
    spark.realm.clients.clear()
    assert spark.run(*PREPARE) == 0
    for name, roles in EXPECTED.items():
        assert (spark.realm.clients[name].held, spark.realm.clients[name].allowed) == (roles, roles)


def test_squadops_own_two_deploy_clients_stand_beside_the_crews_and_stay_as_they_are(spark):
    # 2027-01-02: the crew's two had SquadOps's names, so the owner's first preparation stopped at them.
    spark.realm.clients = {name: client for name, client in spark.realm.clients.items() if "deploy" not in name}
    for principal in ("deploy", "verify"):
        (spark.staging / (principal + ".pem")).unlink()
    own = {"deploy-operations": "deployer", "deploy-verification": "deploy-verifier"}
    for name, role in own.items():
        spark.realm.add(name, "theirs", {role})
        del spark.realm.clients[name].body["attributes"]  # it signs in with a secret, and this script didn't make it
    assert spark.run(*PREPARE) == 0 and set(spark.realm.clients) == {*EXPECTED, *own}
    assert all("id-deploy-" not in path for _, path, *_ in spark.realm.writes)


def test_an_existing_client_is_judged_before_any_other_is_made(spark, capsys):
    overprivileged(spark)
    del spark.realm.clients["campaign-operations"], spark.realm.clients["campaign-evidence"]
    assert spark.run(*PREPARE) == 1
    assert "no client was created" in capsys.readouterr().err
    assert spark.realm.writes == []


def test_a_late_refusal_removes_only_the_clients_just_made(spark, capsys):
    del spark.realm.clients["campaign-operations"]
    spark.scopes["campaign-supervisor"] = SCOPES["campaign-supervisor"] | {"cycles:write"}
    assert spark.run(*PREPARE) == 1
    assert ("DELETE", "/clients/id-campaign-operations", None) in spark.realm.writes
    assert "newly created clients removed" in capsys.readouterr().err
    assert set(spark.realm.clients) == set(EXPECTED) - {"campaign-operations"}


def test_ctrl_c_in_a_first_setup_leaves_no_client_without_its_role(spark, monkeypatch, capsys):
    # Preparation never grants an existing client anything, so a half-made one would be refused from then on.
    spark.realm.clients.clear()

    def interrupted(method, path, body=None):
        if method == "POST" and path.endswith("/scope-mappings/realm"):
            raise KeyboardInterrupt
        return spark.realm(method, path, body)
    monkeypatch.setattr(provisioning, "connect", lambda args: interrupted)
    try:
        assert spark.run(*PREPARE) == 1
    except KeyboardInterrupt:
        pytest.fail("Ctrl-C got past the clean-up")  # left alone, it would stop the whole test run
    assert spark.realm.clients == {}
    assert "newly created clients removed. KeyboardInterrupt" in capsys.readouterr().err


def test_a_new_client_is_checked_too(spark, monkeypatch, capsys):
    # A realm whose defaults hand every new account a role: the client is made, found wrong, and removed.
    del spark.realm.clients["campaign-review"]
    add = spark.realm.add
    monkeypatch.setattr(spark.realm, "add", lambda name, key, roles: add(name, key, {"operator"}))
    assert spark.run(*PREPARE) == 1
    assert "campaign-review: extra in its service account: operator" in capsys.readouterr().err
    assert "campaign-review" not in spark.realm.clients


@pytest.mark.parametrize("scope", ["cycles:write", "campaigns:control"])
@pytest.mark.parametrize("mode", [PREPARE, ("--check",)])
def test_right_roles_are_refused_if_squadops_reads_a_bypass_in_them(spark, capsys, mode, scope):
    # The realm can be right and the outcome wrong: SquadOps decides what a role permits.
    spark.scopes["campaign-supervisor"] = SCOPES["campaign-supervisor"] | {scope}
    assert spark.run(*mode) == 1
    captured = capsys.readouterr()
    assert "campaign-review: SquadOps permits it " + scope in captured.out + captured.err


def test_removal_takes_operator_off_both_places_and_nothing_else(spark, capsys):
    overprivileged(spark)
    assert spark.run("--remove-operator") == 0
    operator = [{"name": "operator"}]
    assert spark.realm.writes == [("DELETE", "/users/account-id-campaign-review/role-mappings/realm", operator),
                                  ("DELETE", "/clients/id-campaign-review/scope-mappings/realm", operator)]
    for name, roles in EXPECTED.items():
        assert (spark.realm.clients[name].held, spark.realm.clients[name].allowed) == (roles, roles)
    # The record: what SquadOps permitted before, and with a token taken after. A kept token would still say write.
    before, after = capsys.readouterr().out.split("Removed operator from its scope mappings")
    assert "cycles:write" in before and "cycles:write" not in after
    spark.box_taken_again()
    assert spark.run("--remove-operator") == 0 and len(spark.asked) == 1 and len(spark.realm.writes) == 2


@pytest.mark.parametrize("state", ["calibrating", "awaiting_ruling", "building", "paused", "escalated", "launch_blocked"])
def test_removal_waits_for_every_campaign(spark, capsys, state):
    overprivileged(spark)
    spark.campaigns = [{"campaign_id": f"cmp_{i}", "state": "completed"} for i in range(45)] + [{"campaign_id": "cmp_open", "state": state}]
    assert spark.run("--remove-operator") == 1
    assert f"a Campaign is running: cmp_open ({state})" in capsys.readouterr().err
    assert spark.realm.writes == [] and spark.asked == []


def test_a_campaign_that_starts_while_the_owner_decides_stops_the_removal(spark):
    overprivileged(spark)

    def answer():
        spark.campaigns.append({"campaign_id": "cmp_new", "state": "calibrating"})
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 1
    assert spark.realm.writes == []


@pytest.mark.parametrize("lease, said", [
    (None, "no operator does"),
    (GIVEN_BACK, "no operator does"),
    (held(55, "supervisor"), "no operator does"),
    (held(-1), "no operator does"),
    (held(49), "the-owner holds it only until"),  # it is held for 45 minutes at the change, and there are 5 to decide in
])
def test_removal_needs_the_box_held_for_far_longer_than_an_older_token_lasts(spark, capsys, lease, said):
    # A look at the Campaigns only says that none is running now. The held box is what keeps one from beginning.
    overprivileged(spark)
    spark.lease = lease
    assert spark.run("--remove-operator") == 1
    err = capsys.readouterr().err
    assert "an operator has to hold SquadOps's box for the next 50 minutes, and " + said in err and "Nothing was changed" in err
    assert spark.evidence[-1] == "Stopped before the end, with nothing changed."
    assert spark.realm.writes == [] and spark.asked == []


@pytest.mark.parametrize("life", [1, 60, 300, 600])
def test_it_always_waits_twelve_minutes_and_only_then_reads_the_clients_again(spark, life):
    # Measured: SquadOps takes a ten-minute token for one minute more. How long a new one lasts says nothing of an older one.
    overprivileged(spark)
    spark.life = life
    assert spark.run("--remove-operator") == 0
    assert spark.slept == [(12 * 60, 2)]  # both grants had gone by then
    said = "\n".join(spark.evidence)
    assert said.index("Removed operator from its scope mappings") < said.index("\nWaiting until ") < said.index(
        "SquadOps's box was held throughout, since " + provisioning.clock(NOW - 258)) < said.rindex("campaign-review\n")


def cut_off_during_the_wait(spark, monkeypatch):
    monkeypatch.setattr(provisioning.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))


def cut_off_after_one_place(spark, monkeypatch):
    def keycloak(*request):
        if request[0] == "DELETE" and spark.realm.writes:
            raise provisioning.Refused("Keycloak didn't answer")
        return spark.realm(*request)
    monkeypatch.setattr(provisioning, "connect", lambda args: keycloak)


@pytest.mark.parametrize("cut_off, gone", [(cut_off_during_the_wait, 2), (cut_off_after_one_place, 1)])
@pytest.mark.parametrize("life", [600, 60])
def test_a_run_after_one_that_was_cut_off_waits_in_full_however_long_tokens_last_by_then(spark, cut_off, gone, life):
    # The outside review's case: with tokens cut from ten minutes to one in between, the second run waited three minutes.
    # A token from before the first may still be taken for eleven.
    overprivileged(spark)
    with pytest.MonkeyPatch.context() as until_then:
        cut_off(spark, until_then)
        assert spark.run("--remove-operator") == 1 and len(spark.realm.writes) == gone
    said = "\n".join(spark.evidence)
    assert (f"At {provisioning.clock(NOW)} no Campaign was running, and SquadOps's box was held, since {provisioning.clock(NOW - 258)} "
            f"and until {provisioning.clock(NOW + 3600)}.\nRemoved operator from its service account\n") in said
    assert said.count("Removed operator") == gone and said.endswith("\nStopped before the end. A removal may be missing above.")
    spark.life = life
    spark.box_taken_again()
    if gone == 2:
        with pytest.MonkeyPatch.context() as until_then:
            cut_off(spark, until_then)
            assert spark.run("--remove-operator") == 1 and spark.evidence[-1] == "Stopped before the end, with nothing changed."
    assert spark.run("--remove-operator") == 0
    assert spark.slept == [(720, 2)] and len(spark.asked) == 3 - gone
    left = {2: ["campaign-review has no operator grant of its own left to remove. An earlier run may have just removed it, so this waits too."],
            1: ["Removed operator from its scope mappings"]}[gone]
    assert [line for line in spark.evidence if line.startswith(("Removed", "campaign-review has"))] == left


@pytest.mark.parametrize("life, wait", [(601, 12), (900, 17), (3600, 62)])
@pytest.mark.parametrize("when", ["before", "while the owner decides", "after a run that was cut off"])
def test_tokens_that_last_longer_than_the_wait_covers_stop_it(spark, capsys, life, wait, when):
    overprivileged(spark)
    if when == "after a run that was cut off":
        with pytest.MonkeyPatch.context() as until_then:
            cut_off_during_the_wait(spark, until_then)
            assert spark.run("--remove-operator") == 1

    def answer():
        spark.life = life
        return "remove"
    spark.answer, spark.life = answer, 600 if "decides" in when else life
    done = len(spark.realm.writes)
    assert spark.run("--remove-operator") == 1
    assert len(spark.realm.writes) == done and spark.slept == []
    # Once they are shortened, a run at once would wait too short a time for an older one, and couldn't know.
    assert (f"a token lasts {life / 60:g} minutes here, and this covers only ones of up to 10. If that is shortened, wait {wait} minutes after it before "
            "running this again: a token from before keeps its longer life. Nothing was changed") in capsys.readouterr().err


@pytest.mark.parametrize("deciding, code", [(300, 0), (301, 1)])
def test_there_are_five_minutes_to_decide_in(spark, deciding, code):
    overprivileged(spark)
    spark.lease = held(50)

    def answer():
        spark.clock += deciding
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == code and len(spark.realm.writes) == (0 if code else 2)
    assert f"Answer before {provisioning.clock(NOW + 300)}. Type remove: " in spark.asked[0]


@pytest.mark.parametrize("left, reading, removed", [(2700, 7, False), (2706, 7, False), (2707, 7, True), (3500, 801, False)])
def test_the_box_is_held_for_45_minutes_at_the_change_however_long_the_campaigns_take_to_read(spark, left, reading, removed):
    # As an outside review found it: enough was left at the last look, but the Campaigns were read after that.
    overprivileged(spark)

    def answer():
        spark.lease = held(left / 60)
        spark.during = lambda path: setattr(spark, "clock", spark.clock + reading * (path == "/api/v1/projects"))
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == (0 if removed else 1)
    assert len(spark.realm.writes) == (2 if removed else 0)


@pytest.mark.parametrize("pause", [80, 3000])
def test_a_paused_terminal_holds_up_neither_the_change_nor_the_wait(spark, monkeypatch, pause):
    # Measured: Ctrl-S stops the program at the next line it prints, until the owner goes on. The last look has to be recent at the change.
    overprivileged(spark)
    pauses, whole = [pause], provisioning.whole

    def paused(*line):
        spark.clock += pauses.pop() if spark.asked and pauses else 0
        return whole(*line)
    monkeypatch.setattr(provisioning, "whole", paused)
    assert spark.run("--remove-operator") == 0
    assert len(spark.realm.writes) == 2 and spark.realm.wrote_at == NOW and not pauses
    assert any(line.startswith(f"At {provisioning.clock(NOW)} no Campaign was running") for line in spark.evidence)
    assert sum(seconds for seconds, _ in spark.slept) == max(0, 720 - pause)


def test_a_removal_that_was_not_reported_is_not_ruled_out(spark, monkeypatch):
    # As when the owner takes a paused terminal for a stuck one and presses Ctrl-C.
    review, whole = overprivileged(spark), provisioning.whole

    def interrupted(*line):
        if len(spark.realm.writes) == 2 and not interrupts:
            interrupts.append(1)
            raise KeyboardInterrupt
        return whole(*line)
    interrupts = []
    monkeypatch.setattr(provisioning, "whole", interrupted)
    assert spark.run("--remove-operator") == 1 and "operator" not in review.held | review.allowed
    assert spark.evidence[-1] == "Stopped before the end. A removal may be missing above."


@pytest.mark.parametrize("each, in_time", [(990, True), (991, False)])
def test_a_change_that_outlasts_the_box_is_a_failure(spark, monkeypatch, each, in_time):
    # As when the program is stopped in the middle of it. The box is held for 45 minutes at the last look, and the wait takes 12.
    overprivileged(spark)

    def keycloak(*request):
        spark.clock += each * (request[0] == "DELETE")
        return spark.realm(*request)
    monkeypatch.setattr(provisioning, "connect", lambda args: keycloak)

    def answer():
        spark.lease = held(45)
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == (0 if in_time else 1) and len(spark.realm.writes) == 2
    assert any("not held throughout" in line for line in spark.evidence) != in_time


def test_a_clock_set_back_during_the_wait_makes_it_longer(spark, monkeypatch):
    # SquadOps judges a token by the same clock.
    overprivileged(spark)
    sleep = provisioning.time.sleep

    def set_back(seconds):
        sleep(seconds)
        spark.clock -= 300 * (len(spark.slept) == 1)
    monkeypatch.setattr(provisioning.time, "sleep", set_back)
    assert spark.run("--remove-operator") == 0
    assert [seconds for seconds, _ in spark.slept] == [720, 300]


@pytest.mark.parametrize("lease, kept", [
    (GIVEN_BACK, False),
    (TAKEN_AGAIN, False),
    (held(11), False),  # renewed for less than the wait, and run out
    (held(70), True),  # renewed: SquadOps then keeps the time it was first taken
    (held(12), True),  # run out just as the wait ends
])
def test_a_box_not_held_throughout_the_wait_is_a_failure(spark, monkeypatch, capsys, lease, kept):
    overprivileged(spark)
    sleep = provisioning.time.sleep

    def meanwhile(seconds):
        sleep(seconds)
        spark.lease = lease
    monkeypatch.setattr(provisioning.time, "sleep", meanwhile)
    assert spark.run("--remove-operator") == (0 if kept else 1)
    out = capsys.readouterr().out
    assert ("SquadOps's box was held throughout" in out) == kept and ("WRONG  SquadOps's box was not held throughout" in out) != kept


@pytest.mark.parametrize("meanwhile", ["decides", "reads"])
@pytest.mark.parametrize("lease, kept", [(TAKEN_AGAIN, False), (held(70), True)])
def test_nothing_is_changed_under_another_hold_than_the_first_look_saw(spark, capsys, meanwhile, lease, kept):
    # A Campaign may have begun in between, and one that is then paused or escalated doesn't keep the box from being taken.
    overprivileged(spark)

    def answer():
        if meanwhile == "decides":
            spark.lease = lease
        spark.during = lambda path: setattr(spark, "lease", lease) if path == "/api/v1/campaigns" else None
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == (0 if kept else 1)
    assert len(spark.realm.writes) == (2 if kept else 0)
    assert ("given back meanwhile, and taken again. Nothing was changed" in capsys.readouterr().err) != kept


def test_a_box_given_back_while_the_owner_decides_stops_the_removal(spark):
    overprivileged(spark)

    def answer():
        spark.lease = GIVEN_BACK
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 1
    assert spark.realm.writes == []


@pytest.mark.parametrize("slow", ["SquadOps, before the question", "the owner", "SquadOps, after the answer", "the change"])
def test_nothing_slow_outlasts_keycloaks_sign_in(spark, monkeypatch, slow):
    # Measured on Keycloak 24.0.5: the admin sign-in lasts 60 seconds, and a removal confirmed after 75 got HTTP 401.
    review = overprivileged(spark)
    signed_in = []

    def connect(args):
        signed_in.append(mine := object())

        def kc(*request):
            if mine not in signed_in:
                raise provisioning.Refused("Keycloak refused it (HTTP 401)")
            answered = spark.realm(*request)
            if slow == "the change" and request[0] == "DELETE" and len(spark.realm.writes) == 2:
                signed_in.clear()
            return answered
        return kc
    monkeypatch.setattr(provisioning, "connect", connect)
    spark.during = lambda path: signed_in.clear() if (path, bool(spark.asked)) == ("/api/v1/campaigns", "after" in slow) and "SquadOps" in slow else None

    def answer():
        if slow == "the owner":
            signed_in.clear()
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 0
    assert "operator" not in review.held | review.allowed


def test_what_was_wrong_is_said_even_if_the_last_look_at_the_clients_fails(spark, monkeypatch, capsys):
    overprivileged(spark)

    def meanwhile(seconds):
        spark.clock, spark.lease = spark.clock + seconds, TAKEN_AGAIN
        monkeypatch.setattr(provisioning, "connect", lambda args: (_ for _ in ()).throw(provisioning.Refused("Keycloak didn't answer")))
    monkeypatch.setattr(provisioning.time, "sleep", meanwhile)
    assert spark.run("--remove-operator") == 1
    assert spark.evidence[-2].startswith("WRONG  SquadOps's box was not held throughout")
    assert "Stopped: Keycloak didn't answer" in capsys.readouterr().err


def test_the_evidence_of_a_removal_in_full(spark):
    overprivileged(spark)
    assert spark.run("--remove-operator") == 0
    at, usual = lambda minutes: provisioning.clock(NOW + minutes * 60), "campaigns:supervise, cycles:read"

    def client(name, roles, permitted, minutes):
        return [name, "  service account  " + roles, "  scope mappings   " + roles, "  fresh token      " + roles,
                "  SquadOps permits " + permitted, f"  token issued     {at(minutes)}, for 10 min"]
    size = next(line for line in spark.evidence if line.startswith("The whole realm")).split()[8]
    assert int(size) > 50
    assert spark.evidence == [
        "Before:",
        *client("campaign-operations", "campaign-supervisor", usual, 0),
        *client("campaign-review", "campaign-supervisor, operator", usual + ", cycles:write", 0),
        *client("campaign-evidence", "campaign-triage", "campaigns:read", 0),
        "",
        f"At {at(0)} no Campaign was running, and SquadOps's box was held, since {provisioning.clock(NOW - 258)} and until {at(60)}.",
        "Removed operator from its service account",
        "Removed operator from its scope mappings",
        f"The whole realm was compared, before and after: {size} settings and grants. What changed:",
        "  gone  /scopeMappings/campaign-review/roles: operator",
        "  gone  /users/campaign-review/realmRoles: operator",
        f"Waiting until {at(12)}, always 12 minutes. By then SquadOps takes no token from before this, if it lasts 10 minutes or less.",
        f"SquadOps's box was held throughout, since {provisioning.clock(NOW - 258)}. This doesn't give it back: the hold ends by itself, at {at(60)}.",
        "",
        "After:",
        *client("campaign-operations", "campaign-supervisor", usual, 12),
        *client("campaign-review", "campaign-supervisor", usual, 12),
        *client("campaign-evidence", "campaign-triage", "campaigns:read", 12),
        "",
        "Every client has exactly the roles it should."]


@pytest.mark.parametrize("where, line", [("held", "  gone  /users/campaign-review/realmRoles: operator"),
                                         ("allowed", "  gone  /scopeMappings/campaign-review/roles: operator")])
def test_only_a_grant_that_was_there_is_said_to_have_gone(spark, where, line):
    getattr(overprivileged(spark), "allowed" if where == "held" else "held").discard("operator")
    assert spark.run("--remove-operator") == 0
    assert [said for said in spark.evidence if said.startswith("  gone")] == [line]


def changed_meanwhile(spark, capsys, change):
    """The removal, while somebody else changes something in the realm. Returns its exit code and what isn't published."""
    overprivileged(spark)

    def answer():
        change(spark.realm)
        return "remove"
    spark.answer = answer
    code = spark.run("--remove-operator")
    return code, [line for line in "".join(capsys.readouterr()).split("\n") if not line.startswith(provisioning.MARK)]


@pytest.mark.parametrize("change, kind, place", [
    (lambda r: r.clients["campaign-evidence"].held.add("operator"), "service accounts: 0 gone, 1 new", "/users/campaign-evidence/realmRoles"),
    (lambda r: r.clients["campaign-operations"].allowed.clear(), "scope mappings: 1 gone, 0 new", "/scopeMappings/campaign-operations/roles"),
    (lambda r: r.clients["campaign-review"].held.add("viewer"), "service accounts: 0 gone, 1 new", "/users/campaign-review/realmRoles"),
    (lambda r: r.clients["campaign-review"].body.update(enabled=False), "clients: 0 gone, 1 new", "/clients/campaign-review/enabled"),
    (lambda r: r.people["squadops-admin"].discard("admin"), "people: 2 gone, 0 new", "/people/person-0/grants"),
    (lambda r: r.composites.update(viewer={"operator"}), "roles: 0 gone, 3 new", "/roles/realm/r-viewer"),
    (lambda r: r.settings.update(accessTokenLifespan=60), "other settings of the realm: 1 gone, 1 new", "/accessTokenLifespan"),
])
def test_anything_else_that_changed_meanwhile_is_counted_and_is_a_failure(spark, capsys, change, kind, place):
    code, private = changed_meanwhile(spark, capsys, change)
    assert code == 1 and "WRONG  not part of the removal, in " + kind in spark.evidence
    assert f"    {place}: {kind.split(': ')[1]}" in private  # where it is, for the owner alone
    assert sum(line.startswith("  gone") for line in spark.evidence) == 2


PRIVATE = ["alice@private.example", "Jo Private", *("0777-private" + end + provisioning.MARK + "Jo Private" for end in "\n\r")]


def on_one_line(name):
    return name.replace("\n", " ").replace("\r", " ")


@pytest.mark.parametrize("name", PRIVATE)
@pytest.mark.parametrize("change, kind", [
    (lambda r, name: r.settings.update(attributes={name: "x"}), "other settings of the realm: 0 gone, 1 new"),  # the outside review's case
    (lambda r, name: r.settings.update({name: "x"}), "other settings of the realm: 0 gone, 1 new"),
    (lambda r, name: r.settings.update(smtpServer={"user": name, name: "x"}), "other settings of the realm: 0 gone, 2 new"),
    (lambda r, name: r.add(name, "key", {"operator"}), "clients: 0 gone, 5 new"),  # and with it a service account and a scope mapping
    (lambda r, name: r.clients["campaign-evidence"].body.update({name: "x"}), "clients: 0 gone, 1 new"),
    (lambda r, name: r.clients["campaign-evidence"].body.update(registeredNodes={name: 1}), "clients: 0 gone, 1 new"),
    (lambda r, name: r.settings.update(clientScopes=[{"id": name, "name": name}]), "client scopes: 0 gone, 2 new"),
    (lambda r, name: r.scope_mappings.append({"clientScope": name, "roles": [name]}), "scope mappings: 0 gone, 2 new"),
    (lambda r, name: r.settings.update(clientScopeMappings={name: [{"client": name, "roles": [name]}]}), "scope mappings: 0 gone, 2 new"),
    (lambda r, name: r.settings.update(groups=[{"id": name, "name": name, "attributes": {name: [name]}}]), "groups: 0 gone, 3 new"),
    (lambda r, name: r.composites.update({name: {"viewer"}}), "roles: 0 gone, 3 new"),
    (lambda r, name: r.about["squadops-admin"].update(email=name, attributes={name: [name]}), "people: 1 gone, 2 new"),
    (lambda r, name: r.about["squadops-admin"].update(id="f:0b1c:" + name), "people: 7 gone, 7 new"),  # somebody from another directory
])
def test_no_private_name_in_the_realm_gets_into_the_evidence(spark, capsys, name, change, kind):
    code, private = changed_meanwhile(spark, capsys, lambda realm: change(realm, name))
    assert code == 1 and any(line.startswith("WRONG  not part of the removal, in " + kind) for line in spark.evidence)
    assert "rivate" not in "\n".join(spark.evidence)


@pytest.mark.parametrize("name", PRIVATE)
def test_a_private_role_or_permission_is_counted_in_the_evidence_and_named_only_in_the_log(spark, capsys, name):
    review = overprivileged(spark)
    review.held.add(name), review.allowed.add(name)
    spark.scopes[name] = {name + " scope"}
    assert spark.run("--remove-operator") == 1
    log = "".join(capsys.readouterr())
    assert "  service account  campaign-supervisor, operator and 1 not named here" in spark.evidence  # before
    assert "  service account  campaign-supervisor and 1 not named here" in spark.evidence  # and after
    assert "  SquadOps permits campaigns:supervise, cycles:read and 1 not named here" in spark.evidence
    assert "WRONG  campaign-review: extra in its fresh token: 1 not named here" in spark.evidence
    assert "rivate" not in "\n".join(spark.evidence)
    assert "WRONG  campaign-review: extra in its fresh token: " + on_one_line(name) in log


@pytest.mark.parametrize("name", PRIVATE)
@pytest.mark.parametrize("private", [
    lambda s, name: s.campaigns.append({"campaign_id": name, "state": name}),
    lambda s, name: setattr(s, "lease", held(5) | {"held_by": name}),
    lambda s, name: setattr(s, "during", lambda path: (_ for _ in ()).throw(provisioning.Refused("SquadOps refused GET /" + name))),
])
def test_why_it_stopped_is_only_in_the_log(spark, capsys, name, private):
    overprivileged(spark)
    private(spark, name)
    assert spark.run("--remove-operator") == 1
    assert on_one_line(name) in capsys.readouterr().err
    assert spark.evidence[-1].startswith("Stopped before the end") and "rivate" not in "\n".join(spark.evidence)


def test_finished_and_unstarted_campaigns_do_not_hold_it_up(spark):
    overprivileged(spark)
    spark.campaigns = [{"campaign_id": "a", "state": "completed"}, {"campaign_id": "b", "state": "draft"}]
    assert spark.run("--remove-operator") == 0


@pytest.mark.parametrize("answer, tty", [("", True), ("y", True), ("no", True), ("remove", False)])
def test_only_the_owner_at_a_terminal_can_confirm(spark, answer, tty):
    overprivileged(spark)
    spark.answer, spark.tty = answer, tty
    assert spark.run("--remove-operator") == 1
    assert spark.realm.writes == []


def test_an_operator_that_comes_through_a_composite_is_still_reported_after_a_removal(spark, capsys):
    overprivileged(spark).held.add("bundle")
    spark.realm.composites["bundle"] = {"operator"}
    assert spark.run("--remove-operator") == 1
    assert "WRONG  campaign-review: extra in its service account: bundle, operator" in capsys.readouterr().out
    assert "WRONG  campaign-review: extra in its service account: operator and 1 not named here" in spark.evidence


def test_a_failure_says_which_server_and_never_the_credential(spark, monkeypatch, capsys):
    def refuse(request, timeout):
        raise provisioning.urllib.error.HTTPError(request.full_url, 401, "secret-in-a-message", {}, None)
    request = provisioning.urllib.request.Request("http://kc/realms/master/token", data=b"password=hunter2")
    with pytest.raises(provisioning.Refused) as refused:
        provisioning.fetch(refuse, request, "Keycloak")
    assert str(refused.value) == "Keycloak refused POST /realms/master/token (HTTP 401)"
    monkeypatch.setattr(provisioning, "connect", lambda args: (_ for _ in ()).throw(ValueError("hunter2")))
    for mode, said in ((("--check",), "Stopped: ValueError"), (PREPARE, "no client was created. ValueError")):
        assert spark.run(*mode) == 1
        assert said in (err := capsys.readouterr().err) and "hunter2" not in err


@pytest.mark.parametrize("mode", [PREPARE, ("--check",), ("--remove-operator",)])
def test_a_client_this_script_did_not_make_is_never_touched(spark, capsys, mode):
    overprivileged(spark).body["attributes"].pop("nostromo.managed_by")
    assert spark.run(*mode) == 1
    assert "existing client is not owned by this installer: campaign-review" in capsys.readouterr().err
    assert spark.realm.writes == []


def test_a_registered_key_is_never_replaced(spark, capsys):
    spark.realm.clients["campaign-review"].body["attributes"]["jwt.credential.public.key"] = "another"
    assert spark.run(*PREPARE) == 1
    assert "registered client key differs from staging: campaign-review" in capsys.readouterr().err
    assert spark.realm.writes == []


def test_check_needs_the_staged_keys_and_makes_none(spark):
    (spark.staging / "review.pem").unlink()
    with pytest.raises(SystemExit, match="no staged signing key: .*review.pem"):
        spark.run("--check")
    assert not (spark.staging / "review.pem").exists()


# Which keys a preparation leaves for the installer, and which the installer takes (#96).

def staged(spark):
    return {path.name: path.read_bytes() for path in spark.staging.iterdir()}


def public_half(pem):
    out = subprocess.run(["openssl", "pkey", "-in", str(pem), "-pubout"], capture_output=True, text=True, check=True).stdout
    return "".join(line for line in out.splitlines() if not line.startswith("---"))


def another_key(path):
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(path)],
                   capture_output=True, check=True)
    path.chmod(0o600)


def test_an_existing_client_without_its_staged_key_is_refused_before_any_key_is_made(spark, monkeypatch, capsys):
    (spark.staging / "review.pem").unlink()
    overprivileged(spark)
    before, run = staged(spark), subprocess.run
    monkeypatch.setattr(provisioning.subprocess, "run", lambda cmd, **kw: pytest.fail("made a key") if "genpkey" in cmd else run(cmd, **kw))
    assert spark.run(*PREPARE) == 1
    err = capsys.readouterr().err
    assert "campaign-review: its signing key is not in " + str(spark.staging) in err and "Copy the broker's back" in err
    assert "campaign-review: extra in its service account: operator" in err  # everything that is wrong, at once
    assert staged(spark) == before and spark.realm.writes == []


def lost_key(spark, _):
    (spark.staging / "review.pem").unlink()


def replaced_key(spark, _):
    another_key(spark.staging / "review.pem")


def unreadable_key(spark, _):
    (spark.staging / "review.pem").write_text("not a key")


def keycloak_down(spark, monkeypatch):
    monkeypatch.setattr(provisioning, "connect", lambda args: (_ for _ in ()).throw(provisioning.Refused("Keycloak didn't answer")))


def bypass(spark, _):
    spark.scopes["campaign-supervisor"] = SCOPES["campaign-supervisor"] | {"cycles:write"}


def ctrl_c(spark, monkeypatch):
    monkeypatch.setattr(provisioning, "report", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))


FAILURES = [lost_key, replaced_key, unreadable_key, lambda spark, _: overprivileged(spark), keycloak_down, bypass, ctrl_c]


@pytest.mark.parametrize("fail", FAILURES, ids=lambda f: f.__name__.replace("<lambda>", "extra_role"))
def test_after_a_failed_preparation_nothing_can_be_installed_not_even_the_one_before(spark, install, monkeypatch, capsys, fail):
    # As found: the lost key's new one stayed beside the last good config.json, and the installer would have used it.
    assert spark.run(*PREPARE) == 0 and install().went_ahead
    fail(spark, monkeypatch)
    keys = {name: key for name, key in staged(spark).items() if name.endswith(".pem")}
    assert spark.run(*PREPARE) == 1
    assert "Nothing can be installed until a preparation succeeds." in capsys.readouterr().err
    assert staged(spark) == keys  # no config.json, no new key, nothing half-made; and no key taken away
    refused = install()
    assert refused.said == "prepare-campaign-auth.py must succeed first" and not refused.went_ahead


def test_a_preparation_cut_off_without_its_clean_up_leaves_nothing_to_install(spark, monkeypatch):
    # A dropped connection kills it. A client may be registered with a new key by then, and the old configuration
    # still agrees with the old keys. So that has to be gone from the start.
    assert spark.run(*PREPARE) == 0
    monkeypatch.setattr(provisioning, "connect", lambda args: (_ for _ in ()).throw(SystemExit("killed")))
    with pytest.raises(SystemExit, match="killed"):
        spark.run(*PREPARE)
    assert "config.json" not in staged(spark)


def test_a_first_setup_leaves_its_keys_and_configuration_only_once_everything_has_passed(spark, monkeypatch):
    spark.realm.clients.clear()
    for path in spark.staging.iterdir():
        path.unlink()
    good = spark.scopes["campaign-triage"]
    spark.scopes["campaign-triage"] = {"campaigns:control"}  # found at the end, when every client and key is made
    assert spark.run(*PREPARE) == 1
    assert staged(spark) == {} and spark.realm.clients == {}
    spark.scopes["campaign-triage"] = good
    assert spark.run(*PREPARE) == 0
    assert set(staged(spark)) == {"config.json", *(p + ".pem" for p in PRINCIPALS)}
    clients = json.loads((spark.staging / "config.json").read_text())["clients"]
    for principal, name in PRINCIPALS.items():
        pem = spark.staging / (principal + ".pem")
        assert clients[principal]["key_file"] == str(pem) and pem.stat().st_mode & 0o777 == 0o600
        assert clients[principal]["public_key"] == public_half(pem) == spark.realm.clients[name].body["attributes"]["jwt.credential.public.key"]
    assert len({c["public_key"] for c in clients.values()}) == 5


def test_a_staged_key_is_registered_with_a_new_client_and_kept(spark):
    # A realm made again: the broker's keys still work, without a new installation.
    spark.realm.clients.clear()
    before = staged(spark)
    assert spark.run(*PREPARE) == 0
    assert {name: key for name, key in staged(spark).items() if name != "config.json"} == before
    assert spark.realm.clients["campaign-review"].body["attributes"]["jwt.credential.public.key"] == public_half(spark.staging / "review.pem")


def test_an_interruption_at_the_very_last_step_leaves_nothing_to_install(spark, monkeypatch):
    # The clients are removed again, so a config.json already in place would name clients that aren't there.
    spark.realm.clients.clear()
    replace = Path.replace

    def interrupted(self, target):
        replace(self, target)
        if Path(target).name == "config.json":
            raise KeyboardInterrupt
    monkeypatch.setattr(provisioning.Path, "replace", interrupted)
    assert spark.run(*PREPARE) == 1
    assert spark.realm.clients == {} and "config.json" not in staged(spark)


def test_a_client_that_could_not_be_removed_is_named_not_reported_as_gone(spark, monkeypatch, capsys):
    del spark.realm.clients["campaign-review"]
    (spark.staging / "review.pem").unlink()
    bypass(spark, None)

    def stuck(method, path, body=None):
        if method == "DELETE":
            raise provisioning.Refused("Keycloak refused")
        return spark.realm(method, path, body)
    monkeypatch.setattr(provisioning, "connect", lambda args: stuck)
    assert spark.run(*PREPARE) == 1
    err = capsys.readouterr().err
    assert "Couldn't confirm that campaign-review was removed again: if it is in Keycloak, delete it there first" in err
    assert "newly created clients removed" not in err and "no client was created" not in err


@pytest.mark.parametrize("answers", [True, False])
def test_a_slow_squadops_does_not_outlast_keycloaks_sign_in(spark, monkeypatch, answers):
    # Measured on Keycloak 24.0.5: the admin sign-in lasts 60 seconds. SquadOps gets 30 for each of its three answers.
    spark.realm.clients.clear()
    signed_in, read = [], provisioning.API.__call__

    def connect(args):
        signed_in.append(mine := object())

        def kc(*request):
            if mine not in signed_in:
                raise provisioning.Refused("Keycloak refused it (HTTP 401)")
            return spark.realm(*request)
        return kc

    def slow(self, *request, **query):
        signed_in.clear()
        if not answers:
            raise provisioning.Refused("SquadOps didn't answer")
        return read(self, *request, **query)
    monkeypatch.setattr(provisioning, "connect", connect)
    monkeypatch.setattr(provisioning.API, "__call__", slow)
    assert spark.run(*PREPARE) == (0 if answers else 1)
    assert set(spark.realm.clients) == (set(EXPECTED) if answers else set())


def test_a_client_somebody_else_registered_meanwhile_is_not_removed(spark, monkeypatch):
    made = spark.realm.clients.pop("campaign-review")

    def taken(method, path, body=None):
        if (method, path) == ("POST", "/clients"):
            made.body["attributes"]["jwt.credential.public.key"] = "theirs"
            spark.realm.clients["campaign-review"] = made
            raise provisioning.Refused("Keycloak refused POST (HTTP 409)")
        return spark.realm(method, path, body)
    monkeypatch.setattr(provisioning, "connect", lambda args: taken)
    assert spark.run(*PREPARE) == 1
    assert "campaign-review" in spark.realm.clients


@pytest.fixture
def install(spark, tmp_path):
    """The installer up to its first change, `usermod`, which only writes down that it was reached."""
    bin, installed = tmp_path / "bin", tmp_path / "secrets"
    bin.mkdir(), installed.mkdir()
    for name, does in {"id": "echo 0", "getent": "exit 0", "usermod": f"echo reached >> {tmp_path}/reached; exit 9"}.items():
        (bin / name).write_text("#!/bin/sh\n" + does + "\n")
        (bin / name).chmod(0o755)
    script = tmp_path / "install.sh"
    script.write_text(INSTALLER.read_text().replace("/etc/nostromo/secrets/", str(installed) + "/"))

    def run():
        config = spark.staging / "config.json"
        if config.exists():
            config.write_text(json.dumps({**json.loads(config.read_text()), "callers": {str(SOMEBODY): "owner"}}))
        (tmp_path / "reached").unlink(missing_ok=True)
        done = subprocess.run(["bash", str(script), "a-clone", str(spark.staging)], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{bin}:{os.environ['PATH']}"})
        return SimpleNamespace(went_ahead=(tmp_path / "reached").exists(), said=done.stderr.strip(), code=done.returncode)
    run.installed = installed
    return run


def _config(spark, change):
    config = json.loads((spark.staging / "config.json").read_text())
    change(config["clients"])
    (spark.staging / "config.json").write_text(json.dumps(config))


@pytest.mark.parametrize("spoil", [
    lambda s, _: _config(s, lambda clients: [c.pop("public_key") for c in clients.values()]),  # prepared before keys were recorded
    lambda s, _: _config(s, lambda clients: clients.pop("review")),
    replaced_key, unreadable_key,
    lost_key,  # and none is installed
    lambda s, installed: (lost_key(s, None), another_key(installed / "campaign-review.pem")),
    lambda s, installed: (replaced_key(s, None), shutil.copy(s.staging / "read.pem", installed / "campaign-review.pem")),
], ids=["no_keys_recorded", "a_client_missing", "replaced", "unreadable", "lost", "lost_and_another_installed", "replaced_and_the_right_one_installed"])
def test_the_installer_changes_nothing_unless_the_keys_are_the_ones_prepared(spark, install, spoil):
    assert spark.run(*PREPARE) == 0
    spoil(spark, install.installed)
    refused = install()
    assert refused.code != 0 and not refused.went_ahead
    assert "wasn't prepared with the key at" in refused.said and "Run prepare-campaign-auth.py again; no changes made" in refused.said


def test_an_upgrade_can_go_by_the_installed_keys(spark, install):
    assert spark.run(*PREPARE) == 0
    for principal in PRINCIPALS:
        (spark.staging / (principal + ".pem")).rename(install.installed / f"campaign-{principal}.pem")
    assert install().went_ahead


def test_the_installer_compares_and_installs_every_key_that_preparation_makes():
    text = INSTALLER.read_text()
    [compared] = re.findall(r"^for role in \(([^)]*)\):$", text, re.M)
    [installed] = [loop for loop, body in re.findall(r"^for role in ([a-z ]+); do\n(.*?)^done$", text, re.M | re.S) if "$role.pem" in body]
    assert [name.strip("'") for name in compared.split(",")] == installed.split() == list(provisioning.CLIENTS)


def test_a_check_before_the_two_deployment_logins_exist_says_how_they_are_made(spark):
    for principal in ("deploy", "verify"):
        (spark.staging / (principal + ".pem")).unlink()
    with pytest.raises(SystemExit, match="The two for deployments are made by the first preparation with --channels"):
        spark.run("--check")
    (spark.staging / "review.pem").unlink()
    with pytest.raises(SystemExit, match="review.pem.*copy the broker's back"):
        spark.run("--check")
