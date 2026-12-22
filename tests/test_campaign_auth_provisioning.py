"""The broker's three SquadOps clients: what they may hold, and what is done about one that holds more
(prepare-campaign-auth.py).

`Realm` answers the few Keycloak admin routes the script uses. How it treats composites, scope mappings
and repeated grants was read from Keycloak 24.0.5, the version SquadOps runs.
"""
import base64
import datetime
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure" / "spark" / "bin" / "prepare-campaign-auth.py"
spec = importlib.util.spec_from_file_location("prepare_campaign_auth", SCRIPT)
provisioning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provisioning)

EXPECTED = {"campaign-operations": {"campaign-supervisor"}, "campaign-review": {"campaign-supervisor"},
            "campaign-evidence": {"campaign-triage"}}
PRINCIPALS = {"control": "campaign-operations", "review": "campaign-review", "read": "campaign-evidence"}
SCOPES = {"campaign-supervisor": {"campaigns:supervise", "cycles:read"}, "campaign-triage": {"campaigns:read"},
          "operator": {"cycles:write"}}  # enough of SquadOps's role table for what is tested here


class Realm:
    """Clients by name, each with the roles its service account holds and its scope mappings allow."""

    def __init__(self):
        self.clients, self.writes, self.composites = {}, [], {}
        self.people = {"squadops-admin": {"admin", "viewer"}, "squadops-supervisor": {"campaign-supervisor"}}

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
        return {"realm": "squadops-local", "accessTokenLifespan": 600, "clients": [{**c.body, "secret": "**********"} for _, c in named],
                "roles": {"realm": [{"id": "r-" + r, "name": r, "composite": r in self.composites} for r in [*SCOPES, *self.composites]]},
                "users": [{"id": "account-" + c.body["id"], "username": "service-account-" + n, "serviceAccountClientId": n,
                           "realmRoles": sorted(c.held | {"default-roles-squadops-local"}), "groups": []} for n, c in named],
                "scopeMappings": [{"client": n, "roles": sorted(c.allowed)} for n, c in named] + [{"clientScope": "offline_access", "roles": ["offline_access"]}]}

    def __call__(self, method, path, body=None):
        if (method, path) == ("POST", "/partial-export?exportClients=true&exportGroupsAndRoles=true"):
            return self.export()  # it changes nothing, so it isn't one of the writes
        if path == "/users?max=100000":
            return [{"id": "person-" + name, "username": name} for name in self.people]
        if path.startswith("/users/person-"):
            name, what = path.removeprefix("/users/person-").split("/")
            return [] if what == "groups" else {"realmMappings": [{"id": "r-" + r, "name": r} for r in sorted(self.people[name])]}
        if method != "GET":
            self.writes.append((method, path, body))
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


def held(minutes, by="operator"):
    """SquadOps's answer on its box, held for that long. It says who holds it now, and past the expiry nobody does."""
    until = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=minutes)
    return {"holder": by, "held_by": "the-owner", "campaign_id": None, "expires_at": until.isoformat().replace("+00:00", "Z"),
            "operator_holds": by == "operator" and minutes > 0, "supervisor_holds": by == "supervisor" and minutes > 0}


@pytest.fixture
def spark(tmp_path, monkeypatch, signing_key):
    """The owner's staging folder, a realm whose three clients are right, and SquadOps with no Campaign."""
    pem, public = signing_key
    staging = tmp_path / "campaign-provision"
    staging.mkdir(mode=0o700)
    realm = Realm()
    for principal, name in PRINCIPALS.items():
        shutil.copy(pem, staging / (principal + ".pem"))
        realm.add(name, public, EXPECTED[name])
    s = SimpleNamespace(realm=realm, staging=staging, campaigns=[], scopes=dict(SCOPES), asked=[], answer="remove", tty=True, lease=held(30), slept=[])

    class API:
        """Like the broker's own client, it keeps the first token it takes, with the roles of that moment."""
        def __init__(self, config):
            self.config, self.tokens, self.opener = config, {}, SimpleNamespace(open=self.userinfo)

        def token(self, principal):
            if principal not in self.tokens:
                claims = {"iat": 1_766_430_000, "exp": 1_766_430_600, "roles": sorted(realm.token_roles(PRINCIPALS[principal]))}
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
    monkeypatch.setattr(provisioning, "API", API)
    monkeypatch.setattr(provisioning, "connect", lambda args: realm)
    monkeypatch.setattr(provisioning.time, "sleep", lambda seconds: s.slept.append((seconds, len(realm.writes))))
    monkeypatch.setattr(provisioning.pwd, "getpwnam", lambda role: SimpleNamespace(pw_uid=9000 + len(role)))
    monkeypatch.setattr(provisioning.sys, "stdin", SimpleNamespace(isatty=lambda: s.tty))
    monkeypatch.setattr("builtins.input", ask)

    def run(*mode):
        monkeypatch.setattr(provisioning.sys, "argv", ["prepare-campaign-auth.py", "--staging", str(staging), *mode])
        return provisioning.main()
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


def test_no_client_holds_more_than_its_one_campaign_role():
    # `operator` on the review client let it answer an escalated plan gate the campaign never delegated.
    assert provisioning.CLIENTS == {"control": ("campaign-operations", ["campaign-supervisor"]),
                                    "review": ("campaign-review", ["campaign-supervisor"]),
                                    "read": ("campaign-evidence", ["campaign-triage"])}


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
    assert set(spark.realm.clients) == {"campaign-review", "campaign-evidence"}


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
    (held(30, "squad") | {"expires_at": None}, "no operator does"),
    (held(30, "supervisor"), "no operator does"),
    (held(-1), "no operator does"),
    (held(16), "the-owner holds it only until"),  # a token matters for twelve minutes, and there are five to decide in
])
def test_removal_needs_the_box_held_until_older_tokens_have_expired(spark, capsys, lease, said):
    # A look at the Campaigns only says that none is running now. The held box is what keeps one from beginning.
    overprivileged(spark)
    spark.lease = lease
    assert spark.run("--remove-operator") == 1
    out, err = capsys.readouterr()
    assert provisioning.BOX_IS_FREE in out  # nothing was changed, so nothing has to run out
    assert "an operator has to hold SquadOps's box for the next 17 minutes, and " + said in err and "Nothing was changed" in err
    assert "safe to run this again" not in err  # said only when something may have been
    assert spark.realm.writes == [] and spark.asked == []


def test_it_waits_until_no_older_token_is_taken_and_only_then_reads_the_clients_again(spark, capsys):
    # Measured: SquadOps takes a ten-minute token for one minute more. Then it is the box that may be given back.
    overprivileged(spark)
    assert spark.run("--remove-operator") == 0
    [(seconds, writes)] = spark.slept
    assert 11 * 60 < seconds <= 12 * 60 and writes == 2  # both grants had gone by then
    said = capsys.readouterr().out
    assert said.index("Removed operator from its scope mappings") < said.index("\nWaiting until ") < said.index(
        provisioning.BOX_IS_FREE) < said.rindex("campaign-review\n")


def test_a_removal_cut_off_in_its_wait_never_frees_the_box_and_nor_does_the_run_after_it(spark, monkeypatch, capsys):
    overprivileged(spark)

    def cut_off(seconds):
        raise KeyboardInterrupt
    monkeypatch.setattr(provisioning.time, "sleep", cut_off)
    assert spark.run("--remove-operator") == 1
    assert spark.run("--remove-operator") == 0  # nothing is left to remove, but an older token may still carry the role
    out = capsys.readouterr().out
    assert "has no operator grant of its own to remove" in out and provisioning.BOX_IS_FREE not in out


def test_five_minutes_spent_deciding_do_not_make_the_window_too_short(spark):
    overprivileged(spark)

    def answer():
        spark.lease = held(13)
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 0


def test_a_box_given_back_while_the_owner_decides_stops_the_removal(spark):
    overprivileged(spark)

    def answer():
        spark.lease = held(30, "squad")
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 1
    assert spark.realm.writes == []


def test_an_owner_who_reads_for_longer_than_keycloaks_sign_in_lasts_is_not_turned_away(spark, monkeypatch):
    # Measured on Keycloak 24.0.5: the admin sign-in lasts 60 seconds, and a removal confirmed after 75 got HTTP 401.
    review = overprivileged(spark)
    signed_in = []

    def connect(args):
        signed_in.append(mine := object())

        def kc(*request):
            if mine not in signed_in:
                raise provisioning.Refused("Keycloak refused it (HTTP 401)")
            return spark.realm(*request)
        return kc
    monkeypatch.setattr(provisioning, "connect", connect)

    def answer():
        signed_in.clear()
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 0
    assert "operator" not in review.held | review.allowed


@pytest.mark.parametrize("where", ["both", "held", "allowed"])
def test_the_whole_realm_is_compared_and_only_the_two_grants_have_gone(spark, capsys, where):
    review = overprivileged(spark)
    lines = {"held": "  gone  /users/service-account-campaign-review/realmRoles: operator",
             "allowed": "  gone  /scopeMappings/campaign-review/roles: operator"}
    if where != "both":
        getattr(review, "allowed" if where == "held" else "held").discard("operator")
    assert spark.run("--remove-operator") == 0
    out = capsys.readouterr().out
    assert sorted(line for line in out.splitlines() if line.startswith(("  gone", "  new"))) == sorted(
        lines.values() if where == "both" else [lines[where]])


@pytest.mark.parametrize("change, said", [
    (lambda r: r.clients["campaign-evidence"].held.add("operator"), "new   /users/service-account-campaign-evidence/realmRoles: operator"),
    (lambda r: r.clients["campaign-operations"].allowed.clear(), "gone  /scopeMappings/campaign-operations/roles: campaign-supervisor"),
    (lambda r: r.clients["campaign-review"].body.update(enabled=False), "new   /clients/campaign-review/enabled: False"),
    (lambda r: r.people["squadops-admin"].discard("admin"), "gone  /people/squadops-admin/grants/realmMappings/r-admin/name: admin"),
    (lambda r: r.add("somebody-elses", "key", {"operator"}), "new   /users/service-account-somebody-elses/realmRoles: operator"),
    (lambda r: r.composites.update(viewer={"operator"}), "new   /roles/realm/r-viewer/name: viewer"),
])
def test_anything_else_that_changed_meanwhile_is_named_and_is_a_failure(spark, capsys, change, said):
    overprivileged(spark)

    def answer():
        change(spark.realm)
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 1
    out = capsys.readouterr().out
    assert "WRONG  also changed in the realm: " + said in out
    assert "also changed in the realm: gone  /scopeMappings/campaign-review/roles: operator" not in out
    assert provisioning.BOX_IS_FREE in out  # a surprise, but the wait has run its course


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
