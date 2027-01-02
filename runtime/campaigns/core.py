"""Caller-bounded campaign operations. Runtime records remain authoritative in SquadOps."""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path


class Refused(Exception):
    """An explicit policy, evidence or state refusal, safe to show the caller."""


class NotSent(Refused):
    """It failed before anything went to SquadOps: our own key, or its sign-in server. So nothing can have begun there."""


class RefusedBySquadOps(Refused):
    """SquadOps answered a request with a refusal. The text gives only the status, as before.

    ``said`` holds its own words when it gives them in its one shape: a code, a message and the
    fields that are wrong (squad-ops #3703). Only the check of a definition and the refusal tests
    show them, because the message can repeat a value of the request. The first request holds
    nothing but the definition the owner is asked to approve, and the others are fixed.
    """

    def __init__(self, status, said=None):
        super().__init__(f"SquadOps refused the operation (HTTP {status}); inspect its control log")
        self.status, self.said = status, said


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# The broker reads a signed message with str.splitlines(). JSON already escapes every separator below
# U+0020; these three it leaves raw. Escaped, they parse back to the same value, so a record line
# can never break in two. canonical() itself must not change: it feeds digests and fingerprints.
_LINE_BREAKS = {"\u0085": "\\u0085", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def record_line(prefix, value):
    """One signed record line, `prefix: {json}`, guaranteed to stay one line."""
    text = canonical(value)
    for raw, escaped in _LINE_BREAKS.items():
        text = text.replace(raw, escaped)
    return prefix + ": " + text


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", value):
        raise Refused("invalid identifier")
    return value


def exact(data, required, optional=()):
    if not isinstance(data, dict):
        raise Refused("missing or unexpected request fields")
    # Name the fields (never their values), so an attended caller can correct the request. On
    # 2026-11-01 Ripley's binding carried cycle_id and the bare refusal didn't say so.
    extra, missing = sorted(set(data) - set(required) - set(optional)), sorted(set(required) - set(data))
    if extra or missing:
        said = "; ".join(part for part in (extra and "unexpected: " + ", ".join(map(str, extra))[:200],
                                           missing and "missing: " + ", ".join(missing)) if part)
        raise Refused(f"missing or unexpected request fields ({said})")


def reading(answer):
    """The digest of a definition as SquadOps reads it: the project, the objective and the policy
    of its answer to a check, to a creation or to a reading of the campaign."""
    return digest({key: answer.get(key) for key in ("project_id", "objective", "policy")})


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS definitions(name TEXT PRIMARY KEY, body TEXT, sha TEXT);
            CREATE TABLE IF NOT EXISTS campaigns(id TEXT PRIMARY KEY, definition TEXT,
                channel TEXT, thread TEXT, owner TEXT);
            CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, caller TEXT, hash TEXT,
                state TEXT, result TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY, fingerprint TEXT,
                status TEXT, failures INTEGER DEFAULT 0, report TEXT);
            CREATE TABLE IF NOT EXISTS analyses(campaign TEXT PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS deploys(record TEXT PRIMARY KEY, action TEXT NOT NULL, revision TEXT NOT NULL,
                channel TEXT NOT NULL, thread TEXT NOT NULL, asked REAL NOT NULL, heard TEXT);
            -- Above, `heard` is how it ended, once the role whose move that is has read it in its own answer. It isn't told again.
            -- Each time a request was sent. SquadOps keeps a record of every one it refuses, under no id of ours.
            -- `heard` is when its own answer came. `ended` is set as well when the answer to a later attempt settled it.
            CREATE TABLE IF NOT EXISTS deploy_attempts(n INTEGER PRIMARY KEY, id TEXT NOT NULL, caller TEXT NOT NULL,
                action TEXT NOT NULL, revision TEXT NOT NULL, channel TEXT NOT NULL, thread TEXT NOT NULL,
                sent REAL NOT NULL, heard REAL, ended REAL, record TEXT, unsure TEXT);
            -- The refusals of an act that its role hasn't confirmed reading. `about` is a commit, or the record to verify.
            CREATE TABLE IF NOT EXISTS deploys_unheard(id TEXT PRIMARY KEY, caller TEXT NOT NULL, action TEXT NOT NULL,
                about TEXT NOT NULL, channel TEXT NOT NULL, thread TEXT NOT NULL, said TEXT NOT NULL, at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS launches(definition TEXT PRIMARY KEY, request TEXT UNIQUE, campaign TEXT);
            CREATE TABLE IF NOT EXISTS definition_checks(name TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS refusal_tests(campaign TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS review_budgets(name TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS automation(campaign TEXT PRIMARY KEY, deadline REAL NOT NULL,
                state TEXT NOT NULL, reason TEXT);
            CREATE TABLE IF NOT EXISTS review_jobs(id TEXT PRIMARY KEY, campaign TEXT NOT NULL,
                role TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL,
                reserved INTEGER NOT NULL DEFAULT 0, claimed REAL, result TEXT, proof TEXT, usage TEXT,
                failure_diagnostic TEXT);
            CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY, thread TEXT NOT NULL, state TEXT NOT NULL,
                body TEXT NOT NULL, created REAL NOT NULL, claimed REAL, attempts INTEGER NOT NULL DEFAULT 0,
                card_event TEXT UNIQUE, posted REAL, approval_event TEXT UNIQUE, launch TEXT);
            CREATE TABLE IF NOT EXISTS decision_cards(id TEXT PRIMARY KEY, campaign TEXT NOT NULL,
                thread TEXT NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL,
                claimed REAL, attempts INTEGER NOT NULL DEFAULT 0, card_event TEXT UNIQUE, posted REAL,
                answer_event TEXT UNIQUE, outcome TEXT);
            CREATE TABLE IF NOT EXISTS away(campaign TEXT NOT NULL, step TEXT NOT NULL, since REAL NOT NULL,
                PRIMARY KEY(campaign, step));
            CREATE TABLE IF NOT EXISTS review_recoveries(job TEXT PRIMARY KEY, state TEXT NOT NULL,
                authorized REAL NOT NULL, claimed REAL, failure TEXT, event_id TEXT);
            CREATE TABLE IF NOT EXISTS launch_workflows(
                id TEXT PRIMARY KEY, definition TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
                body TEXT NOT NULL, campaign TEXT NOT NULL UNIQUE, channel TEXT NOT NULL, thread TEXT NOT NULL,
                create_request TEXT NOT NULL UNIQUE, start_request TEXT NOT NULL UNIQUE,
                state TEXT NOT NULL, created REAL NOT NULL, deadline REAL NOT NULL, diagnostic TEXT,
                notice_phase TEXT, notice_claimed REAL, notice_attempts INTEGER NOT NULL DEFAULT 0,
                notice_event TEXT, announcement_event TEXT, completion_event TEXT, delivery_error TEXT);
        """)
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(definitions)")}
        if "inference_mode" not in columns:
            # Never reinterpret an approval made before shared inference was introduced.
            self.db.execute("ALTER TABLE definitions ADD COLUMN inference_mode TEXT NOT NULL DEFAULT 'exclusive'")
            self.db.commit()
        job_columns = {row[1] for row in self.db.execute("PRAGMA table_info(review_jobs)")}
        if "failure_diagnostic" not in job_columns:
            self.db.execute("ALTER TABLE review_jobs ADD COLUMN failure_diagnostic TEXT")
            self.db.commit()
        if "proof_event" not in job_columns:
            # The signed message accepted as a job's proof. Unique: one event proves one job, once.
            self.db.execute("ALTER TABLE review_jobs ADD COLUMN proof_event TEXT")
            self.db.commit()
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS review_jobs_proof_event ON review_jobs(proof_event) "
                        "WHERE proof_event IS NOT NULL")
        self.db.commit()
        recovery_columns = {row[1] for row in self.db.execute("PRAGMA table_info(review_recoveries)")}
        if "event_id" not in recovery_columns:
            self.db.execute("ALTER TABLE review_recoveries ADD COLUMN event_id TEXT")
            self.db.commit()

    def definition(self, name):
        row = self.db.execute("SELECT * FROM definitions WHERE name=?", (identifier(name),)).fetchone()
        if row is None:
            raise Refused("definition is not owner-approved")
        return json.loads(row["body"]), row["sha"]

    def campaign(self, cid):
        row = self.db.execute("SELECT * FROM campaigns WHERE id=?", (identifier(cid),)).fetchone()
        if row is None:
            raise Refused("campaign is not registered with this broker")
        return dict(row)

    def save(self):
        if not getattr(self, "deferred", False):
            self.db.commit()

    @contextlib.contextmanager
    def one_transaction(self):
        """Several steps that each save, committed together or rolled back together."""
        self.deferred = True
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()
        finally:
            self.deferred = False

    def inference_mode(self, name):
        self.definition(name)
        return self.db.execute("SELECT inference_mode FROM definitions WHERE name=?", (name,)).fetchone()[0]


READS = {"status", "log", "ledger", "package", "escalations", "lease"}
READ_PATHS = {"log": "control-log"}
# The client's refusal when it can't fetch a token. The request that needed it was not sent.
SIGN_IN_AWAY = "SquadOps's sign-in server unreadable; the request was not sent"
OPERATIONS = {"create", "start", "pause", "resume", "abort", "materialize", "lease-take", "lease-give"}
GATES = {"plan", "increment"}
# The states in which SquadOps itself doesn't keep the engine for a counted Campaign (its QUIESCENT_CAMPAIGN_STATES).
AT_REST = {"draft", "paused", "escalated", "completed"}
ROLES = {"mother", "ripley", "dallas", "parker", "brett", "ash", "lambert", "owner", "watcher"}


class Broker:
    def __init__(self, store, api, policy, verify_event, window=None):
        self.store, self.api, self.policy, self.verify_event = store, api, policy, verify_event
        self.window = window
        self.heard = None  # what to do once the caller has confirmed that it read the answer

    def handle(self, caller, request):
        if caller not in ROLES:
            raise Refused("caller is not admitted")
        exact(request, {"command", "args"}, {"request_id", "decision_event", "review_event"})
        command, args = request["command"], request["args"]
        if not isinstance(args, dict):
            raise Refused("args must be an object")
        from .proposals import COMMANDS as PROPOSAL_COMMANDS, Proposals
        if command in PROPOSAL_COMMANDS:
            return Proposals(self).handle(caller, command, args, request)
        from .decision_cards import COMMANDS as CARD_COMMANDS, DecisionCards
        if command in CARD_COMMANDS:
            return DecisionCards(self).handle(caller, command, args, request)
        from .launch import COMMANDS as LAUNCH_COMMANDS, Launches
        if command in LAUNCH_COMMANDS:
            return Launches(self).handle(caller, command, args, request)
        from .deploys import COMMANDS as DEPLOY_COMMANDS, Deploys
        if command in DEPLOY_COMMANDS:
            return Deploys(self).handle(caller, command, args, request)
        from .evidence import COMMANDS, Evidence
        if command in COMMANDS:
            return Evidence(self).handle(command, args)
        from .automation import COMMANDS as AUTOMATION_COMMANDS, Automation
        if command in AUTOMATION_COMMANDS:
            return Automation(self).handle(caller, command, args, request)
        from .refusals import COMMANDS as REFUSAL_COMMANDS, RefusalTests
        if command in REFUSAL_COMMANDS:
            return RefusalTests(self).handle(caller, command, args, request)
        if command == "tracked":
            exact(args, set())
            return [dict(row) for row in self.store.db.execute("SELECT * FROM campaigns ORDER BY id")]
        if command == "approval":
            # Read-only: an approved definition's digest, SquadOps's check of it, and its creation.
            exact(args, {"definition"})
            return self.definition_check(identifier(args["definition"]))
        if command == "source":
            # Read-only: one text file of a product, from SquadOps' managed clone at its integrated
            # commit, the tree the next campaign starts from. Dallas couldn't check the code a draft
            # assumed (2026-11-03).
            if caller not in {"mother", "ripley", "dallas", "owner"}:
                raise Refused("reading a product's source belongs to the crew's drafting roles or the owner")
            exact(args, {"project", "path"})
            from .drafting import product_file
            return product_file(self, args["project"], args["path"])
        if command == "squadops-deploy":
            # Read-only: which SquadOps revision the squad's agents run (#54). On 2026-11-02 Ripley
            # held a card until the owner confirmed squad-ops #2859 was live; no crew role could see it.
            exact(args, set())
            agents = [a for a in (self.api.agents() or []) if isinstance(a, dict)]
            revisions = sorted({str(a.get("revision")) for a in agents if a.get("revision")})
            return {"agents": [{k: a.get(k) for k in ("agent_id", "revision", "deployed_revision",
                                                      "revision_matches_deploy")} for a in agents],
                    "revision": revisions[0] if len(revisions) == 1 else None,
                    "all_match_deploy": bool(agents) and all(a.get("revision_matches_deploy") is True for a in agents),
                    "covers": "the squad agents' images; a runtime-API-only change isn't visible here"}
        if command == "squadops-ready":
            # Read-only: what an exercise's opening checks ask of the box before a campaign starts. No
            # role could see whether a squad agent takes tasks (#102, row 5). What SquadOps doesn't say
            # reads as null here and never as ready.
            exact(args, set())
            agents = [a for a in (self.api.agents() or []) if isinstance(a, dict)]
            # Both of its words on an agent. The stored status is only put right by a sweep, which runs after a
            # restart's first wait; the lifecycle state is what the agent's last heartbeat said, or UNKNOWN once that
            # is old. The two can contradict each other, because SquadOps writes them apart. These two states are the
            # ones that its own table (lifecycle_status.py) calls online: any other, a new one included, is not.
            away = [{k: a.get(k) for k in ("agent_id", "runtime_status", "lifecycle_state")} for a in agents
                    if a.get("runtime_status") != "online" or a.get("lifecycle_state") not in ("READY", "WORKING")]
            told = self.api.host()
            told = told if isinstance(told, dict) else {}
            host, box, engines = told.get("host") or {}, told.get("box") or {}, told.get("engines")
            unread = engines is None or any(e.get("loaded") is None for e in engines)
            loaded = None if unread else [{"engine": e.get("engine"), "model": m} for e in engines for m in e["loaded"]]
            model = self.policy.get("shared_model", "qwen3.8-27b-tf-nvfp4")
            lease = box.get("lease") or {}
            return {"agents": len(agents), "agents_not_online": away, "every_agent_online": bool(agents) and not away,
                    "models_loaded": loaded, "engine_loaded": loaded == [{"engine": "tensorfold", "model": model}],
                    "box_quiet": box.get("quiet"), "box_held_by": lease.get("holder"), "box_held_until": lease.get("expires_at"),
                    "load_one_minute": host.get("load_one_minute"),
                    "gpu_utilization_percent": host.get("gpu_utilization_percent"),
                    "covers": "this moment only. An agent that never reported to SquadOps isn't listed, so check the count. "
                              "A lease stays listed after its end. box_quiet says which models are loaded, not whether "
                              "the box is idle: read the load and the GPU for that"}
        if command == "heavy-work":
            # Read-only: may a long test run or a build begin on the box now (#126)?
            exact(args, set())
            return self.heavy_work()
        if command == "goals":
            # Read-only: the product's current goals from SquadOps, with the commit they were read at.
            if caller not in {"mother", "ripley", "dallas", "owner"}:
                raise Refused("reading a product's goals belongs to the crew's drafting roles or the owner")
            exact(args, {"project"})
            from .drafting import goals
            return goals(self, args["project"])
        if command == "draft":
            # Read-only: builds and validates a campaign from a plain-language goal; stores nothing.
            if caller not in {"mother", "ripley", "owner"}:
                raise Refused("drafting a campaign belongs to Mother, Ripley or the owner")
            from .drafting import draft
            return draft(self, args)
        if command == "shared-ready":
            exact(args, set())
            return {"contract": 1, "new_approvals_default": "shared", "legacy_approvals": "exclusive"}
        if command == "restore-shared":
            if caller != "owner" or self.window is None:
                raise Refused("restoring shared inference belongs to the owner")
            exact(args, {"campaign"})
            self.store.campaign(args["campaign"])
            for row in self.store.db.execute("SELECT id FROM campaigns"):
                status = self.read("status", {"campaign": row["id"]})
                if status["state"] != "completed":
                    raise Refused("a registered campaign is still open; wait for completion")
            host = self.api.host()
            if host.get("box", {}).get("quiet") is not True:
                raise Refused("the runtime box is not verified quiet")
            lease = host["box"].get("lease")
            if lease and lease.get("holder") == "supervisor":
                raise Refused("an operator still holds the runtime box lease")
            expected = self.policy.get("shared_model", "qwen3.8-27b-tf-nvfp4")
            engines = host.get("engines", [])
            if len(engines) != 1 or engines[0].get("engine") != "tensorfold" or engines[0].get("loaded") != [expected]:
                raise Refused("shared use requires only TensorFold with the crew's pinned model")
            self.window.restore_shared()
            return {"window": "shared", "model": expected}
        if command == "open-window":
            if caller not in {"mother", "watcher"} or self.window is None:
                raise Refused("window coordination is unavailable to this caller")
            exact(args, {"campaign"})
            cid = identifier(args["campaign"])
            self.store.campaign(cid)
            campaign = self.api("read", "GET", f"/api/v1/campaigns/{cid}", None)
            if campaign["state"] != "awaiting_ruling":
                raise Refused("local inference window requires an open increment gate")
            record = self.store.campaign(cid)
            if self.store.inference_mode(record["definition"]) == "shared":
                return {"window": "shared", "lease_required_for_inference": False}
            lease = self.api("read", "GET", f"/api/v1/campaigns/{cid}/lease", None)
            if not lease or not lease.get("supervisor_holds"):
                import uuid
                self.api("control", "POST", f"/api/v1/campaigns/{cid}/lease", {
                    "reason": "crew evidence window at the open increment gate", "idempotency_key": str(uuid.uuid4()),
                    "expires_in_s": min(campaign["policy"]["lease_expiry_s"], 600),
                })
                lease = self.api("read", "GET", f"/api/v1/campaigns/{cid}/lease", None)
            if not lease or not lease.get("supervisor_holds") or lease.get("held_by") != self.policy["control_principal"]:
                raise Refused("the broker does not hold a live box lease")
            self.window.open(lease["expires_at"])
            return {"window": "open", "lease": lease}
        if command == "analysis":
            if caller != "ripley":
                raise Refused("closing analysis belongs to Ripley")
            exact(args, {"campaign", "analysis", "evidence"})
            self.store.campaign(args["campaign"])
            if not isinstance(args["analysis"], str) or not args["analysis"].strip() or not isinstance(args["evidence"], list):
                raise Refused("analysis needs text and evidence references")
            self.verify_event(request.get("decision_event"), "ripley", "campaign-analysis", args)
            current = self.read("status", {"campaign": args["campaign"]})
            if current["state"] != "completed":
                raise Refused("closing analysis requires a closed campaign")
            body = {**args, "decision_event": request["decision_event"]["id"]}
            self.store.db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?)", (args["campaign"], canonical(body)))
            self.store.save()
            return {"stored_for_buzz_report": True, "sha256": digest(body)}
        from .closing import COMMANDS as CLOSING_COMMANDS, Closing
        if command in CLOSING_COMMANDS:
            return Closing(self).handle(args)
        if command in READS or command == "packet":
            return self.read(command, args)
        if command == "approve-definition":
            if caller != "owner":
                self.verify_event(request.get("decision_event"), "owner", "campaign-definition", args)
            return self.approve(args)
        if command in OPERATIONS:
            if caller != "mother":
                raise Refused("campaign operations belong to Mother")
        elif command in GATES:
            if caller != "ripley":
                raise Refused("gate decisions belong to Ripley")
        else:
            raise Refused("unknown command; no raw API or CLI pass-through exists")
        rid = identifier(request.get("request_id"))
        fingerprint = digest({"caller": caller, "command": command, "args": args})
        old = self.store.db.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()
        if old:
            if old["caller"] != caller or old["hash"] != fingerprint:
                raise Refused("request id already binds different content")
            if old["state"] == "done":
                return {"replayed": True, "result": json.loads(old["result"])}
            raise Refused("previous attempt is unresolved; inspect SquadOps before any further action")
        if command in GATES:
            expected = {"command": command, "args": args, "request_id": rid}
            job = self.proven(request.get("decision_event"), "ripley", "decision")
            if not job and self.bound(request.get("decision_event")):
                raise Refused("the decision proof binds a different ruling")
            if job:
                self.live(job["campaign"])
                # An automated ruling: Ripley signed its English rendering, and the broker holds the
                # result and the gate binding. The request must be exactly what they derive.
                from .review import decision_request
                if job["campaign"] != args.get("campaign") or decision_request(
                        job["campaign"], json.loads(job["payload"]), json.loads(job["result"])) != expected:
                    raise Refused("the decision proof binds a different ruling")
            else:
                # The manual path: Ripley's own signed message carrying the decision line.
                self.verify_event(request.get("decision_event"), "ripley", "campaign-decision", expected)
        # Construct and validate before reserving an action. A validation refusal has no side effect.
        principal, method, path, body, after = self.operation(command, args, rid, request)
        if command == "start":
            Automation(self).arm(args["campaign"])
        if command == "resume":
            control = self.store.db.execute("SELECT state FROM automation WHERE campaign=?", (args["campaign"],)).fetchone()
            if control and control[0] != "active":
                raise Refused("bounded automation is parked or expired; no automatic override")
            # SquadOps takes the supervisor's resume whenever the row that began the pause is the
            # supervisor's, even with the owner's pause on top of it (measured on 2026-12-24). So the
            # broker reads whose pause it is itself, before anything is sent.
            from .automation import own_pause
            if not own_pause(self, args["campaign"], self.read("log", {"campaign": args["campaign"]})):
                raise Refused("only Mother's own pause, inside its fifteen minutes, is hers to resume; "
                              "any other is the owner's to lift")
        if command == "start" and self.window is not None:
            record = self.store.campaign(args["campaign"])
            if self.store.inference_mode(record["definition"]) == "shared":
                self.window.check_shared()
        lease = None
        if self.window is not None and command in GATES:
            # Read before the receipt: with SquadOps away here nothing was sent, and the ruling can be sent later.
            lease = self.api("read", "GET", f"/api/v1/campaigns/{args['campaign']}/lease", None)
            if lease and lease.get("supervisor_holds") and lease.get("held_by") != self.policy["control_principal"]:
                raise Refused("another actor holds the box lease")
        self.store.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",
                             (rid, caller, fingerprint, "pending", None, time.time(),))
        if command == "create":
            # One owner approval buys one campaign, including an ambiguous creation attempt.
            self.store.db.execute("INSERT INTO launches VALUES(?,?,?)",
                                  (args["definition"], rid, body["campaign_id"]))
        self.store.save()
        try:
            record = self.store.campaign(args["campaign"]) if command != "create" else None
            exclusive = record and self.store.inference_mode(record["definition"]) == "exclusive"
            if self.window is not None and exclusive and (command == "start" or command in GATES or command == "lease-give"):
                self.window.close()
            if lease and lease.get("supervisor_holds"):
                self.api("control", "POST", f"/api/v1/campaigns/{args['campaign']}/lease/release", {
                    "reason": "gate submission; exclusive local harnesses quiesced where required",
                    "idempotency_key": rid + "-lease-release",
                })
            result = self.api(principal, method, path, body)
            if after:
                after(result)
            self.store.db.execute("UPDATE receipts SET state='done', result=? WHERE id=?",
                                  (canonical(result), rid))
            self.store.save()
            return {"replayed": False, "result": result}
        except Exception as error:
            # A transport failure may follow a committed action. Never repeat an ambiguous write. A request
            # that found no sign-in server was never sent, so a ruling keeps no receipt of it.
            if command in GATES and str(error) == SIGN_IN_AWAY:
                self.store.db.execute("DELETE FROM receipts WHERE id=? AND state='pending'", (rid,))
            self.store.save()
            raise

    def approve(self, args):
        name, definition, inference_mode = self.check_definition(args)
        stored = {**args, "definition": definition}
        sha = digest(definition)
        previous = self.store.db.execute("SELECT body FROM definitions WHERE name=?", (name,)).fetchone()
        if previous and previous["body"] != canonical(stored):
            raise Refused("approved definitions are immutable; approve a new name")
        if not previous:
            # Put to SquadOps's own check before the approval is stored, and kept with it. An approval
            # that is only repeated asks nothing again, and its record stays as it was.
            check = self.squadops_check(name, definition)
            self.store.db.execute("INSERT INTO definitions(name,body,sha,inference_mode) VALUES(?,?,?,?)",
                                  (name, canonical(stored), sha, inference_mode))
            self.store.db.execute("INSERT INTO definition_checks VALUES(?,?)", (name, canonical(check)))
            self.store.save()
        return {"name": name, "sha256": sha, "approved": True, "squadops_check": self.definition_check(name)["squadops_check"]}

    def creation(self, name, definition, sha, cid, reason, rid):
        """The request that creates a campaign from an approved definition."""
        body = {k: v for k, v in definition.items() if k != "crew"}
        body.update(campaign_id=cid, reason=reason, idempotency_key=rid,
                    definition={"path": "buzz-approved:" + name, "sha256": sha})
        return body

    def squadops_check(self, name, definition):
        """What SquadOps answers to the creation this definition would send, with nothing stored
        (squad-ops #3549). Returns the record to keep with the approval.

        A definition that SquadOps would refuse, or that it reads as something other than what is
        written, is refused here, before the owner's approval is spent on it. A SquadOps that has no
        such check yet answers 405, and the approval goes on as it did before.
        """
        from .launch import as_approved
        sha = digest(definition)
        body = self.creation(name, definition, sha, "cmp_" + hashlib.sha256(("check:" + sha).encode()).hexdigest()[:24],
                             "A check of the definition before its approval. Nothing is stored.", "check-" + sha[:32])
        try:
            read = self.api("control", "POST", "/api/v1/campaigns/validate", body)
        except RefusedBySquadOps as error:
            if error.status == 405:  # 2.10.0's answer. A 404 isn't one that any version gives here.
                return {"checked": False, "why": "this SquadOps has no check of a definition", "at": time.time()}
            if error.status == 422 and error.said:
                raise Refused("SquadOps would refuse this definition: " + error.said["message"]) from None
            raise Refused(f"SquadOps refused the check of this definition (HTTP {error.status})") from None
        except Refused:
            # No token, no answer, or one that can't be read. The check stores nothing, so it can be asked again.
            raise Refused("SquadOps gave no usable answer to the check of this definition; "
                          "nothing is stored, and the request can be repeated") from None
        if (not isinstance(read, dict) or read.get("project_id") != definition["project_id"] or
                not as_approved(definition["objective"], read.get("objective")) or
                not as_approved(definition["policy"], read.get("policy"))):
            raise Refused("SquadOps reads this definition as something other than what is written")
        return {"checked": True, "reading_sha256": reading(read), "at": time.time()}

    def definition_check(self, name):
        """The record for exercise A's reading 5: whether SquadOps checked the definition before it
        was approved, and whether the creation then answered what the check had read."""
        _, sha = self.store.definition(name)
        row = self.store.db.execute("SELECT body FROM definition_checks WHERE name=?", (name,)).fetchone()
        # An approval older than the check has no record of one.
        check = json.loads(row["body"]) if row else {"checked": False, "why": "approved before the broker asked for one"}
        return {"name": name, "sha256": sha, "squadops_check": {k: v for k, v in check.items() if k != "creation"},
                "creation": check.get("creation")}

    def created_as_checked(self, name, campaign):
        """Record, once, whether the campaign SquadOps created is the one its check had read."""
        row = self.store.db.execute("SELECT body FROM definition_checks WHERE name=?", (name,)).fetchone()
        check = json.loads(row["body"]) if row else None
        if not check or "creation" in check:
            return
        check["creation"] = {"campaign": campaign.get("campaign_id"),
                             "same_as_checked": reading(campaign) == check["reading_sha256"] if check["checked"] else None}
        self.store.db.execute("UPDATE definition_checks SET body=? WHERE name=?", (canonical(check), name))

    def check_definition(self, args, allowance=None):
        """Everything approve() requires of a definition, storing nothing. The draft step runs it with
        the allowance it proposes; approval runs it against the stored allowance."""
        exact(args, {"name", "definition", "channel", "thread"})
        name = identifier(args["name"])
        identifier(args["channel"])
        identifier(args["thread"])
        definition = args["definition"]
        exact(definition, {"project_id", "objective", "policy"}, {"scenario_suite", "crew"})
        identifier(definition["project_id"])
        objective, policy = definition["objective"], definition["policy"]
        if not isinstance(objective, dict) or not isinstance(policy, dict):
            raise Refused("definition must carry objective and policy")
        if not objective.get("allowed_scope") or not objective.get("target_accepted_increments"):
            raise Refused("objective needs explicit scope and increment target")
        for field in ("max_cycles", "max_elapsed_s", "budget_tokens"):
            if type(policy.get(field)) is not int or policy[field] < 1:
                raise Refused(f"policy.{field} needs a positive bound")
        crew = definition.get("crew", {})
        exact(crew, set(), {"require_dallas", "paid_dispatches", "inference_mode", "automation"})
        inference_mode = crew.get("inference_mode", "shared")
        if inference_mode not in {"shared", "exclusive"}:
            raise Refused("inference_mode must be shared or exclusive")
        if type(crew.get("require_dallas", True)) is not bool:
            raise Refused("require_dallas must be boolean")
        if "automation" in crew:
            from .automation import Automation
            Automation(self).validate_spec(crew["automation"], crew, allowance)
        elif crew.get("paid_dispatches", 0) != 0:
            raise Refused("automatic paid dispatch is not commissioned")
        return name, definition, inference_mode

    def heavy_work(self):
        """Whether a counted Campaign has the box to itself. SquadOps keeps its engine for such a Campaign
        and says that this keeps no test run or build off the box: that half is ours. Every Campaign
        SquadOps knows is read, not only the crew's own. Whatever can't be read refuses the whole answer."""
        counted, most = [], 100
        projects = self.api("read", "GET", "/api/v1/projects", None)
        if not isinstance(projects, list) or not projects:
            raise Refused("SquadOps's projects are unreadable, so no heavy work begins")
        for project in projects:
            for offset in range(0, 20 * most, most):
                page = self.api("read", "GET", "/api/v1/campaigns", None, query={
                    "project_id": project["project_id"], "limit": str(most), "offset": str(offset)})
                if not isinstance(page, list):
                    raise Refused("SquadOps's campaigns are unreadable, so no heavy work begins")
                counted += [{"campaign": c["campaign_id"], "state": c["state"]} for c in page
                            if c["policy"].get("engine_reserved", False) is not False and c["state"] not in AT_REST]
                if len(page) < most:
                    break
            else:
                raise Refused("a project has too many campaigns to read, so no heavy work begins")
        return {"may_begin": not counted, "counted_campaigns": counted}

    def read(self, command, args):
        exact(args, {"campaign"})
        cid = identifier(args["campaign"])
        base = f"/api/v1/campaigns/{cid}"
        if command == "packet":
            result = {"campaign": self.api("read", "GET", base, None)}
            for part in ("ledger", "escalations", "log"):
                result[part] = self.api("read", "GET", f"{base}/{READ_PATHS.get(part, part)}", None)
            row = self.store.db.execute("SELECT body FROM analyses WHERE campaign=?", (cid,)).fetchone()
            result["analysis"] = json.loads(row["body"]) if row else None
            try:
                item = self.store.campaign(cid)
                definition, _ = self.store.definition(item["definition"])
                result["crew_policy"] = definition["definition"].get("crew", {})
                result["crew_policy"] = {**result["crew_policy"], "inference_mode": self.store.inference_mode(item["definition"])}
            except Refused:
                result["crew_policy"] = {"paid_dispatches": 0}
            from .automation import OWN_PAUSE_SLACK_S, Automation, own_pause
            if self.store.db.execute("SELECT 1 FROM automation WHERE campaign=?", (cid,)).fetchone():
                result["automation"] = Automation(self).status(cid)
            # Mother's own pause, so that the watcher doesn't call the owner yet. This is no authority to
            # resume: it holds for two minutes longer where the reviews run.
            result["own_pause"] = (result["campaign"].get("state") == "paused"
                                   and own_pause(self, cid, result["log"], slack=OWN_PAUSE_SLACK_S))
            return result
        return self.api("read", "GET", base + ("" if command == "status" else f"/{READ_PATHS.get(command, command)}"), None)

    def bound(self, event):
        """Whether this event is any job's accepted proof. A bound event is judged only as a bound
        proof: never by the manual record-line path, even with a field added to the event dict."""
        return (isinstance(event, dict) and isinstance(event.get("id"), str) and
                self.store.db.execute("SELECT 1 FROM review_jobs WHERE proof_event=?", (event["id"],)).fetchone() is not None)

    def live(self, campaign):
        """A bound proof counts only while the campaign's review automation is active and in time:
        never for a parked, expired or closed campaign, so a hold can't be bypassed later."""
        control = self.store.db.execute("SELECT state,deadline FROM automation WHERE campaign=?", (campaign,)).fetchone()
        if not control or control["state"] != "active" or time.time() >= control["deadline"]:
            raise Refused("the campaign's review authorization is not active")

    def proven(self, event, role, kind):
        """The review job whose accepted proof is exactly this event, or None. The binding exists only
        in the broker's database, so a caller can't fabricate it: at most it can present a proof the
        broker already accepted, which still has to match the request."""
        if not isinstance(event, dict) or not isinstance(event.get("id"), str):
            return None
        row = self.store.db.execute("SELECT * FROM review_jobs WHERE proof_event=? AND role=? AND kind=?",
                                    (event["id"], role, kind)).fetchone()
        return row if row and json.loads(row["proof"]) == event else None

    def operation(self, command, args, rid, request):
        if command == "create":
            exact(args, {"definition", "reason"})
            approved, sha = self.store.definition(args["definition"])
            workflow = self.store.db.execute("SELECT state,create_request,deadline FROM launch_workflows WHERE definition=?",
                                             (args["definition"],)).fetchone()
            if workflow and (workflow["state"] != "creating" or workflow["create_request"] != rid or time.time() >= workflow["deadline"]):
                raise Refused("definition belongs to a durable launch; inspect launch-status")
            if self.store.db.execute("SELECT 1 FROM launches WHERE definition=?", (args["definition"],)).fetchone():
                raise Refused("definition already reserved for one campaign; a new campaign needs fresh owner approval")
            spec = approved["definition"]
            cid = "cmp_" + hashlib.sha256(rid.encode()).hexdigest()[:24]
            body = self.creation(args["definition"], spec, sha, cid, args["reason"], rid)

            def remember(result):
                actual = result["campaign"]["campaign_id"]
                if actual != cid:
                    raise Refused("API returned an unexpected campaign identity")
                self.store.db.execute("INSERT OR IGNORE INTO campaigns VALUES(?,?,?,?,?)",
                                      (cid, args["definition"], approved["channel"], approved["thread"], "mother"))
                self.created_as_checked(args["definition"], result["campaign"])
            return "control", "POST", "/api/v1/campaigns", body, remember
        cid = identifier(args.get("campaign"))
        record = self.store.campaign(cid)
        if command == "start":
            workflow = self.store.db.execute("SELECT state,start_request,deadline FROM launch_workflows WHERE campaign=?", (cid,)).fetchone()
            if workflow and (workflow["state"] != "starting" or workflow["start_request"] != rid or time.time() >= workflow["deadline"]):
                raise Refused("campaign belongs to a durable launch; inspect launch-status")
        approved, _ = self.store.definition(record["definition"])
        campaign = self.api("read", "GET", f"/api/v1/campaigns/{cid}", None)
        if command in GATES:
            return self.gate(command, args, rid, request, campaign, approved)
        required = {"campaign", "reason"}
        if command == "lease-take":
            required.add("expires_in_s")
        exact(args, required)
        body = {"reason": args["reason"], "idempotency_key": rid, "expected_state": campaign["state"]}
        if not isinstance(args["reason"], str) or not args["reason"].strip():
            raise Refused("reason is required")
        if command == "resume":
            # The API also enforces this against the durable control log. Never send an action.
            if campaign["state"] != "paused":
                raise Refused("only the supervisor's own pause may be resumed")
        suffix = {"materialize": "package", "lease-take": "lease", "lease-give": "lease/release"}.get(command, command)
        if command == "lease-take":
            if type(args["expires_in_s"]) is not int or args["expires_in_s"] < 1:
                raise Refused("lease duration must be a positive integer")
            body["expires_in_s"] = args["expires_in_s"]
        if command == "materialize":
            body = None
        return "control", "POST", f"/api/v1/campaigns/{cid}/{suffix}", body, None

    def gate(self, command, args, rid, request, campaign, approved):
        required = {"campaign", "cycle", "run", "decision", "notes"}
        if command == "increment":
            required.add("binding")
        exact(args, required, {"classification", "classification_rationale"})
        for key in ("cycle", "run"):
            identifier(args[key])
        if args["decision"] not in {"approved", "approved_with_refinements", "rejected", "returned_for_revision"}:
            raise Refused("unsupported gate decision")
        if not isinstance(args["notes"], str) or not args["notes"].strip():
            raise Refused("a gate decision needs substantive notes")
        if command == "increment":
            exact(args["binding"], {"proposal_id", "version", "content_hash", "baseline_tree"})
            identifier(args["binding"]["proposal_id"])
            if type(args["binding"]["version"]) is not int or args["binding"]["version"] < 1:
                raise Refused("proposal binding requires a positive version")
            if not all(isinstance(args["binding"][key], str) and args["binding"][key]
                       for key in ("content_hash", "baseline_tree")):
                raise Refused("proposal binding requires content and baseline identities")
        project = identifier(campaign["project_id"])
        base = f"/api/v1/projects/{project}/cycles/{args['cycle']}"
        cycle = self.api("read", "GET", base, None)
        if cycle.get("campaign_id") != args["campaign"]:
            raise Refused("cycle is not part of the named campaign")
        run = self.api("read", "GET", f"{base}/runs/{args['run']}", None)
        if run.get("cycle_id") != args["cycle"]:
            raise Refused("run is not part of the named cycle")
        if command == "increment" and args["decision"] == "returned_for_revision":
            from .review_policy import POLICY_REFUSAL, proposal_revisions
            if not proposal_revisions(campaign, cycle, approved["definition"]["policy"])["available"]:
                raise Refused(POLICY_REFUSAL)
        gate_name = "progress_increment_ruling" if command == "increment" else "progress_plan_review"
        if any(g.get("gate_name") == gate_name for g in run.get("gate_decisions", [])):
            raise Refused("gate already has a decision")
        if command == "increment" and args["decision"] in {"approved", "approved_with_refinements"}:
            from .review_policy import GAPS_REFUSAL, declared_gaps
            if declared_gaps(campaign, args["cycle"], args["run"], args["binding"]):
                raise Refused(GAPS_REFUSAL)
        if approved["definition"].get("crew", {}).get("require_dallas", True):
            review = self.proven(request.get("review_event"), "dallas", "review")
            if not review and self.bound(request.get("review_event")):
                raise Refused("the review proof binds a different ruling, or is blocking")
            if review:
                self.live(review["campaign"])
                # Dallas's job was bound, when it was queued, to the exact ruling it reviews, and to
                # the decision job that produced it.
                payload = json.loads(review["payload"])
                reviewed = payload["packet"]["decision_request"]
                parent = self.store.db.execute("SELECT proof_event FROM review_jobs WHERE id=?", (payload.get("parent"),)).fetchone()
                if (review["campaign"] != args["campaign"] or json.loads(review["result"]).get("blocking") is not False
                        or digest({"command": reviewed["command"], "args": reviewed["args"]}) != digest({"command": command, "args": args})
                        or not parent or parent[0] != (request.get("decision_event") or {}).get("id")):
                    raise Refused("the review proof binds a different ruling, or is blocking")
            else:
                self.verify_event(request.get("review_event"), "dallas", "campaign-review",
                                  {"campaign": args["campaign"], "cycle": args["cycle"], "run": args["run"],
                                   "decision_sha256": digest({"command": command, "args": args}), "blocking": False})
        body = {"decision": args["decision"], "notes": args["notes"], "decided_by_kind": "agent"}
        sources = ["Decision event: " + str(request["decision_event"].get("id", "test-fixture"))]
        if request.get("review_event"):
            sources.append("Review event: " + str(request["review_event"].get("id", "test-fixture")))
        body["notes"] += "\n\n" + "\n".join(sources)
        if command == "increment":
            body.update(binding=args["binding"], idempotency_key=rid)
            for key in ("classification", "classification_rationale"):
                if key in args:
                    body[key] = args[key]
        return "review", "POST", f"{base}/runs/{args['run']}/gates/{gate_name}", body, None
