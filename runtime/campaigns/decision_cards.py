"""Decision cards: the owner answers a campaign's escalation from Buzz (plain-language campaigns, phase 3).

When Ripley's ruling at an increment gate is needs_owner, the automation parks the campaign and
stores a decision card. Mother's deterministic controller posts the card in the campaign's thread,
mentioning the owner, and the broker verifies the posted card says exactly the stored one. The
owner's signed reply to that card is the decision:
- "approve": the campaign is resumed from the supervisor's own pause, the proposal at the gate is
  ruled approved as the owner's decision (decided_by_kind "human"), with Ripley's notes as the build
  guidance and the provenance as their last line, accepting each coverage gap that the card lists,
  and the automation is re-activated;
- "abort": the campaign is aborted with the owner's reason.

As with approval by reply, only a reply to the card's own event counts: Mother holds her own Buzz
key, so a reply tagged only to the thread can't say which card the owner read. Each step is
idempotent and recorded, so a retry after a failure part-way continues rather than repeats.
SquadOps order (its answer of 2026-11-01): resume first, then rule, then re-activate.
"""
import json
import re
import time

from .core import Refused, canonical, digest, exact, identifier
from .review_policy import BINDING, declared_gaps

COMMANDS = {"decision-cards", "decision-card-claim", "decision-card-posted", "decision-answer"}
CARD_ATTEMPTS = 3
CARD_LEASE_S = 180
ANSWERS = {"approve", "abort"}
# How long a card waits for the descriptions of a proposal's gaps, if SquadOps doesn't give them. Then it is
# posted without an approve, so that the owner isn't left without any card.
GAPS_WAIT_S = 600
GAP_SHOWN = 400  # characters of one gap's description on a card


def answer_of(text):
    """A bare go-word means approve; abort, stop or cancel means abort."""
    from .proposals import GO_WORDS, STOP_WORDS, bare
    word = bare(text)
    return "approve" if word in GO_WORDS else "abort" if word in STOP_WORDS else None


def card_view(notes):
    """Ripley's view as the card shows it: one line, at most 600 characters. The owner approves
    exactly this, and exactly this becomes the build guidance; nothing past it is sent."""
    view = " ".join(str(notes).split())
    return view if len(view) <= 600 else view[:597].rstrip() + "..."


# Crew holds, in plain words. Anything else is shown as the hold's own text.
HOLDS = {"evidence_size_hold": "its evidence was too large for a single review call, so Ripley and Dallas couldn't "
                               "review it",
         "Dallas has blocking findings": "Dallas found a blocking problem with Ripley's ruling",
         "review allowance exhausted": "the campaign's review allowance is used up, so no review can run",
         "required evidence missing": "evidence the review needs is missing",
         "insufficient time for a bounded review": "there isn't enough time left for a review"}


def plain_hold(reason):
    for key, words in HOLDS.items():
        if str(reason).startswith(key):
            return words
    return " ".join(str(reason).split())[:300]


class Unclear(Exception):
    """A change request of the run at the gate says nothing certain about the proposal that is ruled on."""


def of_this_proposal(content, binding, gaps):
    """The change request, if it is the one that the approval binds and describes exactly its gaps. None if it
    says that it is another proposal's. Anything else is Unclear, and none of its words count."""
    import yaml  # as in drafting.entry; safe_load builds plain values only
    try:
        document = yaml.safe_load(content)
    except (yaml.YAMLError, ValueError, RecursionError):
        raise Unclear from None
    own = document.get("content_hash") if isinstance(document, dict) else None
    if not isinstance(own, str) or not own.strip():
        raise Unclear
    if own != binding["content_hash"]:
        return None
    described = document.get("gaps")
    if ({k: document.get(k) for k in BINDING} != binding or not isinstance(described, list)
            or not all(isinstance(gap, dict) and all(isinstance(gap.get(k), str) and gap[k].strip()
                                                     for k in ("id", "requirement", "effect", "why")) for gap in described)
            or sorted(gap["id"] for gap in described) != sorted(gaps)):
        raise Unclear
    return document


def described_gaps(broker, campaign, gate, gaps, binding):
    """What each declared gap leaves unproven and why, for the card: its text by its id, and the change request's
    own id, or None if that isn't certain.

    The words come from one whole change request, whose bytes match the vault's digest and which is the one that
    the approval binds. They are never put together from several. Every change request of the run is looked at,
    and one that can't be read or placed may contradict the others, so it leaves the owner without an approve.

    Also whether to read again: what couldn't be read or verified may be there later. What was read stays."""
    from .evidence import Evidence
    evidence, found, again = Evidence(broker), [], False
    try:
        path = f"/api/v1/projects/{identifier(campaign['project_id'])}/cycles/{identifier(gate['cycle'])}/artifacts"
        listed = [meta["artifact_id"] for meta in evidence.listing(path)
                  if meta.get("run_id") == gate["run"] and meta.get("artifact_type") == "change_request"]
    except Exception:
        return None, None, True
    for aid in listed:
        try:
            content = evidence.content(campaign, aid)["content"]
        except Exception:
            again = True
            continue
        try:
            document = of_this_proposal(content, binding, gaps)
        except Unclear:
            return None, None, False
        if document is not None:
            found.append((aid, document))
    # The same one stored twice says one thing. Two that differ anywhere can't both be what the approval binds.
    if any(document != found[0][1] for _, document in found):
        return None, None, False
    if again or not found:
        return None, None, again
    aid, document = found[0]
    return {gap["id"]: " ".join(f"{gap['effect']} Why: {gap['why']}".split()) for gap in document["gaps"]}, aid, False


def card_text(product, version, view, can_approve, cutoff=None, hold=None, ruling=None, submitted=None, gaps=(), whole=None):
    """gaps: pairs of a gap's id and what it leaves unproven, or None. whole: where the owner reads all of it."""
    from .drafting import et, shown
    from .watch import when
    # A card that offers only abort holds no binding, and so no version to name.
    proposal = f"proposal v{version}" if version else "the proposal"
    if hold is None:
        lines = [f"**{shown(product)}: Ripley needs your decision on {proposal} for the next increment.**",
                 "", f"Her view: {shown(view)}", ""]
        go = "Reply **approve** to this card to go ahead with it (her notes go to the build plan), "
    else:
        lines = [f"**{shown(product)}: {proposal} for the next increment is held at the gate.**", "",
                 f"Why it's held: {shown(plain_hold(hold))}." + (f" The squad submitted it {when(submitted)}."
                                                                  if submitted and when(submitted) else ""), ""]
        if ruling:
            # The crew's own ruling, always shown: approving must never silently override it.
            lines += [f"Ripley's ruling: {ruling.replace('_', ' ')}. Her view: {shown(view)}", ""]
        if ruling == "approved":
            go = "Reply **approve** to this card to go ahead with it, overriding the hold (her notes go to the build plan), "
        elif ruling:
            lines += [f"Approve isn't offered: Ripley's ruling was {ruling.replace('_', ' ')}, and a card never overrides it.", ""]
            go = ""
        else:
            lines += ["No one in the crew has reviewed this proposal. Ask Ripley here for her view first if you want one.", ""]
            go = "Reply **approve** to this card to go ahead with it without a crew review, "
    if gaps is None:
        lines += ["Approve isn't offered: SquadOps doesn't say whether the proposal leaves anything unproven.", ""]
    elif gaps:
        lines += ["The proposal says that its checks can't prove everything. "
                  + ("Approving it accepts each of these gaps:" if can_approve else "It names these gaps:")]
        lines += [f"- **{shown(gap)}:** " + (shown(text if len(text) <= GAP_SHOWN else text[:GAP_SHOWN - 3].rstrip() + "...")
                                             if text else "what it leaves unproven couldn't be read and verified.")
                  for gap, text in gaps] + [""]
        if any(text and len(text) > GAP_SHOWN for _, text in gaps):
            lines += ["Some of that is shortened. Ask Ripley here for the whole text, or read it with `campaignctl artifact --args -` "
                      f"and `{canonical(whole)}`.", ""]
        if not can_approve:
            lines += ["Approve isn't offered: there isn't one complete change request that can be read and says what each gap "
                      "leaves unproven, and nobody can accept a gap without knowing that.", ""]
    if cutoff:
        lines += [f"The campaign stops at its cutoff, {et(cutoff)}, whether or not this is answered.", ""]
    if can_approve:
        lines.append(go + "or **abort** to stop the campaign.")
    else:
        lines.append("Reply **abort** to this card to stop the campaign.")
    lines.append("Anything else goes to Mother as conversation.")
    return "@jladd " + "\n".join(lines)


class DecisionCards:
    def __init__(self, broker, now=None):
        self.b, self.db = broker, broker.store.db
        self.now = time.time() if now is None else now

    def create(self, cid, payload, result):
        """Called when Ripley's ruling is needs_owner. Stores the card; the controller posts it."""
        from .automation import CARD_HOLD
        from .review import ruling_request
        gate = payload.get("gate") or {}
        request, gaps = None, payload["packet"].get("coverage_gaps") or []
        if gate.get("gate") == "progress_increment_ruling":
            try:
                # The owner's ruling, not the crew's: their decision contract doesn't bind it.
                request = ruling_request(cid, payload, {**result, "decision": "approved"})
            except Exception:
                request = None
        campaign = payload["packet"].get("campaign") or {}
        return self.store_card(cid, gate, request, card_view(result["notes"]), campaign, CARD_HOLD, None, gaps=gaps)

    def for_hold(self, cid, reason):
        """Any other crew hold while an increment gate is open: the owner can approve the proposal at
        the gate or abort. On 2026-11-01 an evidence_size_hold at campaign 4's third gate left the
        owner no way to answer from Buzz, and the cutoff aborted it. The binding is read live."""
        from .evidence import Evidence
        gates = [g for g in Evidence(self.b).handle("progress", {"campaign": cid})["gates"]
                 if g.get("gate") == "progress_increment_ruling"]
        if len(gates) != 1:
            return None
        gate = gates[0]
        rows = [r for r in self.b.read("ledger", {"campaign": cid}) or []
                if r.get("cycle_id") == gate["cycle"] and r.get("run_id") == gate["run"] and not r.get("ruling")]
        if len(rows) != 1:
            return None
        binding = {k: rows[0][k] for k in BINDING}
        request = {"command": "increment", "args": {"campaign": cid, "cycle": gate["cycle"], "run": gate["run"],
                                                    "decision": "approved", "binding": binding}}
        # The crew's ruling for this gate, if Ripley has made one (review of #46: a hold card must
        # never let the owner override a ruling they can't see).
        ruling, view, parent = None, "", None
        for job in self.db.execute("SELECT id,payload,result FROM review_jobs WHERE campaign=? AND kind='decision' "
                                   "AND state='done' ORDER BY rowid DESC", (cid,)).fetchall():
            payload = json.loads(job["payload"])
            if {k: (payload.get("gate") or {}).get(k) for k in ("cycle", "run")} == \
                    {"cycle": gate["cycle"], "run": gate["run"]}:
                # The ruling counts only for the exact proposal she saw: the binding in her packet.
                seen = [{k: r.get(k) for k in binding} for r in (payload.get("packet") or {}).get("ledger") or []
                        if r.get("cycle_id") == gate["cycle"] and r.get("run_id") == gate["run"] and not r.get("ruling")]
                if seen == [binding]:
                    result = json.loads(job["result"] or "{}")
                    ruling, view, parent = result.get("decision"), card_view(result.get("notes")), job["id"]
                break
        if parent and str(reason).startswith("Dallas has blocking findings"):
            # His review of exactly this ruling: the review job whose parent is her decision job.
            for job in self.db.execute("SELECT payload,result FROM review_jobs WHERE campaign=? AND kind='review' "
                                       "AND state='done' ORDER BY rowid DESC", (cid,)).fetchall():
                if json.loads(job["payload"]).get("parent") != parent:
                    continue
                found = json.loads(job["result"] or "{}")
                if found.get("blocking"):
                    view = (view + " " if view else "") + "Dallas's view: " + card_view(found.get("notes"))
                break
        submitted = rows[0].get("submitted_at")
        # A reviewed ruling that failed to submit needs its retry, not an override.
        if (ruling and ruling != "approved") or str(reason).startswith(("gate submission failed",
                                                                         "gate submission outcome unresolved")):
            request = None
        campaign = self.b.read("status", {"campaign": cid})
        gaps = []
        if request:
            try:
                gaps = declared_gaps(campaign, gate["cycle"], gate["run"], binding) or []
            except Refused:
                # The owner can't accept what the card can't name, and SquadOps would refuse the approval.
                request, gaps = None, None
        return self.store_card(cid, gate, request, view, campaign, reason, reason, ruling, submitted, gaps)

    def store_card(self, cid, gate, request, view, campaign, park_reason, hold, ruling=None, submitted=None, gaps=()):
        """gaps: the ids that the proposal declares, which the owner's approve accepts, or None when
        they couldn't be read."""
        from .watch import product
        item = self.b.store.campaign(cid)
        cid_row = identifier(cid)
        card = "card_" + digest({"campaign": cid_row, "gate": gate})[:32]
        version = request["args"]["binding"]["version"] if request else gate.get("version")
        control = self.db.execute("SELECT deadline FROM automation WHERE campaign=?", (cid_row,)).fetchone()
        cutoff = control[0] if control else None
        body = {"campaign": cid_row, "gate": gate, "request": request, "view": view, "channel": item["channel"],
                "hold": park_reason, "unreviewed": hold is not None and not ruling, "ruling": ruling}
        words = {"product": product(campaign.get("project_id")) + " campaign", "version": version, "view": view,
                 "cutoff": cutoff, "hold": hold, "ruling": ruling, "submitted": submitted}
        if request and gaps:
            request["args"]["accepted_gaps"] = gaps
            body["unwritten"] = {"words": words, "campaign": {k: campaign.get(k) for k in ("campaign_id", "project_id")}}
            self.write(body)
        else:
            body["content"] = card_text(**words, can_approve=request is not None, gaps=None if gaps is None else ())
        # One card per gate: Ripley's own escalation, or the first hold at it, whichever came first.
        self.db.execute("INSERT OR IGNORE INTO decision_cards(id,campaign,thread,state,body,created) VALUES(?,?,?,?,?,?)",
                        (card, cid_row, item["thread"], "drafted", canonical(body), self.now))
        self.b.store.save()
        return card

    def write(self, body, last=False):
        """Write the card of a proposal that declares gaps. It offers approve only if one whole change request,
        the one that the approval binds, says what each of them leaves unproven. While that may still be
        found out, and this isn't the last try, the card stays unwritten: False."""
        args, about = body["request"]["args"], body["unwritten"]
        said, aid, again = described_gaps(self.b, about["campaign"], body["gate"], args["accepted_gaps"], args["binding"])
        if said is None and again and not last:
            return False
        if said is None:
            body["request"] = None
        body["content"] = card_text(**about["words"], can_approve=said is not None,
                                    gaps=[(gap, said and said[gap]) for gap in args["accepted_gaps"]],
                                    whole={"campaign": body["campaign"], "artifact": aid})
        del body["unwritten"]
        return True

    def handle(self, caller, command, args, request):
        if command == "decision-cards":
            exact(args, set(), {"state"})
            rows = self.db.execute("SELECT id,campaign,thread,state,card_event,posted,outcome,body FROM decision_cards "
                                   "ORDER BY created").fetchall()
            return [{**{k: r[k] for k in ("id", "campaign", "thread", "state", "card_event", "posted", "outcome")},
                     "channel": json.loads(r["body"])["channel"]}
                    for r in rows if "state" not in args or r["state"] == args["state"]]
        if caller != "mother":
            raise Refused("posting decision cards and relaying answers is Mother's controller's")
        if command == "decision-card-claim":
            exact(args, set())
            return self.claim()
        exact(args, {"card"})
        if command == "decision-card-posted":
            return self.posted(args["card"], request.get("decision_event"))
        return self.answer(args["card"], request.get("decision_event"))

    def row(self, card):
        row = self.db.execute("SELECT * FROM decision_cards WHERE id=?", (identifier(card),)).fetchone()
        if row is None:
            raise Refused("no such decision card")
        return row

    def claim(self):
        for row in self.db.execute("SELECT * FROM decision_cards WHERE state='drafted' ORDER BY created").fetchall():
            if row["claimed"] and self.now - row["claimed"] < CARD_LEASE_S:
                continue
            if row["attempts"] >= CARD_ATTEMPTS:
                self.db.execute("UPDATE decision_cards SET state='failed' WHERE id=?", (row["id"],))
                self.b.store.save()
                continue
            body = json.loads(row["body"])
            if "unwritten" in body:
                hold = self.db.execute("SELECT state FROM automation WHERE campaign=?", (row["campaign"],)).fetchone()
                if hold and hold["state"] in {"expired", "closed"}:
                    self.done(row["id"], "stale")  # the campaign ended meanwhile: nothing to ask
                    continue
                if not self.write(body, last=self.now - row["created"] >= GAPS_WAIT_S):
                    continue
                self.db.execute("UPDATE decision_cards SET body=? WHERE id=?", (canonical(body), row["id"]))
            self.db.execute("UPDATE decision_cards SET claimed=?,attempts=attempts+1 WHERE id=?", (self.now, row["id"]))
            self.b.store.save()
            return {"id": row["id"], "phase": "decision", "channel": body["channel"], "thread": row["thread"],
                    "content": body["content"], "mention_owner": True}
        return None

    def posted(self, card, event):
        row = self.row(card)
        body = json.loads(row["body"])
        if row["state"] != "drafted" or "unwritten" in body:
            raise Refused("this decision card is not awaiting publication")
        eid = self.b.verify_event.rendered(event, "mother", body["content"], body["channel"], row["thread"], row["created"])
        try:
            # Posted when the broker recorded it, by its own clock (as for proposal cards).
            self.db.execute("UPDATE decision_cards SET state='posted',card_event=?,posted=? WHERE id=?",
                            (eid, self.now, row["id"]))
        except Exception:
            raise Refused("this card message already belongs to another decision card") from None
        self.b.store.save()
        return {"posted": True, "card_event": eid}

    def answer(self, card, event):
        row = self.row(card)
        if row["state"] in {"approved", "aborted", "stale", "failed"}:
            if (event or {}).get("id") == row["answer_event"]:
                return {"decided": row["state"], "replayed": True}
            raise Refused("this decision card has already been answered")
        if row["state"] not in {"posted", "answered"}:
            raise Refused("this decision card is not live")
        body = json.loads(row["body"])
        if row["state"] == "answered":
            # A retry after a failure part-way: continue with the recorded answer, never a new one.
            if (event or {}).get("id") != row["answer_event"]:
                raise Refused("this decision card's recorded answer is still being applied")
            word = row["outcome"]
        else:
            eid = self.b.verify_event.authentic(event, "owner")
            tags = event["tags"]
            if [t[1] for t in tags if len(t) >= 2 and t[0] == "h"] != [body["channel"]]:
                raise Refused("the answer is not in the campaign's channel")
            if row["card_event"] not in {t[1] for t in tags if len(t) >= 2 and t[0] == "e"}:
                raise Refused("the answer must reply to the decision card itself")
            if not row["posted"] <= event["created_at"] <= self.now + 30:
                raise Refused("the answer was not given after the card was posted")
            word = answer_of(event["content"])
            if word is None:
                raise Refused("only a bare \"approve\" or \"abort\" answers a decision card")
            if word == "approve" and body["request"] is None:
                raise Refused("this card offers only abort")
            if self.db.execute("SELECT 1 FROM decision_cards WHERE answer_event=?", (eid,)).fetchone():
                raise Refused("this reply already answered another card")
            self.db.execute("UPDATE decision_cards SET state='answered',answer_event=?,outcome=? WHERE id=?",
                            (eid, word, row["id"]))
            self.b.store.save()
        return self.apply(row["id"], body, word, (event or {}).get("id"))

    def apply(self, card, body, word, eid):
        cid = body["campaign"]
        key = "owner-" + digest({"card": card, "answer": word})[:32]
        if word == "abort":
            current = self.b.read("status", {"campaign": cid})
            if current["state"] != "completed":
                self.b.api("control", "POST", f"/api/v1/campaigns/{cid}/abort",
                           {"reason": "Owner: aborted, by signed reply to Ripley's decision card in Buzz.",
                            "idempotency_key": key})
            self.db.execute("UPDATE automation SET state='closed',reason='owner aborted' WHERE campaign=?", (cid,))
            return self.done(card, "aborted")
        from .automation import CARD_HOLD
        args = body["request"]["args"]
        # The owner's ruling may have landed with its response lost. Confirm it from the gate's own run:
        # an approved increment ruling decided by a human (only the owner's path declares "human"). A
        # log key alone could be borrowed by another operation's request id (review of #50).
        if self.owner_ruled(cid, args):
            return self.ruled(card, body, cid)
        current = self.b.read("status", {"campaign": cid})
        # Before any write: the proposal the card shows must still be the one waiting at the gate.
        # SquadOps would refuse a stale binding, but only after the resume had already happened.
        rows = [r for r in self.b.read("ledger", {"campaign": cid}) or []
                if r.get("cycle_id") == args["cycle"] and r.get("run_id") == args["run"] and not r.get("ruling")]
        live = [{k: r.get(k) for k in BINDING} for r in rows]
        if current["state"] not in {"paused", "awaiting_ruling"} or live != [args["binding"]]:
            return self.done(card, "stale")
        if current["state"] == "paused":
            # The supervisor's own pause: resume without an action, back to awaiting_ruling.
            self.b.api("control", "POST", f"/api/v1/campaigns/{cid}/resume",
                       {"reason": "Owner approved the proposal at the gate, by signed reply in Buzz.",
                        "idempotency_key": key + "-resume", "expected_state": "paused"})
            current = self.b.read("status", {"campaign": cid})
        if current["state"] != "awaiting_ruling":
            # Resumed but not at the gate any more: hold it again (a new pause episode) and stop.
            from .automation import Automation
            self.done(card, "failed")
            Automation(self.b, now=self.now).park(cid, f"the campaign was {current['state']} after the resume, not "
                                                      "waiting for this ruling; owner inspection required")
            return {"decided": "failed"}
        project = identifier(self.b.read("status", {"campaign": cid})["project_id"])
        path = (f"/api/v1/projects/{project}/cycles/{identifier(args['cycle'])}/runs/{identifier(args['run'])}"
                "/gates/progress_increment_ruling")
        # Ripley's notes first, and about the build: SquadOps shows approval notes to the framing run.
        if body.get("unreviewed"):
            notes = (f"Approved by the owner in Buzz, event {eid}, without a crew review: "
                     f"{plain_hold(body['hold'])}.")
        elif body.get("ruling") == "approved" and body.get("hold") and body.get("hold") != CARD_HOLD:
            notes = (body["view"] + f"\n\nApproved by the owner in Buzz, event {eid}, over a crew hold: "
                     f"{plain_hold(body['hold'])}.")
        else:
            notes = body["view"] + f"\n\nApproved by the owner in Buzz, event {eid}."
        try:
            # The gaps the card listed. They can't have changed since: the binding's content hash covers them.
            accepted = {"accepted_gaps": args["accepted_gaps"]} if args.get("accepted_gaps") else {}
            self.b.api("review", "POST", path, {"decision": "approved", "notes": notes, "decided_by_kind": "human",
                                                "binding": args["binding"], **accepted, "idempotency_key": key + "-rule"})
        except Refused as error:
            if not re.search(r"\(HTTP 4\d\d\)", str(error)):
                raise  # transport or server trouble: the recorded answer is retried
            # A definitive refusal: hold the campaign again (a new pause episode) instead of retrying.
            from .automation import Automation
            self.done(card, "failed")
            Automation(self.b, now=self.now).park(cid, "SquadOps refused the owner's ruling; owner inspection required")
            return {"decided": "failed"}
        return self.ruled(card, body, cid)

    def owner_ruled(self, cid, args):
        try:
            project = identifier(self.b.read("status", {"campaign": cid})["project_id"])
            run = self.b.api("read", "GET", f"/api/v1/projects/{project}/cycles/{identifier(args['cycle'])}"
                                            f"/runs/{identifier(args['run'])}", None)
        except Exception:
            return False
        return any(isinstance(g, dict) and g.get("gate_name") == "progress_increment_ruling"
                   and g.get("decision") == "approved" and str(g.get("decided_by") or "").startswith("human:")
                   for g in (run or {}).get("gate_decisions") or [])

    def ruled(self, card, body, cid):
        """The owner's ruling is in: settle the crew's side of the gate and lift the card's hold."""
        from .automation import CARD_HOLD
        # The owner ruled this gate: the crew's unsubmitted reviews for it are moot, and must not be
        # submitted (or park as "outcome unresolved") at the next gate.
        self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE campaign=? AND kind='review' AND state='done'",
                        (cid,))
        # Lift only the hold this card answers.
        self.db.execute("UPDATE automation SET state='active',reason=NULL WHERE campaign=? AND state='parked' AND reason=?",
                        (cid, body.get("hold", CARD_HOLD)))
        return self.done(card, "approved")

    def done(self, card, state):
        self.db.execute("UPDATE decision_cards SET state=? WHERE id=?", (state, card))
        self.b.store.save()
        return {"decided": state}
