"""The broker's three SquadOps clients: what they may hold, what is done about one that holds more, and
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
import shutil
import subprocess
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
            "campaign-evidence": {"campaign-triage"}}
PRINCIPALS = {"control": "campaign-operations", "review": "campaign-review", "read": "campaign-evidence"}
SCOPES = {"campaign-supervisor": {"campaigns:supervise", "cycles:read"}, "campaign-triage": {"campaigns:read"},
          "operator": {"cycles:write"}}  # enough of SquadOps's role table for what is tested here


class Realm:
    """Clients by name, each with the roles its service account holds and its scope mappings allow."""

    def __init__(self):
        self.clients, self.writes, self.composites = {}, [], {}
        self.people = {"squadops-admin": {"admin", "viewer"}, "squadops-supervisor": {"campaign-supervisor"}}
        self.about, self.settings = {"squadops-admin": {"email": "before@private.example"}}, {}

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
                "scopeMappings": [{"client": n, "roles": sorted(c.allowed)} for n, c in named] + [{"clientScope": "offline_access", "roles": ["offline_access"]}]}

    def __call__(self, method, path, body=None):
        if (method, path) == ("POST", "/partial-export?exportClients=true&exportGroupsAndRoles=true"):
            return self.export()  # it changes nothing, so it isn't one of the writes
        if path == "/users?max=100000":
            return [{"id": f"person-{i}", "username": name, **self.about.get(name, {})} for i, name in enumerate(self.people)]
        if path.startswith("/users/person-"):
            i, what = path.removeprefix("/users/person-").split("/")
            return [] if what == "groups" else {"realmMappings": [{"id": "r-" + r, "name": r} for r in sorted([*self.people.values()][int(i)])]}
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


def held(minutes, by="operator", since="2026-12-22T21:55:42Z"):
    """SquadOps's answer on its box, held for that long. It says who holds it now, and past the expiry nobody does."""
    until = datetime.datetime.fromtimestamp(provisioning.time.time() + round(minutes * 60), datetime.UTC)
    return {"holder": by, "held_by": "the-owner", "campaign_id": None, "acquired_at": since, "expires_at": until.isoformat().replace("+00:00", "Z"),
            "operator_holds": by == "operator" and minutes > 0, "supervisor_holds": by == "supervisor" and minutes > 0}


@pytest.fixture
def clock(monkeypatch):
    """The time, which then only the test moves."""
    now = SimpleNamespace(at=1_766_440_000.0)
    monkeypatch.setattr(provisioning.time, "time", lambda: now.at)
    return now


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
    s = SimpleNamespace(realm=realm, staging=staging, campaigns=[], scopes=dict(SCOPES), asked=[], answer="remove", tty=True, lease=held(30), slept=[],
                        during=lambda path: None)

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
            s.during(path)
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
    (held(17), "the-owner holds it only until"),  # an older token matters for 12 minutes, the change may take 1, and there are 5 to decide in
])
def test_removal_needs_the_box_held_until_older_tokens_have_expired(spark, capsys, lease, said):
    # A look at the Campaigns only says that none is running now. The held box is what keeps one from beginning.
    overprivileged(spark)
    spark.lease = lease
    assert spark.run("--remove-operator") == 1
    out, err = capsys.readouterr()
    assert provisioning.BOX_IS_FREE in out  # nothing was changed, so nothing has to run out
    assert "an operator has to hold SquadOps's box for the next 18 minutes, and " + said in err and "Nothing was changed" in err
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


def test_five_minutes_spent_deciding_do_not_make_the_window_too_short(clock, spark):
    overprivileged(spark)
    spark.lease = held(18)

    def answer():
        clock.at += 300
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 0


@pytest.mark.parametrize("left, reading, removed", [(721, 7, False), (786, 7, False), (787, 7, True), (3000, 2300, False)])
def test_the_box_is_held_to_the_end_of_the_wait_however_long_the_campaigns_take_to_read(clock, spark, left, reading, removed):
    # The outside review's case: at the last look 721 seconds were left, reading the Campaigns took 7 of them, and the wait is 720.
    overprivileged(spark)
    runs_out = clock.at + left

    def answer():
        spark.lease = held(left / 60)
        spark.during = lambda path: setattr(clock, "at", clock.at + reading * (path == "/api/v1/projects"))
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == (0 if removed else 1)
    assert len(spark.realm.writes) == (2 if removed else 0)
    assert all(clock.at + seconds <= runs_out for seconds, _ in spark.slept)


@pytest.mark.parametrize("each, in_time", [(30, True), (31, False)])
def test_a_change_that_takes_too_long_never_frees_the_box(clock, spark, monkeypatch, capsys, each, in_time):
    # The box is held for exactly as long as the last look asks for. The change may then take a minute, and no more.
    overprivileged(spark)

    def keycloak(*request):
        clock.at += each * (request[0] == "DELETE")
        return spark.realm(*request)
    monkeypatch.setattr(provisioning, "connect", lambda args: keycloak)

    def answer():
        spark.lease = held(13)
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == (0 if in_time else 1)
    out, err = capsys.readouterr()
    assert len(spark.realm.writes) == 2 and (provisioning.BOX_IS_FREE in out) == in_time and ("Run this again now" in err) != in_time


TAKEN_AGAIN = held(30, since="2026-12-22T22:01:07Z")


@pytest.mark.parametrize("while_, lease, kept", [
    ("waiting", held(0, "squad") | {"expires_at": None}, False),
    ("waiting", TAKEN_AGAIN, False),
    ("deciding", TAKEN_AGAIN, False),
    ("reading the Campaigns", TAKEN_AGAIN, False),
    ("waiting", held(59), True),  # renewed: SquadOps then keeps the time it was first taken
    ("deciding", held(59), True),
])
def test_a_box_given_back_at_any_time_since_the_first_look_is_a_failure(spark, monkeypatch, capsys, while_, lease, kept):
    overprivileged(spark)

    def answer():
        spark.lease = lease if while_ == "deciding" else spark.lease
        spark.during = lambda path: setattr(spark, "lease", lease) if (while_, path) == ("reading the Campaigns", "/api/v1/campaigns") else None
        return "remove"
    spark.answer = answer
    monkeypatch.setattr(provisioning.time, "sleep", lambda seconds: setattr(spark, "lease", lease))
    assert spark.run("--remove-operator") == (0 if kept else 1)
    out = capsys.readouterr().out
    assert ("SquadOps's box was held throughout, since 2026-12-22 " in out) == kept and ("WRONG  SquadOps's box was not held" in out) != kept
    assert provisioning.BOX_IS_FREE in out  # even so: the wait is over


def test_a_box_given_back_while_the_owner_decides_stops_the_removal(spark):
    overprivileged(spark)

    def answer():
        spark.lease = held(30, "squad")
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 1
    assert spark.realm.writes == []


@pytest.mark.parametrize("slow", ["the owner", "SquadOps"])
def test_an_answer_or_campaigns_that_outlast_keycloaks_sign_in_do_not_stop_the_removal(spark, monkeypatch, slow):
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
        if slow == "the owner":
            signed_in.clear()
        else:
            spark.during = lambda path: signed_in.clear() if path == "/api/v1/campaigns" else None
        return "remove"
    spark.answer = answer
    assert spark.run("--remove-operator") == 0
    assert "operator" not in review.held | review.allowed


@pytest.mark.parametrize("where", ["both", "held", "allowed"])
def test_the_whole_realm_is_compared_and_only_the_two_grants_have_gone(spark, capsys, where):
    review = overprivileged(spark)
    lines = {"held": "  gone  /users/campaign-review/realmRoles: operator",
             "allowed": "  gone  /scopeMappings/campaign-review/roles: operator"}
    if where != "both":
        getattr(review, "allowed" if where == "held" else "held").discard("operator")
    assert spark.run("--remove-operator") == 0
    out = capsys.readouterr().out
    assert sorted(line for line in out.splitlines() if line.startswith(("  gone", "  new", "  changed"))) == sorted(
        lines.values() if where == "both" else [lines[where]])


def changed_meanwhile(spark, capsys, change):
    """The removal, while somebody else changes something in the realm. Returns its exit code and all it printed."""
    overprivileged(spark)

    def answer():
        change(spark.realm)
        return "remove"
    spark.answer = answer
    return spark.run("--remove-operator"), "".join(capsys.readouterr())


@pytest.mark.parametrize("change, said", [
    (lambda r: r.clients["campaign-evidence"].held.add("operator"), "new  /users/campaign-evidence/realmRoles  (0 gone, 1 new)"),
    (lambda r: r.clients["campaign-operations"].allowed.clear(), "gone  /scopeMappings/campaign-operations/roles  (1 gone, 0 new)"),
    (lambda r: r.clients["campaign-review"].held.add("viewer"), "new  /users/campaign-review/realmRoles  (0 gone, 1 new)"),
    (lambda r: r.clients["campaign-review"].body.update(enabled=False), "new  /clients/campaign-review/enabled  (0 gone, 1 new)"),
    (lambda r: r.people["squadops-admin"].discard("admin"), "gone  /people/person-0/grants  (2 gone, 0 new)"),
    (lambda r: r.add("somebody-elses", "key", {"operator"}), "new  /users/somebody-elses/realmRoles  (0 gone, 2 new)"),
    (lambda r: r.composites.update(viewer={"operator"}), "new  /roles/realm/r-viewer/name  (0 gone, 1 new)"),
    (lambda r: r.settings.update(accessTokenLifespan=60), "changed  /accessTokenLifespan  (1 gone, 1 new)"),
])
def test_anything_else_that_changed_meanwhile_is_named_and_is_a_failure(spark, capsys, change, said):
    code, printed = changed_meanwhile(spark, capsys, change)
    assert code == 1 and "WRONG  not part of the removal: " + said + "\n" in printed
    assert "not part of the removal: gone  /scopeMappings/campaign-review/roles" not in printed
    assert provisioning.BOX_IS_FREE in printed  # a surprise, but the wait has run its course


@pytest.mark.parametrize("change, said", [
    (lambda r: r.about["squadops-admin"].update(email="after@private.example"), "changed  /people/person-0/email  (1 gone, 1 new)"),
    (lambda r: r.about["squadops-admin"].update(username="jo.private"), "changed  /people/person-0/username  (1 gone, 1 new)"),
    (lambda r: r.about["squadops-admin"].update(attributes={"private number": ["555 0100"]}), "new  /people/person-0/attributes  (0 gone, 1 new)"),
    (lambda r: r.people.update({"jo.private": {"viewer"}}), "new  /people/person-2/username  (0 gone, 1 new)"),
    (lambda r: r.clients["campaign-evidence"].body.update(redirectUris=["https://private.example"]), "new  /clients/campaign-evidence/redirectUris  (0 gone, 1 new)"),
    (lambda r: r.settings.update(smtpServer={"user": "private"}), "new  /smtpServer/user  (0 gone, 1 new)"),
])
def test_what_changed_is_named_without_a_value_because_the_evidence_is_published(spark, capsys, change, said):
    code, printed = changed_meanwhile(spark, capsys, change)
    assert code == 1 and "WRONG  not part of the removal: " + said + "\n" in printed
    assert "private" not in printed and "555" not in printed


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
    spark.scopes["campaign-triage"] = {"campaigns:control"}  # found last, when all three clients and keys are made
    assert spark.run(*PREPARE) == 1
    assert staged(spark) == {} and spark.realm.clients == {}
    spark.scopes["campaign-triage"] = good
    assert spark.run(*PREPARE) == 0
    assert set(staged(spark)) == {"config.json", "control.pem", "review.pem", "read.pem"}
    clients = json.loads((spark.staging / "config.json").read_text())["clients"]
    for principal, name in PRINCIPALS.items():
        pem = spark.staging / (principal + ".pem")
        assert clients[principal]["key_file"] == str(pem) and pem.stat().st_mode & 0o777 == 0o600
        assert clients[principal]["public_key"] == public_half(pem) == spark.realm.clients[name].body["attributes"]["jwt.credential.public.key"]
    assert len({c["public_key"] for c in clients.values()}) == 3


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
