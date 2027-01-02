#!/usr/bin/env python3
"""Owner-side preparation: create five scoped JWT-authenticated clients; never print credentials.

  prepare-campaign-auth.py --channels UUID...   create the clients that don't exist; check the ones that do
  prepare-campaign-auth.py --check              check all five; change nothing
  prepare-campaign-auth.py --remove-operator    take `operator` off campaign-review, after asking, while an operator
                                                holds SquadOps's box

Runs as the owner on the Spark. The existing Keycloak bootstrap admin credential is read in
memory from its container. New signing keys remain in a 0700 staging directory until the root
installer moves them to the broker. No client is given admin or campaigns:control.

A config.json in that directory means that the last preparation succeeded, with the keys it names. The
installer refuses any other.

A client that exists is checked, never changed. One with any role more or less than CLIENTS gives it is
refused, and the owner decides. --remove-operator is the only thing here that changes an existing grant.
"""
import argparse
import base64
import collections
import datetime
import hashlib
import itertools
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from runtime.campaigns.auth import API
from runtime.campaigns.core import Refused

# The review client is not an `operator`: that role would let it answer a plan gate SquadOps escalated on
# a campaign that never delegated one (squad-ops #2760).
CLIENTS = {"control": ("campaign-operations", ["campaign-supervisor"]),
           "review": ("campaign-review", ["campaign-supervisor"]),
           "read": ("campaign-evidence", ["campaign-triage"])}
# --remove-operator is about those three, and has to work before the two below exist: preparation refuses until it is done.
CAMPAIGN = tuple(CLIENTS)
# SquadOps's deploy service keeps whoever asks for a deployment apart from whoever verifies it by the client (SIP-0119 §3.3).
# `deploy-operations` and `deploy-verification` are SquadOps's own, for its own deployments. A record names the client that
# asked, and the broker tells the crew's by it.
CLIENTS |= {"deploy": ("crew-deploy-operations", ["deployer"]), "verify": ("crew-deploy-verification", ["deploy-verifier"])}
# With either of these, SquadOps doesn't ask whether a Campaign delegated its escalated plan gate.
BYPASS = {"cycles:write", "campaigns:control"}

# The rest is for --remove-operator, in seconds. A token from before it carries the role for as long as it lasts, and SquadOps
# takes one for a minute after it expires. WAIT covers that for a token of up to LIFE, which is what SquadOps's realm file has
# always set, and a minute more. It's never worked out from a token issued now: an older one may have been given longer.
LIFE, WAIT = 600, 720
# For how much longer SquadOps's box has to be held at the last look before the change. Nothing here gives it back, so this
# covers a run that is cut off too.
HOLD = 2700
# Of what it prints, only evidence() is published: remove-review-operator.sh gives a key for it, new each time, and saves only
# the lines that are signed with that. They hold this code's own words, numbers, times, and of the names that Keycloak and
# SquadOps give, only these: the roles above and operator, and what SquadOps permits those.
MARK = "EVIDENCE  "
KEY = os.environ.pop("EVIDENCE_KEY", "")  # so no program that this starts has it
NUMBERS = itertools.count(1)
PUBLIC = {"campaign-supervisor", "campaign-triage", "operator", "agents:read", "campaigns:control", "campaigns:manage",
          "campaigns:read", "campaigns:supervise", "cycles:read", "cycles:write", "memory:read", "memory:replay",
          "scenarios:draft", "scenarios:read", "tasks:read", "tasks:write", "workers:read"}
# What a change that isn't part of the removal is called there, by where the realm has it. The place itself stays private.
KINDS = {"clients": "clients", "clientScopes": "client scopes", "clientScopeMappings": "scope mappings", "groups": "groups",
         "people": "people", "roles": "roles", "scopeMappings": "scope mappings", "users": "service accounts"}


def whole(text, names=()):
    """A line with everything in it. What a server named stays on that one line, so that none can pass for the evidence."""
    return text + " ".join(", ".join(sorted(names)).splitlines())


def log(text, names=()):
    print(whole(text, names), flush=True)


def evidence(text, names=()):
    """One line to publish. `text` is only ever this code's own words, numbers and times. Anything that a server named comes
    in `names`: what isn't in PUBLIC is counted here, and named only in the line after it, which isn't published. It starts
    with a return, because the terminal shows a key that is pressed meanwhile, and the mark has to come first."""
    others = set(names) - PUBLIC
    line = (whole(text, set(names) & PUBLIC) + (" and " if others and set(names) & PUBLIC else "")
            + (f"{len(others)} not named here" if others else ""))
    if KEY:  # numbered, so that a line that is lost on the way is missed
        line = f"{next(NUMBERS)}  {line}"
        line = hashlib.sha256(f"{KEY}  {line}".encode()).hexdigest()[:16] + "  " + line  # no longer, because the owner reads it too
    print("\r" + MARK + line, flush=True)
    if others:
        log(text, names)


def fetch(open_request, request, server):
    """One answer, parsed. A failure names the server and the route, and never the body or its credentials."""
    route = f"{request.get_method()} {urllib.parse.urlsplit(request.full_url).path}"
    try:
        with open_request(request, timeout=20) as response:
            data = response.read()
    except urllib.error.HTTPError as e:
        raise Refused(f"{server} refused {route} (HTTP {e.code})") from None
    except OSError as e:
        raise Refused(f"{server} didn't answer {route} ({getattr(e, 'reason', None) or type(e).__name__})") from None
    return json.loads(data) if data else None


def connect(args):
    """The realm's admin API, as Keycloak's own bootstrap admin."""
    info = json.loads(subprocess.run(["docker", "inspect", "squadops-keycloak"],
                                    capture_output=True, text=True, check=True).stdout)[0]
    env = dict(x.split("=", 1) for x in info["Config"]["Env"] if "=" in x)
    username = env.get("KC_BOOTSTRAP_ADMIN_USERNAME") or env.get("KEYCLOAK_ADMIN")
    password = env.get("KC_BOOTSTRAP_ADMIN_PASSWORD") or env.get("KEYCLOAK_ADMIN_PASSWORD")
    form = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli",
                                   "username": username, "password": password}).encode()
    headers = {"Host": urllib.parse.urlsplit(args.keycloak).netloc}
    req = urllib.request.Request(args.keycloak_connect + "/realms/master/protocol/openid-connect/token", data=form, headers=headers)
    admin = fetch(urllib.request.urlopen, req, "Keycloak")["access_token"]

    def kc(method, suffix, body=None):
        raw = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(args.keycloak_connect + "/admin/realms/" + args.realm + suffix,
            data=raw, method=method, headers={**headers, "Authorization": "Bearer " + admin, "Content-Type": "application/json"})
        return fetch(urllib.request.urlopen, req, "Keycloak")
    return kc


def registered(kc, client_id):
    """The client as the realm holds it, or None. Never one that this script didn't make."""
    held = kc("GET", "/clients?clientId=" + client_id)
    if held and held[0].get("attributes", {}).get("nostromo.managed_by") != "campaign-broker-v1":
        raise Refused("existing client is not owned by this installer: " + client_id)
    return held[0] if held else None


def account(kc, client):
    return "/users/" + kc("GET", "/clients/" + client["id"] + "/service-account-user")["id"]


def effective(kc, realm, client):
    """The roles a client has, in the two places a token needs them. Both are Keycloak's effective
    readings, so a role that comes through a composite, a group or full scope counts."""
    usual = {"default-roles-" + realm, "offline_access", "uma_authorization"}  # every account's; no use in SquadOps
    paths = {"service account": account(kc, client) + "/role-mappings/realm/composite",
             "scope mappings": "/clients/" + client["id"] + "/evaluate-scopes/scope-mappings/" + realm + "/granted"}
    return {place: {role["name"] for role in kc("GET", path)} - usual for place, path in paths.items()}


def differences(client_id, roles, has):
    """Every place that doesn't have exactly `roles`: what is wrong there, and with which roles."""
    return [(f"{client_id}: {what} in its {place}: ", names) for place, held in has.items()
            for what, names in (("extra", held - set(roles)), ("missing", set(roles) - held)) if names]


def reason(e):
    """This code's own refusals in full. Of anything else only the type, since its text could hold a credential."""
    return str(e) if isinstance(e, Refused) else type(e).__name__


def public_half(key):
    """The public half of a signing key, in the form Keycloak holds it. The installer compares it too."""
    done = subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout"], capture_output=True, text=True)
    if done.returncode:
        raise Refused("not a private key that openssl can read: " + str(key))
    return "".join(line for line in done.stdout.splitlines() if not line.startswith("---"))


def not_ready(kc, realm, staging, principal):
    """Why a client that exists can't be used as it stands: its roles, and the staged key it was made with."""
    client_id, roles = CLIENTS[principal]
    client, key = registered(kc, client_id), staging/(principal + ".pem")
    if client is None:
        return []
    wrong = [whole(*line) for line in differences(client_id, roles, effective(kc, realm, client))]
    if not key.exists():
        return [*wrong, f"{client_id}: its signing key is not in {staging}, and a new one would not be accepted. Copy the broker's back"]
    if client["attributes"].get("jwt.credential.public.key") != public_half(key):
        wrong.append("registered client key differs from staging: " + client_id)
    return wrong


def credentials(args, folder, principal, client_id):
    return {**({} if principal in CAMPAIGN else {"api_url": args.deployer}), "client_id": client_id, "key_file": str(folder/(principal + ".pem")), "kid": "campaign-" + principal + "-v1",
            "token_url": args.keycloak + "/realms/" + args.realm + "/protocol/openid-connect/token",
            "token_connect_url": args.keycloak_connect + "/realms/" + args.realm + "/protocol/openid-connect/token"}


def permissions(api, principal):
    """What SquadOps itself reads in a client's token: its roles and what they permit. And the token's times."""
    token = api.token(principal)
    request = urllib.request.Request(api.config["api_url"].rstrip("/") + "/auth/userinfo",
                                     headers={"Authorization": "Bearer " + token})
    seen = fetch(api.opener.open, request, "SquadOps")
    claims = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
    return set(seen["roles"]), set(seen["scopes"]), claims["iat"], claims["exp"]


def clock(moment):
    return time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(moment))


def report(kc, args, config, say=log):
    """Print each client's roles, and what SquadOps lets a fresh token do. Returns what is wrong, each with the names in it."""
    api = API(config)  # new each time, because it keeps tokens, and an older token keeps its older roles
    wrong = []
    for principal in config["clients"]:
        client_id, roles = CLIENTS[principal]
        client = registered(kc, client_id)
        if client is None:
            wrong.append((client_id + ": not in the realm", ()))
            continue
        has = effective(kc, args.realm, client)
        carried, permitted, issued, expires = permissions(api, principal)
        has["fresh token"] = carried
        say(client_id)
        for place, names in [*has.items(), ("SquadOps permits", permitted)]:
            say(f"  {place:<16} ", names)
        say(f"  {'token issued':<16} {clock(issued)}, for {(expires - issued) // 60} min")
        wrong += differences(client_id, roles, has)
        if permitted & BYPASS:
            wrong.append((client_id + ": SquadOps permits it ", permitted & BYPASS))
    return wrong


def no_campaign_running(config):
    """Refuse while SquadOps has any Campaign under way, the crew's or not. A draft hasn't started."""
    api, size, running = API(config), 20, []
    for project in api("read", "GET", "/api/v1/projects", None):
        offset = 0
        while True:
            page = api("read", "GET", "/api/v1/campaigns", None,
                       query={"project_id": project["project_id"], "limit": str(size), "offset": str(offset)})
            running += [c["campaign_id"] + " (" + c["state"] + ")" for c in page if c["state"] not in ("draft", "completed")]
            if len(page) < size:
                break
            offset += size
    if running:
        raise Refused("a Campaign is running: " + ", ".join(running) + ". Nothing was changed")


def box(config):
    """Which operator last took SquadOps's box, since when and until when. SquadOps gives it to one only while no Campaign
    is under way, and launches none until it is given back or runs out."""
    lease = API(config)("read", "GET", "/api/v1/box/lease", None)["lease"]
    if not lease or lease["holder"] != "operator":
        return None, None, 0
    return lease["held_by"], *(datetime.datetime.fromisoformat(lease[at]).timestamp() for at in ("acquired_at", "expires_at"))


def box_held(config, seconds, since=None):
    """Since when and until when an operator holds it. Refused unless that is for at least `seconds` more, and still the
    hold that began at `since`."""
    by, start, until = box(config)
    if until < time.time() + seconds:
        now = f"{by} holds it only until {clock(until)}" if until > time.time() else "no operator does"
        raise Refused(f"an operator has to hold SquadOps's box for the next {seconds // 60} minutes, and {now}. "
                      "How to take it: docs/runbooks/campaign-control.md. Nothing was changed")
    if since not in (None, start):
        raise Refused("SquadOps's box was given back meanwhile, and taken again. Nothing was changed")
    return start, until


def short_tokens(config):
    """Refuse while SquadOps's tokens last longer than the wait covers."""
    _, _, issued, expires = permissions(API(config), "review")
    if (lasts := expires - issued) > LIFE:
        raise Refused(f"a token lasts {lasts / 60:g} minutes here, and this covers only ones of up to {LIFE // 60}. If that is "
                      f"shortened, wait {lasts // 60 + 2} minutes after it before running this again: a token from before keeps "
                      "its longer life. Nothing was changed")


def everything(kc):
    """All that the realm holds, each setting and grant as its path and its value, to compare before and after a change.
    Keycloak's own export blanks the secrets, and has the clients' accounts but not the people's."""
    realm = kc("POST", "/partial-export?exportClients=true&exportGroupsAndRoles=true")  # a POST, but it only reads
    realm["people"] = {person["id"]: {**person, "grants": kc("GET", "/users/" + person["id"] + "/role-mappings"),
                                      "groups": kc("GET", "/users/" + person["id"] + "/groups")}
                       for person in kc("GET", "/users?max=100000")}

    def lines(value, where):
        if isinstance(value, dict):
            return {line for key, part in value.items() for line in lines(part, f"{where}/{key}")}
        if isinstance(value, list):
            return {line for i, part in enumerate(value) for line in lines(part, f"{where}/{name(part, i)}" if isinstance(part, dict) else where)}
        return {(where, str(value))}

    def name(part, i):
        return next((part[key] for key in ("serviceAccountClientId", "clientId", "client", "clientScope", "id") if key in part), i)
    return lines(realm, "")


def changes(before, after, place):
    """Where two readings of the realm differ, by what `place` makes of a path, and in how many values. Never which values."""
    gone, new = (collections.Counter(place(where.split("/")) for where, _ in side) for side in (before - after, after - before))
    return [f"{where}: {gone[where]} gone, {new[where]} new" for where in sorted(gone | new)]


def remove_operator(args, config):
    """Take `operator` off campaign-review in both places, once the owner says so at a terminal, and wait until SquadOps
    takes no older token. With nothing left to take off it waits all the same, because an earlier run may just have done it.
    SquadOps's box has to be held for longer than that, and stays so. Returns what else is wrong, as report() does."""
    kc = connect(args)
    client_id = CLIENTS["review"][0]
    client = registered(kc, client_id)
    if client is None:
        raise Refused(client_id + " is not in the realm")
    places = {"service account": account(kc, client) + "/role-mappings/realm",
              "scope mappings": "/clients/" + client["id"] + "/scope-mappings/realm"}
    grants = {place: [r for r in kc("GET", path) if r["name"] == "operator"] for place, path in places.items()}
    grants = {place: found for place, found in grants.items() if found}
    short_tokens(config)
    since, until = box_held(config, HOLD + 300)
    no_campaign_running(config)
    before = everything(connect(args))  # signed in again, here and below: that lasts a minute, and SquadOps can take longer
    if grants:
        if not sys.stdin.isatty():
            raise Refused("the owner confirms this at a terminal. Nothing was changed")
        if input(f"\nNo Campaign is running, and SquadOps launches none before {clock(until)}. Take operator off {client_id}, in its "
                 f"{' and its '.join(grants)}? Answer before {clock(until - HOLD)}. Type remove: ").strip() != "remove":
            raise Refused("not confirmed. Nothing was changed")
        no_campaign_running(config)
        short_tokens(config)
        kc = connect(args)
        _, until = box_held(config, HOLD, since)  # last, because the others take their time
    args.begun, looked, removed = bool(grants), time.time(), []
    try:  # nothing is printed between that look and the change, because a paused terminal would hold the change up
        for place, found in grants.items():
            kc("DELETE", places[place], found)
            removed.append(place)
    finally:
        waiting = time.time() + WAIT
        evidence("")
        evidence(f"At {clock(looked)} no Campaign was running, and SquadOps's box was held, since {clock(since)} "
                 f"and until {clock(until)}.")
        for place in removed:
            evidence("Removed operator from its " + place)
    if not grants:
        evidence(client_id + " has no operator grant of its own left to remove. An earlier run may have just removed it, "
                 "so this waits too.")
    after = everything(connect(args))
    meant = {(f"/users/{client_id}/realmRoles", "operator"), (f"/scopeMappings/{client_id}/roles", "operator")} & (before - after)
    others = changes(before - meant, after, lambda path: KINDS.get(path[1], "other settings of the realm"))
    evidence(f"The whole realm was compared, before and after: {len(before)} settings and grants. What changed:")
    for line in [*(f"gone  {where}: {role}" for where, role in sorted(meant)),
                 *("not part of the removal, in " + kind for kind in others)] or ["nothing"]:
        evidence("  " + line)
    for place in changes(before - meant, after, lambda path: "/".join(path[:4])):
        log("    ", {place})
    evidence(f"Waiting until {clock(waiting)}, always {WAIT // 60} minutes. By then SquadOps takes no token from before this, "
             f"if it lasts {LIFE // 60} minutes or less.")
    log("SquadOps launches no Campaign meanwhile. Leave this open.")
    while (left := waiting - time.time()) > 0:  # again if the clock is set back, because SquadOps goes by it too
        time.sleep(left)
    wrong = [("not part of the removal, in " + kind, ()) for kind in others]
    _, start, end = box(config)
    if start == since and end >= waiting:  # SquadOps keeps that time when the box is renewed, not when it is taken again
        evidence(f"SquadOps's box was held throughout, since {clock(since)}. This doesn't give it back: the hold ends by "
                 f"itself, at {clock(end)}.")
    else:
        wrong.append(("SquadOps's box was not held throughout, so a Campaign may have begun while an older token still worked", ()))
    return wrong


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--realm", default="squadops-local")
    p.add_argument("--keycloak", default="http://spark:8180")
    p.add_argument("--keycloak-connect", default="http://127.0.0.1:8180", help="host-local transport; issuer stays --keycloak")
    p.add_argument("--api", default="http://127.0.0.1:8001")
    p.add_argument("--deployer", default="http://127.0.0.1:8010", help="SquadOps's deploy service, which listens on the Spark only")
    p.add_argument("--staging", default=str(Path.home()/".config/nostromo/campaign-provision"))
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--channels", nargs="+", help="decision channel UUIDs, not names")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--remove-operator", action="store_true")
    p.set_defaults(begun=False)  # whether --remove-operator has come to its change
    args = p.parse_args()
    os.umask(0o077)
    staging = Path(args.staging)
    if args.channels:
        staging.mkdir(parents=True, exist_ok=True, mode=0o700)
    if staging.is_symlink() or not staging.is_dir() or staging.stat().st_mode & 0o077:
        raise SystemExit("staging directory must exist, be owner-only and not be a symlink")
    if args.channels:
        return prepare(args, staging)
    config = {"api_url": args.api, "clients": {principal: credentials(args, staging, principal, CLIENTS[principal][0])
                                               for principal in (CAMPAIGN if args.remove_operator else CLIENTS)}}
    missing = {principal: c["key_file"] for principal, c in config["clients"].items() if not Path(c["key_file"]).exists()}
    if missing:
        new = ("" if set(missing) <= set(CAMPAIGN) else
               " The two for deployments are made by the first preparation with --channels: until then there is nothing to copy for them.")
        raise SystemExit("no staged signing key: " + ", ".join(missing.values()) +
                         ". To copy the broker's back: docs/runbooks/campaign-control.md." + new)
    wrong, say = [], evidence if args.remove_operator else log
    try:
        if args.remove_operator:
            say("Before:")
            report(connect(args), args, config, say)
            wrong += remove_operator(args, config)
            say("")
            say("After:")
        wrong += report(connect(args), args, config, say)
    except (Exception, KeyboardInterrupt) as e:
        print(whole("\nStopped: ", {reason(e)}), file=sys.stderr, flush=True)
        for text, names in wrong:
            say("WRONG  " + text, names)
        if args.remove_operator:
            say("Stopped before the end" + (". A removal may be missing above." if args.begun else ", with nothing changed."))
            log("--check shows where it stands. It is safe to run this again.")
        return 1
    say("")
    for text, names in wrong or [("Every client has exactly the roles it should.", ())]:
        say(("WRONG  " if wrong else "") + text, names)
    return 1 if wrong else 0


def prepare(args, staging):
    """Make what is missing, check everything, and only then put the keys and config.json where the installer looks."""
    ready = staging/"config.json"
    ready.unlink(missing_ok=True)  # the last preparation's: if this one fails, neither can be installed
    config = {"api_url": args.api, "clients": {}, "public_keys": {}, "callers": {},
              "decision_channels": args.channels, "decision_ttl_s": 1800,
              "database": "/var/lib/nostromo-campaign-broker/control.sqlite3",
              "window_flag": "/var/lib/nostromo-campaign-broker/squad-window",
              "socket": "/run/nostromo-campaigns/control.sock"}
    import yaml
    manifest = yaml.safe_load((ROOT/"crew/manifest.yaml").read_text())
    config["watcher_auth_tag"] = manifest["agents"]["mother"]["buzz_auth_tag"]
    if manifest["agents"]["mother"]["model"] != manifest["agents"]["brett"]["model"]:
        raise SystemExit("shared inference requires matching pinned Mother/Brett models")
    config["shared_model"] = manifest["agents"]["mother"]["model"]
    for role, entry in manifest["agents"].items():
        config["public_keys"][role] = entry["buzz_pubkey"]
        config["callers"][str(pwd.getpwnam(role).pw_uid)] = role
    config["public_keys"]["owner"] = manifest["owner"]["buzz_pubkey"]
    config["callers"][str(os.getuid())] = "owner"
    made, new = {}, Path(tempfile.mkdtemp(prefix="unfinished-", dir=staging))  # new keys stay in here until all is well
    try:
        kc = connect(args)
        # Before anything is made: what is already there has to be right as it stands.
        wrong = [line for principal in CLIENTS for line in not_ready(kc, args.realm, staging, principal)]
        if wrong:
            raise Refused("; ".join(wrong) + ". An existing client is never changed here: docs/runbooks/campaign-control.md")
        for principal, (client_id, roles) in CLIENTS.items():
            folder = staging if (staging/(principal + ".pem")).exists() else new
            key = folder/(principal + ".pem")
            if folder is new:
                subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)],
                               capture_output=True, check=True)
            key.chmod(0o600)
            public = public_half(key)
            config["clients"][principal] = {**credentials(args, folder, principal, client_id), "public_key": public}
            client = registered(kc, client_id)
            if client is None:
                client = {"clientId": client_id, "name": client_id, "enabled": True, "protocol": "openid-connect",
                    "publicClient": False, "clientAuthenticatorType": "client-jwt", "serviceAccountsEnabled": True,
                    "standardFlowEnabled": False, "directAccessGrantsEnabled": False, "fullScopeAllowed": False,
                    "attributes": {"nostromo.managed_by": "campaign-broker-v1", "use.jwks.url": "false",
                                   "jwt.credential.public.key": public,
                                   "jwt.credential.kid": config["clients"][principal]["kid"],
                                   "token.endpoint.auth.signing.alg": "RS256"},
                    "defaultClientScopes": ["roles"],
                    "protocolMappers": [{"name": "runtime-api-audience", "protocol": "openid-connect",
                        "protocolMapper": "oidc-audience-mapper", "consentRequired": False,
                        "config": {"included.client.audience": "squadops-runtime", "id.token.claim": "false", "access.token.claim": "true"}}]}
                made[client_id] = public
                kc("POST", "/clients", client)
                client = kc("GET", "/clients?clientId=" + client_id)[0]
                resolved = [kc("GET", "/roles/" + role) for role in roles]
                kc("POST", account(kc, client) + "/role-mappings/realm", resolved)
                kc("POST", "/clients/" + client["id"] + "/scope-mappings/realm", resolved)
            if principal == "control":
                config["control_principal"] = account(kc, client).removeprefix("/users/")
            print(principal + ": separate signed-JWT client, roles " + ", ".join(roles), flush=True)
        api = API(config)
        for principal in CLIENTS:
            api(principal, "GET", "/api/v1/projects" if principal in CAMPAIGN else "/api/v1/deploys/current", None)
            print(principal + ": authenticated read through deployed API succeeded", flush=True)
        kc = connect(args)  # again: Keycloak's admin sign-in lasts a minute, and SquadOps may have been slow to answer
        wrong = report(kc, args, config)  # and after: every client, new or not, as SquadOps will see it
        if wrong:
            raise Refused("; ".join(whole(*line) for line in wrong))
        for principal, client in config["clients"].items():
            client["key_file"] = str(staging/(principal + ".pem"))
        (new/"config.json").write_text(json.dumps(config, indent=2) + "\n")
        for key in new.glob("*.pem"):
            key.replace(staging/key.name)
        (new/"config.json").replace(ready)  # last: the installer goes by this file
    except (Exception, KeyboardInterrupt) as e:
        ready.unlink(missing_ok=True)
        # A partial first provisioning is not left with enabled, unverified client grants. Nor without its
        # grants, or its key: the next run would refuse that client, not finish it.
        removed, left = [], []
        for client_id, public in made.items():
            try:
                kc = connect(args)
                client = registered(kc, client_id)
                if client and client["attributes"].get("jwt.credential.public.key") == public:
                    kc("DELETE", "/clients/" + client["id"])
                    removed.append(client_id)
            except Exception:
                left.append(client_id)
        print("Provisioning failed; " + ("newly created clients removed. " if removed else "" if left else "no client was created. ")
              + "".join(f"Couldn't confirm that {c} was removed again: if it is in Keycloak, delete it there first. " for c in left)
              + reason(e) + "\nNothing can be installed until a preparation succeeds.", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(new, ignore_errors=True)
    print("Prepared configuration and owner-only keys at " + str(staging))
    return 0


if __name__ == "__main__":
    sys.exit(main())
