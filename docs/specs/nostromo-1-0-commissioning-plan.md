# Nostromo 1.0 commissioning plan: the crew takes over SquadOps engineering at 3.0

**Status: ADOPTED, revision 12, 2027-01-02.** Revision 3 incorporated the owner's amendments of
2026-12-10; revision 4 adds the governance amendment (D-N18, D-N19); revision 5 writes down the owner's
seven rulings of 2026-12-25 (D-N22, §9.3); revision 6 amends §2.6 where SquadOps's approved change control
differs (D-N23, §9.4), adopted by the merge of its pull request (#123); revision 7 follows the Claude
credits to where they were linked, and puts Ripley and Parker on them, with Dallas on GPT-5.6 Sol (D-N24, §9.5); revision 8 makes a batch cheaper: Dallas on GPT-6.2 Sol, and
Ripley and Parker sharing the credits (D-N25, §9.6), adopted by the merge of its pull request; revision 9 puts Lambert
on the local model, as SquadOps's release and deployment engineer (D-N26, §9.7), adopted the same way; revision 10
lets her start in two steps (§2.14), adopted with her settings; revision 11 has the crew try a batch in a test copy
before its deployment (D-N27, §9.8), adopted by the merge of its pull request; revision 12 follows SquadOps's change
control to its revision 4 (D-N28, §9.9), adopted the same way. The owner
reviewed revision 2: "Approve the plan subject to the amendments below, including the proposed
activation of Lambert and use of the Claude Max API credits ... Proceed with plan adoption following
these amendments."
- §9 tables each ruling and where it landed.
- §9.2 records the last three decisions (D-N15 to D-N17), settled under the owner's delegation on merge. Everything is placed.

**Purpose, in the owner's words:** "to commission a trustworthy, economically sustainable engineering
organization that can independently operate and continuously improve SquadOps." Nostromo 1.0 is
measured by:
- verified outcomes;
- reliable operations;
- controlled spending;
- durable engineering knowledge;
- the removal of mandatory Claude-led intervention.

It is not measured by the size or the capability of the crew.

**How this plan was written:**
- **Where it comes from:** the owner's direction of 2026-12-10. Nostromo takes primary engineering
  and operational leadership of SquadOps from 3.0. This plan runs in parallel with the SquadOps 2.11
  plan (squad-ops PR #3523) and is coordinated with it.
- **Which 2.11 revision it follows:** revision 8, adopted 2026-12-10 with R1 ruled, and merged as
  `de6189c8`. It
  takes that plan's:
  - three milestones;
  - one commissioning matrix (squad-ops #3531), whose 25 row numbers are the key both repositories
    share;
  - four stages of responsibility;
  - four classes of act;
  - four separate authorizations.
- **Revisions:**
  - 1: the first draft, against 2.11 revision 5.
  - 2: keyed to 2.11 revision 6. It added the crew's half of the matrix (§2.13) and the Claude
    credits proposal.
  - 3: the owner's rulings and amendments. The credits proposal is folded into §2.10, §2.12 and
    §2.14.
  - 4 (2026-12-15): the governance amendment. A root `GOVERNANCE.md` now, with decision rights and
    each rule's maturity; work classes; the Constitution's 1.0 version; and 1.0 kept to SquadOps
    (D-N18, D-N19). Amended the same day after an independent review of PR #65:
    - precedence by subject;
    - the Constitution's transition made a condition of N0b;
    - the writer's App separated from crew identities;
    - the writer checking authority as well as fields;
    - spending that fails closed;
    - graduation invariants that no exception waives;
    - production readback of structural controls;
    - the executor's binding and revocation;
    - a durable path for lessons;
    - a configuration record for each attempt.

    §2.12's line on Nostromo's own releases was amended by D-N20 (PR #70). §2.1, §2.2 and §10 were
    amended by D-N21.
  - 5 (2026-12-26): the owner's seven rulings of 2026-12-25, when the plan was reconciled with the backlog
    (D-N22).
  - 6 (2026-12-27): §2.6 follows SquadOps's approved change control for squad-ops (D-N23).
  - 7 (2026-12-28): the Claude credits as they are linked, Ripley and Parker on them, and Dallas on GPT-5.6 Sol (D-N24).
  - 8 (2026-12-31): Dallas on GPT-6.2 Sol, the one-hour cache, and Ripley and Parker sharing the credits (D-N25).
  - 9 (2026-12-31): Lambert on the local model, for SquadOps's releases and deployments (D-N26).
  - 10 (2026-12-31): Lambert starts in two steps: deployments and drafts first, and writing to squad-ops once its
    `main` is protected (§2.14).
  - 11 (2027-01-02): the crew tries a change, and all of `next`, in a test copy before the real deployment, and where
    that falls in the order (D-N27). §2.7 says what the crew's deploy commands are since they went live.
  - 12 (2027-01-02): §2.6 follows revision 4 of SquadOps's change control: the owner approves each batch and each crew
    change to a protected path, and the check needs no App (D-N28). What was tried in a test copy is bound to the commit
    that the owner authorizes (§9.8).
- **What it reads:**
  - the Platform Spec, the Bootstrap Plan and the Operating Model;
  - the manifests in `crew/`, the campaign broker and the runtime;
  - this repository's open issues;
  - a live reading of the Spark, taken 2026-12-10 (§1).
- **What it does not do:** redesign the architecture. Buzz, systemd, the per-role accounts, GitHub
  Apps, the broker and its signed decisions all stay. **This is commissioning, integration and
  hardening.** Every item reuses something built or designed, or names the smallest thing that closes
  its gap.
- **Vocabulary:**
  - The *crew* is Nostromo's roster, the *squad* is SquadOps's agents, and a *team* is Buzz's
    grouping.
  - SquadOps names no crew (squad-ops SIP-0115 §10e), so the 2.11 plan says "the operator's crew".
  - Issue numbers are this repository's unless written `squad-ops#n`.

**The claim:**

> **Nostromo 1.0: the crew is SquadOps's primary engineering and operating lead.**
> - It plans, builds, reviews, tests, merges under delegation and deploys SquadOps changes, and runs
>   and supervises SquadOps Campaigns, inside the owner's authority and budget.
> - Its state, its context, its communication and its budgets survive a restart, a working night and
>   a month, and it makes steady progress across the whole month.
> - A Claude Code session is a specialist the crew or the owner calls on for a named task. It is no
>   longer a required coordinator.

**One shared graduation gate, one commissioning matrix, one explicit owner authorization (D-N1).**
- **2.11's three milestones** are:
  1. the 2.11.0 release floor;
  2. commissioning complete;
  3. graduation.
- **Nostromo 1.0 and 2.11's graduation are the same milestone.** This plan adds no completion
  criterion of its own.
- **Its graduation rows (§6) sit in the 2.11 handover record,** beside that plan's scorecard.
- **The owner's one graduation decision:**
  - hands the crew the 3.0 line;
  - marks Nostromo 1.0;
  - sets the bounds of the standing delegation.

  The mechanism the crew uses to exercise that delegation is already built and tested by then
  (§2.6, D-N5).

**The first assignment after graduation:** the crew authors and proposes the SquadOps 3.0 plan
(§8.1).

**This is the last Claude-led commissioning initiative, across both repositories (D-N3).**

| Stage | Claude Code sessions | The crew |
|---|---|---|
| Foundation | Build the guards and integration capabilities §7 assigns them | Works where it already can |
| Guided commissioning | Observe, and fix the gaps the crew's execution finds | Executes each operation |
| Independent commissioning | **Do nothing.** A Claude Code session in either repository is a lane (2.11 §8). Any act of one counts. | Executes and engineers |

- **A remediation during independent commissioning** that affected an attempt's evidence requires a
  new recorded attempt.
- After graduation, Claude Code sessions are specialists (§8.2).
- **The objective is to remove dependence on human-directed Claude development sessions, not to
  remove Anthropic models.** Ripley and Parker on Claude are consistent with it.

**What the claim is not.**
- **Not a transfer of owner authority.** These stay the owner's:
  - intent, scope and material architecture;
  - security boundaries;
  - spending;
  - SIP promotion, tagging and public release;
  - every owner-reserved act in Operating Model §13.
- **Not a reliability claim.** The exercises show each capability once, under stated conditions.
- **Not Nostromo development.** The crew engineers SquadOps. It reads Nostromo through the live
  release. No crew role, and no identity a model controls, can change Nostromo's content. Its only
  App here is `crewctl work`'s deterministic writer, with `issues: write` and nothing else (§2.1).
  Nostromo changes stay owner-directed, through specialist sessions.
- **Not other projects (D-N18).** 1.0 is SquadOps only. Authority over SquadOps implies none over
  any other project, and extending the mandate needs the owner's explicit authorization.
- **Not more crew.** No member is added. Lambert is activated in the roster slot she has held, deferred,
  since 2026-10-03 (§2.14). Nothing the Operating Model defers is pulled forward. The test stays
  "does this make the crew more trustworthy, or is it just more crew?"

---

## 1. Where the crew stands (live reading, 2026-12-10)

| What | Reading | How it was read |
|---|---|---|
| Release | `18c5d09` (main), live since 2026-11-11. No Nostromo commit since. | `/opt/nostromo/state/releases.jsonl` |
| Roles | Mother, Ash, Ripley, Dallas, Parker, Brett active since 2026-12-06 10:55. Lambert disabled. | `crewctl status` |
| Spark mode | `development`. No budget pause recorded. | the mode file; `state/budget/` |
| Campaign control | Broker and watcher running; launch, advance, review and window timers waiting | `systemctl list-units 'nostromo*'` |
| **Buzz runtime** | Was `0cc63fe3` (built 2026-09-28) at this reading. **Rebuilt to `cc28660` and rolled out 2026-12-10 20:25 ET** (N0a). | binary timestamps and `buzz-build.sha256` |
| Tests | 538 passed, 2 skipped, through `uv run python -m pytest`. The README's `uv run pytest` failed at collection (`No module named 'runtime'`); fixed in N0a with pytest's `pythonpath`. | run 2026-12-10 |
| squad-ops `main` | Required checks only. **0 approving reviews required, no restriction on who merges.** | `gh api …/branches/main/protection` |
| Crew rights on squad-ops | Ripley, Parker and Brett hold `contents: write` and `pull_requests: write`. Their rulesets guard their own namespaces, not `main`. | `crew/manifest.yaml`; the live rulesets |
| Crew path check | `nostromo crew checks` is gone. The generic `operator branch checks` (squad-ops #2975) replaced it, with its policy in an admin-only repository variable. **This repository's copy under `infrastructure/github/squad-ops-check/` is stale.** | the squad-ops workflows |
| Nostromo `main` | **Unprotected**: no protection and no rulesets | `gh api` |
| Claude's harness | `claude-agent-acp` 0.81.2 on Agent SDK 0.3.280 (Claude Code 2.1.280). Entry point `sdk-ts`. Dallas authenticates with an API key. The SDK knows `claude-sonnet-5-5`. | the installed packages; `launch-role.sh` |
| Campaigns | Crew-supervised ShelfNote Campaigns 1–6, 2026-11-01 to 11-03. Both 2.10 certification attempts were supervised by a SquadOps lane (2.11 §2). | PR history; the 2.11 plan |

**Two readings matter most:**
- **The crew can go deaf without noticing.**
  - On 2026-11-11 every role had received nothing since its 2026-11-05 start (PR #61).
  - The cause is a replay gap across a dropped socket, which block/buzz #8653 fixes. The crew still
    runs binaries without that fix.
  - systemd reported every role active throughout. **An active process is not evidence that an agent
    can receive and process work** (§2.2).
- **The owner's control of a merge is a convention, in both repositories.**
  - Going by GitHub's rules, a crew App with `contents: write` could merge any green squad-ops pull
    request.
  - Nostromo's own `main` has no protection at all.
  - No writing identity is added, and none gains authority, until the structural controls of §2.6
    are verified.

---

## 2. Assessment of the twelve areas, and Lambert

**Status words:**
- **Implemented:** built and running.
- **Partial:** built in part, or built and not shown working at the needed scale.
- **Designed:** specified in a governing document, not built.
- **Missing:** neither.

**Owner of the work:**
- **N:** Nostromo, this repository and the Spark's crew side.
- **S:** SquadOps, generic and naming no crew.
- **J:** joint, with an interface on each side.

The "matrix rows" column gives the 2.11 rows each area serves. §2.13 has the crew's half of every
row.

| # | Area | Status | Owner | Matrix rows | Blocks |
|---|---|---|---|---|---|
| 1 | Durable engineering work-item state | Designed (Operating Model §23–25), not built | N | 15, 24 | Exercise B |
| 2 | Mother's context, orchestration and communication reliability | Partial | N | 6, 14, 24 | Any use of crew communication as evidence (B0) |
| 3 | Independent engineering planning and backlog | Partial: Campaign drafting only | N | 2, 15, 16 | Graduation |
| 4 | Campaign-to-framework feedback loop | Partial: manual | J | 12, 23 | Exercise D |
| 5 | Role-bounded implementation, verification, review | Partial | J | 17 | Ladder rung 1 |
| 6 | Structural governance, merge delegation, release governance | Designed, not built; defaults unenforced | J | 17, 19 | Ladder rung 1 (structural); graduation (executor) |
| 7 | SquadOps deploy and rollback interfaces | Partial: SquadOps's route and the crew's commands are in service, and the crew has deployed nothing yet | S then J | 3, 13, 18 | Rung 4 and B |
| 8 | Spark coordination and counted-window isolation | Partial (#1, squad-ops #3541) | J | 4, 22 | Exercise C |
| 9 | Restart recovery and context continuity | Partial | N | 14, 20, 24 | Exercise B |
| 10 | Budgets, admission and economic sustainability | Partial | N | 21, 22 | Exercise B; graduation |
| 11 | Institutional learning and knowledge retention | Partial: thin | N | 2.11 §12 | Graduation |
| 12 | Release preparation | Missing | N | 19 | A 2.11.x candidate |
| — | Lambert's activation (§2.14) | Approved, on the local model (D-N26) | N | 19, 25 | **Nothing.** Graduation must not depend on it. |

### 2.1 Durable engineering work-item state: Designed, not built (D-N2)

- **What exists.**
  - Campaign state is durable. SquadOps owns it, and the broker's SQLite holds the crew's side:
    approvals, receipts, launches, review jobs and deadlines.
  - Engineering state is implicit: squad-ops issues and pull requests, plus one Buzz thread per item
    in `#squadops-dev`.
  - `crew/lifecycle.yaml` is a list of names that nothing reads.
  - Platform Spec §14 requires that lifecycle state never live only in Mother's memory.
- **The ruling.**
  - The durable store is one **tracking issue per item in this repository** (Operating Model §25).
  - It is written only by a deterministic `crewctl work` writer, under a dedicated, narrowly scoped
    App: `issues: write` on this repository, and nothing on squad-ops.
  - **A tracking issue is a coordination record, not a second engineering system of record.**
    SquadOps's issues, pull requests, ledger and milestones stay the backlog and the record.
  - No workflow engine is introduced.
- **What the writer must provide.** It reuses the broker's receipt and journal pattern
  (`runtime/campaigns/core.py`), not the broker itself, whose credentials stay as they are.

| Requirement | How |
|---|---|
| **Idempotent transitions** | Each transition carries a request id, recorded in the issue. A repeated id returns the first result. |
| **No concurrent or conflicting changes** | One writer, serialized by a lock on the Spark. Each transition names the state it expects. A mismatch is refused, not merged. |
| **An explicit holder and owner** | Every item names its current holder (the role working it) and its accountable owner. A transition that changes either says so. |
| **Recovery of an interrupted transition** | Intent is journaled locally before GitHub is written, and marked done after. On start, pending entries are completed or rolled back. |
| **Canonical links** | Every item links its squad-ops issue, pull requests, Campaign ids and evidence. The links are copied verbatim from the source and never paraphrased. |
| **Reconciliation when GitHub or Buzz is unavailable** | Transitions queue in the journal. Nothing that needs a confirmed state proceeds. On recovery, the journal and GitHub are reconciled, and every difference is posted. Buzz announcements are replayed from the journal. |

- **What every item carries (D-N19)** is listed in `GOVERNANCE.md` §4, and the writer refuses an
  item that lacks any of it:
  - who authorized it;
  - its objective, scope and exclusions;
  - acceptance criteria and required validation, which the holder can't change;
  - the evidence it must produce;
  - its reviewer and acceptor;
  - its work class and its reservation;
  - what would make it escalate.

  The tracking issue is the contract. No separate contract file or schema is added; the writer's
  validation is the schema.
- **The writer checks authority, not only that the fields are there.** A complete issue can still
  describe unauthorized work. For each request, the writer checks:
  - the caller, by uid on its socket, as the broker does;
  - that the caller's role may make that transition, or may set or change that holder;
  - that the SquadOps issue it names exists;
  - that the authorizing reference is an adopted plan item or a recorded owner decision;
  - that a valid reservation exists in the ledger for the item's class;
  - that the reviewer and the acceptor aren't the holder, and meet the item's independence rule.
- **The protected fields:** scope, exclusions, acceptance criteria, reviewer, acceptor, work class and
  reservation. Only the authority that set them can amend them, through the writer. An amendment
  keeps the old values, records why and who approved it, and marks any affected acceptance or
  evaluation evidence as needing to be redone. No holder reaches a protected field by reassigning
  itself, by changing the item's class, or through another interface.
- **Out-of-band edits are caught.** The App holds the only crew write path, but the owner and GitHub's
  own interface can also edit an issue. Reconciliation compares the issue with the journal, and
  posts any difference to the owner. A protected field changed outside the writer blocks the item
  until the owner rules.
- **Negative tests, at N2,** each paired with an allowed case:
  - an unauthorized admission;
  - an unauthorized transition;
  - a holder changing its acceptance criteria;
  - an invalid or exhausted reservation;
  - an unauthorized reviewer reassignment;
  - a duplicate or replayed request;
  - an edit to the tracking issue made outside the writer.
- **Also:** the two-lane transition table of Operating Model §24 goes into `crew/lifecycle.yaml`.
  The writer refuses an illegal transition.
- **Not built:** a GitHub Project board, or a workflow engine (Operating Model §43.3; Bootstrap Plan
  §16.5).
- **An item's posts carry what Buzz doesn't show (D-N21):** each step, who holds the item, and who is
  next. They don't repeat a pull request's state, approvals or checks. Desktop shows those itself, on
  the link and in its side panel.
- **Done when:**
  - every engineering item of the ladder, B and D has a tracking issue whose history matches the
    squad-ops record;
  - a role restarted mid-item resumes from that issue alone;
  - a killed writer leaves no half transition.

### 2.2 Mother's context, orchestration and communication reliability: Partial

- **What exists.**
  - The mechanical Campaign work runs in deterministic services: launch, advance, watch, the
    decision cards and the canvases (`docs/campaign-execution-harness.md`).
  - PR #59 gave Mother a session per thread, rotating after 6 turns, and stopped her reading the
    29 KB runbook whole. Before that, one night ran 10 summarizing handoffs and lost 36 minutes.
  - Her fixed load is about 30 KB.
  - `context_message_limit` is unset, so buzz-acp's default of 12 messages applies.
  - Her usable window is about 53k tokens of 65,536.
- **The gaps.**
  - #59's effect was never measured (#56).
  - Engineering routing would fall to Mother's prompt. Operating Model §8 and §35.2 say it belongs in
    scripts.
  - **B0: the Buzz replay gap, and no signal that a role has gone deaf.**
- **B0, the communication blocker.** It is approved as the first remediation. **Rebuilding Buzz is
  not by itself evidence that the failure mode is gone.** B0 is done when all of these hold:
  1. **A dropped-connection test.** A role's relay connection is dropped while events addressed to
     it are published. After the reconnect, **every event sent during the disconnection is
     received.**
  2. **Duplicate-event protection.** A replayed event already processed does not start a second
     turn. It is shown in the same test.
  3. **A communication health signal, measured without a model turn.** For each role, the time since
     its harness last received an event, against the newest event the relay holds for that role's
     channels and threads. It comes from the harness journal and the relay, reusing the existing
     probes.
  4. **Detection of silent failure.** The relay holds an event for a role that the role hasn't
     received within a bound, or a role has received events and finished no turn within a bound.
  5. **Escalation.** A deterministic service, not Mother, posts to `#nostromo` and to the owner
     when a role becomes unreachable or stops consuming messages. **systemd's "active" is never
     the signal.**

  The tests run against the rehearsal relay on the Mac, the way relay upgrades are rehearsed
  (`infrastructure/jetson/bin/rehearse-upgrade.sh`), never by dropping the live relay.
- **The harness has ended upstream (D-N21).** On 2026-12-10 Buzz deleted `buzz-acp`, `buzz-agent` and
  `buzz-dev-mcp` (block/buzz #10347). All six active roles run on them, built at `cc28660c`. They keep
  working, and get no more fixes.
  - **They stay for 1.0, and their layer is frozen.** The layer is the launcher, the harness build,
    and whatever reads the harness's journal. It changes only for a step this plan already names, a
    defect, a security fix, or a guardrail change the owner directs.
  - **One repair is prepared before exercise B opens,** because nothing is built in its window. The
    current Claude and Codex adapters refuse the harness's handshake, so neither adapter's pin can
    move until it is patched, and a new model can force that move, as Claude Opus 5.5 did.
    - **For Claude the repair is a small program in front of the adapter** (2026-12-28,
      `infrastructure/spark/acp-v1`): it offers the adapter the older version, and the harness stays as it
      is. What follows is for the Codex adapter, when a model needs a newer one (issue #163).
    - It starts from `7c7039f92`, the last commit that has the harness, and is kept in this
      repository.
    - It changes the handshake for those two adapters only. `buzz-agent` speaks the newer version,
      and keeps it.
    - It is rehearsed with a real turn of each adapter, the constitution in place, before any role
      runs it. It is installed when a pin has to move, or sooner on the owner's word. Until it is
      ready, the pins stay where they are. It is not a condition of B.
  - **Buzz's likely successor isn't adopted in 1.0.** `buzz-agent-host` (block/buzz-app #5451) is a
    draft. It makes new agent identities, and runs only goose, Codex and Claude Code. Once upstream
    has merged it, it is tried with one throwaway agent, for four things: a separate account for each
    role, the local model, a limit on each turn, and the constitution in the prompt. Moving the crew
    is a decision for after 1.0.
- **The next relay upgrade links the crew to the owner (D-N21).** The relay stays at 0.3.0 until
  upstream tags a newer one. A newer one records the owner on every crew identity as it signs in, and
  nothing undoes that. So the upgrade and the link are one decision of the owner's, rehearsed first,
  and carried out between exercises, never inside one. The evidence and the recommendation are in
  [the alignment note](buzz-1-0-alignment.md).
- **The rest of the 1.0 work (N).**
  - **#56:** a bounded measurement of Mother's turns before exercise A, from a table like #59's;
    then sustained measurement through exercise B.
  - **`context_message_limit`** is set explicitly.
  - **Engineering routing stays out of her prompt.** `crewctl work` holds the state and names the
    holder. Mother announces and nudges; she is not the record.
- **Done when:**
  - B0's five conditions hold;
  - in B, Mother's handoffs and lost turns are inside the owner's bound (D-N22): at most one
    summarizing handoff in a thread, and no message of the owner's unanswered;
  - every silent-failure detection in B, real or seeded, reaches the owner.

### 2.3 Independent engineering planning and backlog: Partial

- **What exists.**
  - Ripley drafts Campaigns from a plain-language goal. Dallas challenges, and the owner approves by
    reply.
  - Ripley's persona holds the squad-ops ROADMAP and plan authoring (Operating Model §4).
  - There is no planning procedure beyond the persona.
- **The evaluation gap.** Plan authoring is frontier (F) work, and no benchmark covers it. Graduation
  therefore rests on a plan the crew wrote and the owner adopted.
- **1.0 work (N).**
  - **A written planning procedure,** in SquadOps's own plan form:
    - grounded in the record;
    - every deferral an issue;
    - one recommendation per decision;
    - a section of decisions taken under delegation.
  - **The division of work:**
    - Ash reads, on the subscription and read-only (D-N7). That is the repository exploration and
      context preparation metered roles would otherwise pay for.
    - Ripley writes.
    - Dallas challenges.
  - **The backlog is squad-ops's issues and milestones.** The crew adds no second backlog.
  - **Two real rehearsals** (G9):
    - the crew's half of the matrix (§2.13), with live readings;
    - one 2.11.x patch plan the owner adopts.
  - **Ripley's planning is discretionary work.** It is admitted only after her capacity for gate
    rulings and closing analyses is reserved (§2.10).

### 2.4 Campaign-to-framework feedback loop: Partial (manual)

- **What exists.**
  - The watcher's closing record, and Ripley's signed analysis.
  - Two defect drafts, written by hand in an assistant session.
  - `drafting.unmerged_work`, a stand-in for SquadOps's `unintegrated-increments` route (squad-ops
    #2920).
- **The gaps.**
  - **No evidence path without a shell** (rows 6 and 23; squad-ops #3536).
  - **No crew identity has ever filed** a squad-ops issue.
  - **A contradiction:** Operating Model §17 has Mother open the Finding Record, but §25 gives her
    no squad-ops write.
- **1.0 work.**
  - **N:** Ripley files the Finding Record as a squad-ops issue under her App, after Dallas's
    challenge.
  - **N:** the stand-in is replaced by the SquadOps route.
  - **S:** the evidence routes (squad-ops #3536).
  - **J:** exercise D is the proof.

### 2.5 Role-bounded implementation, verification and independent review: Partial

- **What exists.**
  - One Unix account per role, with 77 isolation checks.
  - Four GitHub Apps. Dallas's has no content write.
  - Branch rulesets for all seven roles.
  - The operator branch check.
  - For Campaigns, Dallas's review is bound to Ripley's exact ruling by digest, and the broker
    verifies every signed decision.
- **The gaps.**
  - For engineering work, review is a prompt.
  - No Bounded Task Card exists.
  - There is no crew workspace with SquadOps's test environment.
  - **DEV-010:** Ripley and Parker run with no harness sandbox.
  - This repository's crew-check copy is stale.
- **1.0 work.**
  - **J:** the structural review and merge controls (§2.6).
  - **N:** three contract templates under `docs/contracts/`:
    - the Finding Record;
    - the Bounded Task Card;
    - Change Evidence.

    The other four contracts wait for a need.
  - **J, the crew's workspace.**
    - SquadOps supplies the regression and integration environment (2.11 §5).
    - The crew supplies the accounts, the clones, and admission under the lease (§2.8).
    - **A test copy is the other place to work:** a complete SquadOps in a virtual machine on the Spark, which a role
      opens, breaks and throws away without asking anybody (squad-ops SIP-0120). It can't reach the real one. The crew
      can't open one yet (D-N27, §9.8).
    - Implementing roles can't read held-out material (squad-ops #3534).
  - **N, DEV-010 reconciled before any agent gets the full integration environment.** DEV-010's
    containment is the Unix account:
    - a 700 home;
    - its own clone;
    - an App that can't reach `main`;
    - no sudo, no polkit rights, `MemoryMax`.

    It was written for agents that edit and push, not for agents that run a framework's integration
    suite. **No crew account joins the `docker` group, or any equivalent route to root:** on the
    Spark that group is root-equivalent (PR #17's trust model). How the suite runs without it is
    D-N15 (§9.2).
  - **N, housekeeping:**
    - retire `infrastructure/github/squad-ops-check/`;
    - keep the crew's intended operator branch policy here as a non-secret record, for the owner to
      apply.

### 2.6 Structural governance, merge delegation and release governance: Designed, not built (D-N5, D-N9)

**Structural controls come first.** No writing identity is added, and none gains authority, until
these are verified on both repositories. For squad-ops the table follows SquadOps's approved change control,
`docs/plans/2-11-change-control-design.md` there, at revision 4. §9.4 and §9.9 say what that changed, and why G6 is
no weaker (D-N23, D-N28). **Its check isn't in force yet** (squad-ops #3538).

| Control | squad-ops (the setting is SquadOps's, squad-ops #3538) | Nostromo (the owner's setting) |
|---|---|---|
| An independent non-author approval on the exact proposed revision | **A crew change into `next`:** its reviewing identity's, on the exact commit, and the owner's too on a protected path. **A batch into `main`:** the owner's, on the exact commit. **A lane's own change, until the handover:** the required checks alone. Before it touches a protected path a lane asks the owner, which is a rule and not a control. The owner's own change needs nobody else's | Required: the owner's, on pull requests authored by the Claude Code sessions' own identity (D-N17). Until it exists, the owner's merge is the approval |
| Stale approvals invalidated by a later push | Required: the check's result belongs to one commit, so a new commit has none, and that blocks the merge. `next` and `main` each require a result of its own name, so one given for `next` doesn't count for `main` | Required; the last push must be approved |
| Required CI checks | Required, and with them `change control (next)` and `change control (main)`, accepted from GitHub Actions only. SquadOps's merge script reads the check's own workflow, and not only its name | Required: the suite and the guard check below |
| Direct pushes and unauthorized merges restricted | Only the owner's account, into `next` and into `main`. The lanes use that account until the handover. Once granted, the delegation's executor too, into `next` alone. No App of the crew's or of a vendor's, and no workflow | Only the owner |
| Branch policy, security controls and governance configuration protected | `change control` runs from `main`'s copy, so no pull request can change the check that judges it. Its policy is a variable that only an administrator can change, and it holds no key. Its files are protected paths. The operator branch check (#2975) stays until `main` requires the new one | The guarded set below, enforced by code owners |
| No implementing App can bypass the controls | Verified by negative tests | Verified by negative tests |
| A deterministic, auditable merge path | The merge executor (below) | The owner's merge |

**The negative tests run in an isolated test repository** in the organization, with the same
settings and the same Apps installed. They never run against a production `main`. For squad-ops, SquadOps ran
them on scratch repositories: 266 attempts from 2026-12-24 to 27, and each ended as it had to, two of them
only after a correction of the merge program (squad-ops #3538). They were run on revision 3, with Apps that
revision 4 doesn't make. They show how GitHub holds a required check, a review and a branch, and the owner
ruled that they aren't repeated (D-N28). What revision 4 adds is shown by the check's own tests, by ten pull
requests judged before its result is required, and by a crew change without a review that `next` has to hold.
Before 0.3 counts any of it, both records are read against the cases here. Every case is paired:
- **Allowed:** an approved, green pull request merged by the authorized path.
- **Refused:**
  - a merge by each implementing App;
  - a direct push to `main`;
  - a merge with a stale approval;
  - a self-approval;
  - an approval by an identity whose review doesn't count.

  Dallas's App has `contents: read`, and GitHub may not count its review toward a required approval. On
  squad-ops it doesn't have to: `change control` reads the reviews itself, and accepts only the identities
  that its policy names.

**The isolated repository proves the mechanism. A production readback proves the configuration.**
For each production repository, the effective settings are read back and recorded as evidence:
- branch protection and rulesets, including organization-level rules;
- required checks and review requirements, stale-approval dismissal and code-owner review; for
  squad-ops, the policy of `change control` in their place, read by the owner if nobody else can;
- push and merge restrictions, and every bypass identity;
- each App's installation, its repository access and its permissions;
- protected tags, where they apply.

The isolated repository's settings and Apps are compared against that readback, so the tests stand
for production.
- **Production probes are safe ones:** reading settings back, plus refusals that change nothing.
  Nothing tries a merge against a production `main`.
- **The installations need the owner's eyes.** A session can't read the crew Apps' repository access
  without minting their tokens, which it doesn't do. The owner reads the organization's installed-App
  page once, and the record links that reading.
- **Nostromo's interim control (D-N17) is named as interim.** Today, the owner approving each merge in
  the conversation stands in for a structural non-author approval. It's recorded as *adopted,
  interim* and never reported as equivalent to an enforced control. It isn't a commissioning
  invariant, because no crew identity can write to Nostromo. At graduation the owner either replaces
  it with the Claude Code identity, or accepts it in the handover record as a stated residual risk
  (§6).

**Guarded paths account for indirect change (D-N9).** A static list of filenames isn't enough: a
change to a dependency, or to a module a guard imports, can weaken the guard as surely as an edit to
it. So the guarded set is computed, not hand-listed:
- **The roots:**
  - `crew/manifest.yaml`, `crew/budgets.yaml`, `crew/allowlist.yaml`, `crew/prices.yaml`;
  - `runtime/campaigns/auth.py`, the broker's role and policy checks;
  - `crewctl work`'s writer;
  - the budget ledger (§2.10);
  - `infrastructure/spark/bin/launch-role.sh` and the scripts it sources;
  - the systemd and polkit files;
  - the rulesets and the operator branch policy record;
  - the CI workflows;
  - `CODEOWNERS` and the guard manifest itself.
- **The closure:** every module a root imports or sources, transitively, plus every dependency
  manifest and lock (`pyproject.toml`, `uv.lock`, `infrastructure/spark/bin/versions.lock`).
- **The mechanism is GitHub's own:**
  - `CODEOWNERS` assigns the closure to the owner, with code-owner review required.
  - `CODEOWNERS` is generated from the guard manifest by one script, so it has one writer.
  - A required check fails when it is stale, or when a pull request adds an import into the closure
    that the generated file doesn't cover.
- **Static imports aren't the whole boundary.** The closure also takes in:
  - shell scripts and the files they source;
  - environment files and the configuration the launcher reads;
  - packaging and build files;
  - the systemd units and their environment.

  The check **fails closed** where it can't resolve a dependency, such as a dynamic import or a
  computed path. That file is then guarded by name, or the change is refused.
- **Host-side state isn't in Git:** file ownership and modes, `/etc/nostromo`, and credentials. It is
  covered by the owner-authorized deploy (D-N9), and by a read-only check after each deploy that the
  guarded files on the Spark match the release.
- **Representative negative tests** cover an indirect change: a dependency bump, an import added
  into the closure, and an edit to a sourced script.
- **The crew doesn't change Nostromo.** It can raise a concern about its own guardrails with the
  owner in `#nostromo`. Any change is the owner's to direct, and is made in an owner-requested
  specialist session (§8.2), never under routine delegation.

**The merge executor (D-N5): built and tested before graduation, with its production delegation
off.** SquadOps builds it (D-N22). Nostromo checks it against each condition here, on its own tests and
on the live configuration.
- **It is a small program under an identity of its own** (D-N23), and it merges into `next` alone. As
  with the broker, no model runs in it, and none reads its credential. No identity of the crew's can merge.
- **Where it is kept is open** (D-N28): SquadOps no longer makes the owner-only repository that was meant for it.
- **It merges only when every condition holds:**
  - a non-author approval on the exact head;
  - every required check green;
  - no release open;
  - no guarded path touched;
  - a class the delegation names;
  - an owner grant in force.
- **Its design doesn't name the open release.** SquadOps's draft of the delegation recommends it as one more
  condition. The grant isn't switched on before the built program has refused a merge while a release
  pull request is open (#131).
- **Material architecture stays the owner's, and no path shows it.** Dallas doesn't approve such a change,
  or one that might be, before the owner has approved that commit. SquadOps's draft says the same of its
  reviewer.
- **It binds the exact revision.** It merges only the head SHA that was approved and checked, through
  GitHub's expected-head condition, so a push between the check and the merge makes the merge fail.
  Its record names the reviewed head and the pull request. From those the merge commit is read on GitHub and,
  later, the deployed revision on SquadOps's deploy record.
- **The owner can revoke it without the crew.** The grant is a setting the owner controls: removing
  the executor's App permission, or switching off its grant. Either stops every merge at once, with
  no crew role's cooperation. If the executor can't verify a grant in force, it refuses.
- **Every merge is recorded,** with the conditions it read.
- **It is shown in the isolated test repository** with allowed and refused cases, and its
  production grant stays disabled until the owner grants it at graduation.
- **Claude Code doesn't come back after graduation** to build the mechanism through which the crew
  exercises its delegated authority.

**Four authorizations kept apart** (2.11 D10):
- **review:** Dallas, bound to the exact commit;
- **merge:** the owner's account, until the graduation grant. What the owner approves is each batch into `main`, and
  each crew change to a protected path (D-N28);
- **deploy:** the owner authorizes each named revision. The delegation, once granted, is never wider
  than the merge delegation. A rollback to the known-good revision that leaves the database alone needs no
  fresh approval. One that restores a backup needs the owner's, each time (the owner, 2026-12-21).
- **public release:** the owner's.

**The delegation's draft** is in SquadOps's 2.11 handover record (D-N22), its §2. During the ladder the crew
reads it against this list, and comments (#131). The delegation names:
- the owner who grants it, the executing identity, and the repository and environment;
- its classes, its exclusions, and the guarded paths it never covers;
- its required review and checks, and its budget and operational conditions;
- who accepts a routine deliverable under it. A merge isn't acceptance, independent evaluation or
  a release;
- how long it lasts, how it is revoked, what it does when it can't verify the grant, and its audit
  record;
- the evidence behind it.

**At graduation,** the owner switches the production grant on. One safe, allowed merge then proves
the grant works before the crew relies on it.

The owner sets the bounds at graduation.

**Nostromo's own deployment remains an owner-authorized operation** (D-N9).

### 2.7 SquadOps deploy and rollback interfaces: Partial, the crew's demonstration is missing

- **What exists.**
  - The crew can read which revision is live (`campaignctl squadops-deploy`).
  - **SquadOps's deploy service is in service on the Spark since 2026-12-27.** Its design is accepted
    (`sips/accepted/SIP-0119-Deploy-Route.md` in squad-ops). A lane made its demonstration that day, with a failed
    deploy, a rollback and a recovery (squad-ops #3532). On 2026-12-30 it put batch 2 in service from the branch
    `next`, authorized by the owner and verified by a second identity (squad-ops #3924).
  - **The broker's commands on that route are live since 2027-01-02** (#128): Lambert's request, Brett's verification
    and Mother's rollback, each signed. So far the crew has read which revision is in service, and been refused what it
    has to be refused. It has deployed, verified and rolled back nothing.
  - Nostromo's own deploy and rollback are built (`nostromo-release.py`).
- **1.0 work.**
  - **S:** delivered, as above.
  - **J:** the broker's commands on that route (#128), which are live, and the crew's own demonstration, which is missing.
    - **Two new broker clients,** never one of the three Campaign clients:
      - `deployer` (`deploys:read`, `deploys:execute`);
      - `deploy-verifier` (`deploys:read`, `deploys:verify`).
    - **The broker binds each client to distinct callers.**
      - Lambert requests a deploy, and Mother a rollback to the known-good revision.
      - Brett requests the verification (D-N26), and reports what came back. SquadOps's service takes the readings
        and says `matched` or `not_matched`, so no judgement is needed, and no paid turn.
      - **A rollback is verified in the same way.** Until it reads `matched`, SquadOps's service keeps the box, and
        no Campaign starts.
      - So "verified by another identity" holds at the role level, not only at the client level.
      - **Lambert alone requests a deploy** (D-N26), from the merge of her settings on. Until she has started, nobody in
        the crew can, and a lane does it as before. If she can't, a reviewed pull request gives it to Parker. One role
        can at a time, never both. So exercise B doesn't wait for her.
    - **The crew deploys only from `next`:** a revision that is authorized (§2.6) and on that branch, whoever asks,
      Parker included. SquadOps's service takes `main` as well, so the broker itself refuses a revision that only
      `main` holds. A rollback keeps its own rule, and returns to a verified revision.
    - **All of `next` is tried in a test copy first** (D-N27), and the owner sees what was tried before authorizing the
      batch's one deployment. **The broker doesn't check that.** It checks that `next` holds the revision.
    - **A model only asks.** SquadOps's service does the build, the checks and the deploy by its own program, and none
      of it in a crew account.
    - **When a deploy, a verification or a rollback ends, a program tells whoever acts next.** The local roles can't
      wait for one: their turns are bounded, and nothing wakes them.
    - **Each request** carries a signed decision bound to the commit, and a receipt.
    - **No crew client holds `box:operate`.** The deploy service's own client takes the lease.
  - **Rung 3's deploy is the one lane-assisted training rung,** recorded as planned assistance.
    Rung 4, exercise D and the final demonstration deploy by the crew's route.
  - **Shown, not described:** a controlled failed deploy, a rollback and a recovery, by the crew,
    before the first exercise whose evidence depends on the route.

### 2.8 Spark coordination and counted-window isolation: Partial (#1; squad-ops #3541)

- **What exists.**
  - The mode file, with local launchers exiting 75 in counted mode.
  - The broker's exclusive window:
    - it takes the lease;
    - stops Mother and Brett and proves them quiescent;
    - keeps them down across a reboot;
    - closes before the lease expires.
  - SquadOps's box-level operator lease (squad-ops #3099, #3100).
- **The gap: neither side enforces a counted window today.**
  - Since SIP-0109 §24cu a busy engine counts as quiet (squad-ops #3530).
  - On the crew side, the cloud-backed roles can still run tests or mutate a clone on the Spark
    (#1).
- **1.0 work (J, mostly N).** #1's acceptance evidence, unchanged and in full, before exercise C:
  - counted entry refuses while crew work mutates or runs tests;
  - development entry holds the lease;
  - admission is coordinated with transitions;
  - restart, reboot, expiry and concurrency each fail closed with evidence;
  - commissioned on the Spark with paired cases.

  The crew never stops the squad's engine to stop its own inference.
- **The lease needs a grant.** No role the crew's broker clients hold can take the box lease, because
  `box:operate` is admin's (the squad-ops matrix draft, squad-ops PR #3550; #3541). Taking the lease
  through the broker therefore needs the owner to grant that scope to a crew client. It would be a
  fourth or fifth client, never one of today's three, and it is a security scope, ruled at the gate.
- **An open test copy and a Campaign that asked for the engine to itself refuse each other** (D-N27), once SquadOps's
  runtime has its part of it. So whoever plans a launch looks first whether a session is open.
- **How the crew supervises a counted Campaign while Mother and Brett are stopped:**
  - **The deterministic services keep running and use no inference:**
    - the broker;
    - the watcher;
    - the launch worker, including approval by reply;
    - the deadline service;
    - the decision cards.

    They run as their own accounts, not as Mother's harness.
  - **Ripley's rulings and Dallas's reviews are cloud calls, bounded and queued.** They use no Spark
    inference, and they don't mutate the Spark, so the window admits them.
  - **What is lost while Mother is down is conversation, not supervision.** An owner message to her
    waits, and decision cards are still answered by reply.
  - Exercise C's pre-registration names this as its supervision arrangement.

### 2.9 Restart recovery and context continuity: Partial

- **What survives a restart today:**
  - the broker's and the watcher's SQLite;
  - `budget-watch`'s state;
  - the window flags;
  - the relay's history;
  - each role's Buzz core memory;
  - systemd restarting every role.
- **What is lost:**
  - every harness session;
  - in-flight turns;
  - until B0, messages sent across a dropped socket.

  Engineering continuity is "re-read GitHub and Buzz", which is a prompt.
- **1.0 work (N):**
  - B0;
  - durable work state (§2.1);
  - a restart drill per role, resuming from the tracking issue;
  - one Spark reboot with the crew up, in a window the owner chooses;
  - a backup of each role's non-secret state.
- **Done when:** exercise B's controlled interruption is recovered by the crew from the record, with
  no session's help.

### 2.10 Budgets, admission and economic sustainability: Partial (D-N6, D-N11, D-N13, D-N14, D-N24, D-N25)

**The ceiling.**
- **$150 a month of incremental cash stays the ceiling** through commissioning.
- **The Claude credits don't raise cash spending.**
- **The 3.0 workload's allowance is approved separately,** from measurements.

**The allocation.**

| Monthly | Cash, incremental | Promotional credits | Existing subscription |
|---|---:|---:|---:|
| Parker (Claude Sonnet 5.6) | 0 | up to 45 | — |
| Ripley (Claude Opus 5.6) | 0 | up to 75 | — |
| Dallas (GPT-6.2 Sol) | 25 | — | — |
| Lambert (the local model) | 0 | — | — |
| Ash (ChatGPT Plus) | 20 | — | — |
| **Total** | **45 of 150** | **100, shared** | The Max plan, which the owner holds anyway |

- **The $105 under the ceiling is contingency, not available spending.**
- **Ripley and Parker are paid from the credits since 2026-12-28** (D-N24), each with a workspace of their
  own and under the ledger. The credits are a condition of no release (D-N22).
- **The checks of Campaigns stay on the models and keys they had** (`runtime/campaigns/review.py`): Ripley's
  at OpenAI, so up to $6 of Ripley's $25 is cash, and Dallas's at Anthropic, so up to $6 of Dallas's comes
  from the credits. The totals above hold either way.
- **Ripley's and Parker's amounts add up to more than the credits** (D-N25), so that whoever has the work can use
  them. The ledger admits nothing that the $100 can't pay, and Anthropic's limit on the organization stops both.
  It counts each call at the company whose model it was, so a role that changes company within a month is counted at
  both, and one that goes to a local model keeps what it had taken from the credits.
- **No role switches automatically to a paid fallback.** A paid fallback (for example credit
  bought for Parker) stays inside the ceiling and needs the owner's explicit authorization.
- **Parker's amount is $45 since 2026-12-31** (D-N25). It replaces D-N14, which kept $70 until Lambert had been
  active for a billing cycle.
- **Lambert gets no paid allocation** (D-N26). The owner considers one only after she has been qualified on real
  batches, on evidence of her accepted outcomes, the review burden and actual throughput.

**Admission and reservation, before the work, not a threshold after it.** An after-the-fact
threshold is insufficient. The crew gets one budget ledger, reusing the broker's existing
reservation pattern: today a Campaign review reserves its call's cost before it is made, and never
refunds it (`runtime/campaigns/review.py`).
- **Per role and per accounting period.**
  - Claude roles: the calendar month too, because the credits' billing date is the 1st (D-N24). If that
    date moves, the credit billing cycle.
  - OpenAI roles: the calendar month.
- **It reserves before it admits.** An engineering item is admitted only when the ledger can reserve:
  - its expected implementation cost;
  - **its required independent review** (Dallas, and Parker for Lambert's code changes, D-N13).

  A Campaign is admitted only when the ledger can reserve **its gate rulings and its closing
  analysis** (Ripley and Dallas), as review allowances do today.
- **Priority: protected capacity first.**
  - **Dallas's remaining allocation is preserved before any further Lambert work is admitted.**
    Her own turns and her deployments cost nothing, but each of her changes to code needs paid reviews.
  - **Ripley's capacity for gate rulings and closing analyses is preserved before discretionary
    planning or architecture work is admitted.**
- **It tracks:**
  - allocations;
  - outstanding reservations;
  - in-flight work;
  - measured spend;
  - the provider's remaining balance as last read.
- **It applies to both kinds of spend:**
  - **dedicated Campaign review calls** (already reserved);
  - **ordinary harness usage.** A role's harness turns are counted against its item's reservation
    from the session logs. An item that exhausts its reservation stops and asks.
- **Spending fails closed.** How actual spend is read is D-N16 (§9.2).
  - **New metered work of any class** needs a trustworthy available allocation and a valid
    reservation. Unknown or stale spending state admits none. Classing an item as planned, a defect
    fix or maintenance never gets around admission.
  - **Admitted work continues** only inside a remaining reservation the ledger can show is valid.
  - **One protected allowance** covers supervision, a safe stop and recovery. It is explicitly bounded,
    reserved separately, and usable for nothing else.
  - **Expired, exhausted or unconfirmed credit isn't available.** Provider billing months and credit
    cycles are tracked apart.
  - **Concurrent reservations can't oversubscribe.** Every reservation goes through the ledger's
    single serialized writer.
  - **There's no automatic paid fallback,** and no role borrows another's allocation or credential. The credits
    that Ripley and Parker share are the one exception (D-N25), each still within an amount of their own.
- **Each metered turn is bounded before it runs, not detected after.** The harnesses don't take a
  per-turn dollar limit, so at N2 the ledger works out each role's maximum exposure per turn:
  - the turn limits it already has (rounds, wall clock, idle timeout);
  - its context size;
  - its price rates.

  The ledger reserves at least that much before admitting a turn. Any exposure left over is stated,
  and taken to the owner to accept.
- **Work classes (D-N19, `GOVERNANCE.md` §4).** The ledger reports spending by class. Technical
  debt, research and process proposals are discretionary: they are admitted only after the protected
  capacity and the planned work are reserved. **There is none until exercise A's figures are in**
  (D-N22). Their monthly share is set then, with the cadence. An item's holder never admits new items;
  whatever it finds goes to Ripley's backlog.
- **The proposed 80% threshold** stays only as a second safeguard.
- **Exhaustion still pauses automatically** (`budget-watch`, unchanged). A role resumes only:
  - after the applicable limit has actually reset (the provider's stated reset); or
  - after the credit refresh is confirmed.

  A pause for exhausted credit resumes from the billing date. `budget-watch` takes the 1st, which is the
  same day now. In the hours after the 1st begins, before the new credits have come, a refusal pauses the
  role for six hours at a time.

**Economic sustainability is measured, not assumed.** A crew that stays inside the ceiling by
stopping halfway through the month is not commissioned. From the first commissioning month, the
monthly reading reports:
- **Outcomes:**
  - cost per completed engineering issue;
  - cost per accepted pull request;
  - cost per independently verified Campaign increment.
- **Waste:**
  - the cost of unsuccessful attempts and rework;
  - context growth and compaction overhead.
- **Review:** cost and latency by role, including Parker's added review of Lambert's changes.
- **Throughput:** engineering and Campaign.
- **The Spark:** local inference utilization and contention.
- **Blocked time:** time lost to provider refusals and budget blocks.
- **Credits:** consumed, and expired unused.

**Four kinds of money are always reported apart:**
- incremental cash;
- promotional credits consumed;
- existing subscriptions;
- nominal API-equivalent value.

**A minimum viable operating cadence is set when exercise A closes** (D-N22; the gap-assessment gate
didn't set it) from observed costs and throughput. Examples:
- Campaign nights a week;
- engineering items a week;
- review latency.

The cadence must be sustainable through the month, alongside Campaign operations.

**The observation period is set at the same time,** the one that the monthly claim (G7) needs. It is a
representative stretch of operation, with real accepted outcomes, Campaign supervision, review
latency, rework, blocked time, contention and both kinds of spending. If commissioning doesn't span
enough of it, a short successful exercise isn't extrapolated into a monthly claim. The uncertainty
goes to the owner, and neither the budget nor Parker's allocation is changed on expected
productivity.

**Not a prerequisite for 1.0:** model routing, or a new inference architecture, unless the measured
economics show one is necessary.

**Also in this work:**
- One price table: `review.py` reads `crew/prices.yaml`.
- `token-report.sh` reads Claude Code sessions as well as Codex ones.

### 2.11 Institutional learning and knowledge retention: Partial (thin)

- **What exists:**
  - the generated canvases;
  - each role's core memory;
  - the maintainer references;
  - `docs/deviations.md`;
  - the evidence directories.
- **The gaps.**
  - The crew has no path for writing a lesson down.
  - **Much of what keeps the crew running is in Claude Code's private notes:**
    - the traps already paid for;
    - the deploy path;
    - account rules;
    - the Buzz rebuild procedure;
    - the history behind each manifest setting.
- **1.0 work (N).**
  - **Durable private notes move into `docs/runbooks/` and a lessons section,** and what is dropped
    is named (G10).
  - **Lessons about SquadOps go into SquadOps** by pull request: the rule, test or runbook the
    lesson corrects (squad-ops #3537).
  - **Lessons about the crew's own operation** are raised with the owner in `#nostromo`. The crew
    doesn't edit Nostromo.
  - **Learning isn't self-modification.** No role edits its own prompts, persona, limits, budgets or
    manifest; those are guardrails (D-N9). Capability work, such as research, is a discretionary
    work class under §2.10's admission.
- **Three kinds of learning, three paths:**
  1. **Acquiring and curating knowledge** is allowed within each role's existing authority and
     budget. This covers research findings, engineering lessons, failure patterns, review techniques,
     domain knowledge and recommendations backed by evidence.
  2. **A proposed engineering or process improvement** enters the governed backlog, through Ripley.
  3. **A change to operating instructions, authority or guardrails** stays the owner's.
- **A durable destination that already exists:** one crew-curated canvas on the relay, in a channel
  of its own, written by the crew and never generated over.
  - Each entry names its author, its date and its evidence, and is marked as an *observation*, never
    as adopted policy.
  - It survives restarts, as the relay's canvases already do, and every role can read it.
  - No new knowledge platform is added for 1.0.
- **Shown before graduation (G10):**
  - a lesson captured by one role;
  - found and used by another role;
  - reused after a restart, without being rewritten and without the original session.
  - **Ripley's analysis after a Campaign or an exercise** names any lesson, and its change becomes a
    tracked item.

### 2.12 Release preparation: Missing (D-N4, D-N12)

- **The interim arrangement (D-N4), in force until Lambert is commissioned, and the fallback if she
  can't be:**
  - **Ripley is accountable** for the cut record, "what the evidence does not cover", the SIP sweep
    and the ROADMAP entry.
  - **Ash** researches, and drafts the release notes and the package's reading.
  - **Parker** performs the engineering mechanics: cut steps 1–4 and 7, on a branch, by pull request.
  - **Dallas** reviews independently.
  - **The owner** keeps SIP promotion (step 5), the tag (step 6) and the public release.
- **After Lambert's activation:** the mechanics move from Parker to Lambert, and the drafts of the release notes from
  Ash to her. Every other assignment stays. She also requests SquadOps's deploys (§2.7).
- **No merge while a release is open:** it is one of the delegation's conditions.
- **Nostromo's own releases (D-N20)** follow [the release roadmap](nostromo-release-roadmap.md), with
  version tags and a changelog from 0.1. 0.1 to 0.9 each name capability shown against acceptance
  evidence this plan already asks for. `v1.0.0` is kept for the commit live at graduation.
- **Done when:** the crew prepares a 2.11.x release candidate with its evidence, by whichever
  arrangement is in force, and the owner tags it (G8).

### 2.13 The crew's half of the commissioning matrix

This is the crew's side of each row of 2.11 §4 and §5, keyed by its row number. It is read from the
broker's code at `18c5d09` and the live reading of §1. The live verification column is the gap
assessment's to fill, under the identity that will use each row. The rows are joined with SquadOps's
half in squad-ops #3531.

**How the crew reaches SquadOps.**
- **One broker** (`runtime/campaigns/service.py`). It is a Unix socket that knows each caller by uid,
  with no raw API pass-through.
- **Three `private_key_jwt` clients** in realm `squadops-local`:
  - `campaign-operations` → `campaign-supervisor` ("control");
  - `campaign-review` → `campaign-supervisor` ("review"), once the owner removes `operator` (below);
  - `campaign-evidence` → `campaign-triage` ("read").
- **Provisioning refuses any role but these,** on a client that exists as well as a new one, and never
  changes an existing grant.
- **The review client's `operator` role comes off.** It was granted before squad-ops #2837, which lets
  `campaigns:supervise` rule a Campaign cycle's plan gate. The owner takes it off both the service account
  and the scope mappings, while no Campaign is running (`docs/runbooks/campaign-control.md`). squad-ops
  #2760 stays open until fresh tokens show it gone.
  - **It isn't only unneeded.** SquadOps lets a supervisor answer an *escalated* plan gate only if the
    Campaign declares `plan_gate` in `unattended_resume`. A caller that is also an `operator` skips that
    check (measured 2026-12-21 on squad-ops `3740c9baf`: 403 without the role, 200 with it).
  - **So this changes one thing.** On a Campaign that doesn't declare it, an escalated plan gate waits for
    the owner, in SquadOps. Increment rulings and plan gates that aren't escalated work as before. What a
    Campaign delegates stays its own definition's to declare.
  - **The first Guided Campaign still checks it live** (squad-ops's matrix, row 21). The review client rules
    an increment and answers a plan gate, each accepted. If a plan gate escalates that the Campaign didn't
    delegate, the crew's answer is refused and the owner answers it.

**The routes this client calls** are the interfaces 2.11 §8 announces before a change merges:
- `POST /api/v1/campaigns`;
- a Campaign's `start`, `pause`, `resume`, `abort`, `package`, `lease` and `lease/release`;
- its `control-log`, `ledger`, `escalations`, `package` and `lease` reads;
- a cycle, its runs, and `POST …/gates/{gate}`;
- the artifact routes;
- a Project's `source-file`;
- `/health/host` and `/health/agents`.

| row | the crew's interface today | as whom | crew-side gap | stage |
|---|---|---|---|---|
| 1 Discover Projects and baselines | Not the API. A one-entry local registry, and `source`/`goals` at the integrated commit | read client; Mother, Ripley, Dallas | Read `GET /projects` and `/baseline` | Foundation |
| 2 Draft and validate a definition | `campaignctl draft`, a check that stores nothing. The owner approves the exact definition and budget. | Ripley or Mother; the owner | None on the crew side | Guided |
| 3 Deployed revisions | `campaignctl squadops-deploy`, from `/health/agents` | fixed read | Read the deploy record once served | Foundation |
| 4 Availability | `/health/host` | broker | `/models` and `/workers` not read | Foundation |
| 5 Create and launch | **Done.** A durable launch worker; one approval buys one Campaign | control client; Mother | Re-read against the 2.11 API | Guided |
| 6 Monitor | **Done for what is served.** The watcher polls every 60 s | read client | No logs (squad-ops #3536) | Guided |
| 7 Gate rulings | **Done.** A ruling is refused without Dallas's signed review bound to it by digest | review client; Ripley, Dallas | None | Guided |
| 8 Retries and repairs | None: SquadOps's rules | — | None | — |
| 9 Pause, resume, abort | **Done.** Resume only of the supervisor's own pause; a deadline service aborts at the cutoff | control client; Mother | None | Guided |
| 10 Outcome evaluation | **None.** Ripley judges Campaigns, not outcomes. | — | R1 (squad-ops #3535; the design is `docs/plans/2-11-held-out-evaluation-design.md`, for the gate). **Dallas is the accountable reviewing role**, subject to the gate's security design. **Custody is a deterministic crew-side custodian**, with its own Unix account holding the scenario files and the `outcome-reviewer` client key. Dallas triggers a registration or a play by digest and reads the outcomes, never the content, so held-out text never enters a model's context, a review comment or a thread. The runtime's "acted in the Campaign" check is per client. The crew records that its reviewing role also challenges gate rulings, and the owner rules on that at the gate. | Foundation |
| 11 Closing report and contribution | **Done** for the report. The contribution routes aren't called. | control, read; Mother, Ripley | None. A contribution command is deferred past 1.0, with squad-ops #3137 (D-N22) | Guided |
| 12 Failure → issue | Capability only, never used | Ripley | §2.4 | Foundation |
| 13 Deploy and verify | None | — | §2.7 | Foundation |
| 14 Recovery | Crew side only: systemd, plus durable broker, watcher, launch and deadline state | — | B0; §2.9 | Foundation |
| 15 Engineering issues | Capability only | Ripley | §2.1, §2.3 | Foundation |
| 16 SIP intake and ledger | None | — | Ripley authors amendments by pull request | Foundation |
| 17 Review and merge | Ripley, Parker and Brett hold write; Dallas can review | the four Apps | §2.6 | Foundation |
| 18 Deploy and roll back | None | — | §2.7 | Foundation |
| 19 Release | None | — | §2.12; Lambert after activation | Foundation |
| 20 Worker and engine recovery | By rule, none | — | None, if 2.11 §6 holds | — |
| 21 Credentials | Per role: a provider key, an App key and a Nostr key. The broker's three client keys. Two TensorFold labels. | each role; the broker | An inventory of lifetimes and renewers. Expired credentials aren't classified. #3's probe. | Foundation |
| 22 Budget and resources | Spending capped; isolation local-only | supervisor; broker | #1; §2.10's admission | Foundation |
| 23 Evidence access | Artifacts under `campaign-triage` | read client | squad-ops #3536 | Guided |
| 24 Context recovery | The API **plus the crew's own durable store**, never a model's memory | — | B0; §2.1; shown under B's fixture | Foundation |
| 25 Dependency maintenance | The crew's own pins | — | The weekly refresh pull request becomes a routine duty: Lambert after activation, Parker until then. Dallas reviews. | Foundation |

**N1's live reading, 2026-12-16.** The crew filled the live-verification column under N1's
read-only limits: Ripley wrote it, Ash read the code, and Dallas challenged it. Their result is
recorded verbatim, with its provenance, in
`infrastructure/spark/evidence/n1-crew-matrix-2026-12-16.md`. In short:
- **Working live:** only row 6's served surfaces. Broker caller Ripley read them through
  `campaign-evidence`. Row 6 stays partial, because task state and logs aren't served.
- **Not exercised:** the write rows, because N1 forbade writes. That covers rows 2, 5, 7, 9, 12,
  15, 16 and 19. A historical record isn't counted as a present-tense proof, and Ripley's reads
  don't certify Mother's caller allowlist.
- **Refused:** row 17. GitHub refused Ripley's App a read of branch protection, with
  "Resource not accessible by integration".
- **Missing:** rows 10, 13 and 18.
- **Row 21, issue #3:** squad-ops `main` at `e07f8251` merges the credentials file by label, and
  keeps the crew's own TensorFold labels. That is code evidence. A live `ensure` writes, so it was
  outside N1.
- **Gate item 6:** what is measurable today is review-job usage and reservations. Their retained
  reservations total $17.59, which is not a provider bill. Provider-billed cost and a representative
  throughput need an observation window and a reconciliation first.

### 2.14 Lambert's activation, and the Claude Max credits (D-N10 superseded; D-N11 to D-N14, D-N24, D-N26)

**Why it is proposed.**
- Lambert takes SquadOps's release engineering and its authorized deployments, on the local model that Mother and
  Brett already use (D-N26). Her own turns cost nothing, and no new infrastructure is needed.
- **Development and deployment come apart:** Parker develops, Lambert deploys, Brett verifies.
- **Graduation doesn't depend on her.** Parker is the fallback, for the release mechanics (D-N4) and for
  requesting a deploy (§2.7).

**What the credits are** (Anthropic's documentation, read 2026-12-10):
- **Amount:** $100 each billing cycle, into **one linked Console organization**. The link is
  permanent except through support.
- **Covered:** the API, and the Agent SDK and `claude -p` run with an API key.
- **Not covered:** interactive Claude Code, or anything under a plan sign-in.
- **Spending order:** included credits are spent first.
- **Expiry and refresh:** they expire each cycle, and refresh on the **billing date**.
- **Shared balance:** every covered use in the organization shares it, and workspace limits cap each
  part.
- **Auto-reload** refills only purchased credit, even while included credit remains.
- **When they run out:** requests are refused with "credit balance is too low", and nothing is
  charged to the plan.

**The funding design (D-N11, as amended by D-N24).** D-N11 asked for a new organization, made for the
crew alone. The owner's checks of 2026-12-27 found the credits already linked to the organization that
Dallas had run in since September, and only Anthropic's support can change a link. So:
- **The credits are used where they are.** Ripley and Parker get a workspace and a key there.
- **Nothing there charges by itself:** auto-reload stays off, and no credit is bought. That is a setting
  the owner keeps, and not a property of the organization, as D-N11 had wanted.
- **An organization limit of $100,** the credits of one cycle.
- **The credits are for Nostromo,** not for the owner's unrelated API experiments. Every user of the
  organization draws on the one balance, so another one is the owner's decision, with a workspace limit
  of its own first.
- **Workspaces, one key each, held in the role's own account:**
  - `nostromo-ripley`, at $75 (D-N25; $25 until 2026-12-31);
  - `nostromo-parker`, at $45 (D-N25; $70 until 2026-12-31);
  - `nostromo-dallas`, for Dallas's checks of Campaigns, at $6 once Dallas's other work has moved;
  - none for Lambert (D-N26).

**Validation.** What remains of revision 2's five probes:
1. **The promotional balance falls** after a turn of Ripley's, and the usage is attributed to
   `nostromo-ripley`. A successful request alone proves nothing. **Open:** the owner reads it on the
   Console's Billing page.
2. **The limits.** `budget-watch` recognizes the documented refusals for a workspace's limit, for the
   organization's and for a balance that is too low.
3. **The effective model** in the spend record is `claude-opus-5-6` for Ripley and `claude-sonnet-5-6` for
   Parker. **Open** until their first turns.

**Lambert's activation (D-N12, as amended by D-N26).**
- **She starts in two steps.** Requesting a deploy and drafting release notes write nothing to GitHub, so they don't
  wait for squad-ops's protection.
  - **Step 1, deployments and drafts, without a GitHub identity.** It needs:
    - her own account, and a key for the local model in it, verified by the isolation checks;
    - the broker's command and its two logins (#128);
    - the broker refusing her, shown live: verifying a deployment, requesting a rollback, and a commit that `next`
      doesn't hold. She has no way to authorize one: that is the owner's own login to SquadOps;
    - **the constitution amended by the owner,** in the pull request that activates her (`instructions.md`), because it
      wins over a persona;
    - **the same treatment as Mother and Brett in a counted Campaign,** where the broker stops the local roles by name
      and starts them again (`runtime/campaigns/host.py`, `install-campaign-control.sh`). If the owner settles for not
      engaging the crew instead (#1), that goes for all three.
  - **Step 2, writing to squad-ops, with her own App.** It needs:
    - squad-ops `main` structurally protected (§2.6);
    - her App and branch namespace, and **her effective permissions verified** by paired probes: her own namespace
      allowed; a push to `main` or `next`, another role's namespace, a guarded path and a merge refused.
- **She needs no credit validation,** and #122 no longer comes first.
- **Her role: SquadOps's release and deployment engineer.**
  - The build and release mechanics (§2.12), CI, dependency maintenance, and their tests and documentation.
  - Authorized deployments, requested through the broker (§2.7).
  - Development stays Parker's, with Brett on Task Cards. Bounded implementation, which D-N12 gave her too, isn't
    hers: Brett does it already, on the same model.
  - **Who does the rest of a deployment:** the owner authorizes the revision, Brett requests its
    verification, Mother coordinates it and requests a rollback, and Ripley decides a substantive technical question.
  - **Never:**
    - material architecture;
    - independent acceptance, or the verification of a deployment;
    - guarded paths;
    - merge authorization, or the authorization of a deployment;
    - SIP promotion or tagging;
    - held-out material;
    - Docker, or any other route to root on the Spark (D-N15). SquadOps's service builds;
    - Nostromo's own deployment (D-N9).
- **Her qualification uses real work from the owner's approved batches,** each item with explicit acceptance
  criteria, allowed paths and deterministic proof:
  1. a documentation or runbook change;
  2. a test, CI or dependency-maintenance change;
  3. a deployment of an authorized revision, verified through Brett;
  4. a release candidate's preparation.

  The third belongs to step 1, and the others to step 2.

  Measured: accepted outcomes, failed attempts, rework, review burden and cost, and whether a further user of
  the local model slows the squad, Mother or Brett. **Her assignment classes widen on that evidence, and paid
  inference isn't considered before it.**
- **Her review (D-N13).**
  - Dallas's review binds every merge, to the exact revision.
  - Parker also reviews her code changes, for model-family diversity.
  - The added review's cost and latency are measured. **More implementation capacity is not assumed
    to mean more throughput.** If review becomes the bottleneck, the evidence and the alternatives
    go to the owner. Review isn't silently weakened.
- **The manifest changes, made by reviewed pull request, not before:**
  - `harness: buzz-agent`, `provider: tensorfold`, `model: qwen3.8-27b-tf-nvfp4`, with its label, and the bounds on
    a turn and a session that Brett's work has shown to be needed;
  - `capability` and `capability_note` for her new role;
  - `budget_profile: local`;
  - her `github` block, in step 2;
  - `crew/capabilities.yaml`;
  - her persona, her line in Mother's roster, and the constitution. A test holds all of these to the same role.

**The resource figures, worded correctly.**
- At the caps, the crew's nominal allocation is about $145 a month at API prices: the $100 of credits that Ripley
  and Parker share, Dallas $25, and Ash's $20 subscription. Lambert adds nothing to it.
- **That is a combined nominal resource allocation, not demonstrated capacity or a measured
  productivity increase.**
- The one measured anchor is Ripley's session of 2026-10-01: 10.3M input tokens, 96% cached. On that
  profile, a session costs about:
  - $2.60 on Sonnet 5.5;
  - $5.20 on Opus 5.5;
  - $9.30 on GPT-5.6 Sol.

  These are estimates. The measurement is §2.10's monthly reading.

---

## 3. The named blockers, and the prerequisites of each exercise

| Item | Verdict | What closes it | Before |
|---|---|---|---|
| **B0** Communication reliability | **The first remediation** | §2.2's five conditions, not the rebuild alone | Any use of crew communication as evidence |
| **#56** Mother's context | Probably mostly fixed by #59; unmeasured | A bounded measurement | Exercise A; measured again through B |
| **#3** Crew TensorFold keys | SquadOps fixed its half (`e4a3d20d`, squad-ops #2980) | The live reconciliation probe through the running server, then close | Closing #3 |
| **#16** Review packets | Fails closed; would stall a night | All three items, with the campaign-sized log test | Exercise B |
| **#1** Counted isolation | Blocker | Its full acceptance criteria, with squad-ops #3541 | Exercise C. Its admission half comes before crew tests run on the Spark. |
| Held-out reviewing identity and custody | Approved in principle: Dallas | Its design, approved with D8 and R1 at the gate (squad-ops #3534, #3535) | Exercise C's pre-registration |
| Independent deploy and rollback | — | Demonstrated by the crew, failure and recovery included | The first exercise whose evidence uses it (rung 4, B onward) |
| Merge-delegation mechanics | — | The executor tested, grant disabled (§2.6) | Graduation |
| Structural governance | — | §2.6's controls, verified by negative tests | Ladder rung 1, and any new writing identity |

**Not blockers:**
- the README's test command and the stale crew-check copy, both done in #63 (N0a);
- #43, live links on cards: deferred past 1.0. The owner deferred it on 2026-11-02, and it waits on
  SquadOps recording each run's Prefect id or adding Campaign routes to its console. G11 carries
  it, with the owner named.

---

## 4. Reconciling the Operating Model and the Platform Spec (D-N8)

**The rule.**
- The Operating Model's Parts XI–XIII commissioned the crew for SquadOps 1.8. They are superseded
  by this plan.
- **No Operating Model provision is silently adopted.** One that isn't carried below stays
  *proposed* and doesn't govern the crew.

| Operating Model item | Here |
|---|---|
| P0: the six Platform Spec amendments | **Carried.** Applied at N11, with the stale 1.8 assumptions marked superseded in place |
| P0: two-lane `lifecycle.yaml` | **Adopted** (§2.1) |
| P0: seven contracts | **Three adopted** (Finding Record, Task Card, Change Evidence). Four remain proposed. |
| P1: `nostromo-mother` App | **Superseded** by D-N2's narrowly scoped App |
| P1: Ash and Lambert Apps | Ash: **none** (D-N7). Lambert: **adopted**, at activation (§2.14) |
| P1: non-author review rule | **Adopted and made structural** (§2.6) |
| P2: doctrine and personas | **Adopted:** the planning procedure and the lessons path. The rest stays proposed. |
| P3: synthetic contract runs, presence check | **Superseded** by the real ladder, and by B0's health signal |
| P4: interlock checks | **Adopted** as #1 |
| P4: self-approval refusal | **Adopted** as §2.6 |
| P4: budget exhaustion behavior | **Adopted** with §2.10's admission |
| P5: Commissioning A and B | **Superseded** by the ladder and exercise D |
| P6: delegation experiment | **Deferred past 1.0** |
| P6: reviewer challenge | **Adopted** (G6) |
| P7: 1.8 activation | **Superseded** by graduation |
| §43.1 #12 outcome classes | **Adopted as a record:** every attempt is classified PASS … SILENT_FAIL |
| §43.1 #14 zero silent failures | **Adopted, absolute** (G2) |
| §9 Ash as Science Officer | **Not adopted** (D-N7) |
| §10A Lambert's source manifests and education | **Deferred.** §10A.6's release-cut steps are adopted, through D-N4 and D-N12. |
| Bootstrap Plan WP-10 | **Superseded.** WP-7's open probes become G6 rows; WP-11 becomes §2.9 and the 1.0 tag |
| §55 OD-1 to OD-5 | Resolved by exercise evidence, or carried in the handover record |

**The conflicts N0b settles.** The rest wait for N11.

| Conflict | Settled by |
|---|---|
| The Constitution's version 0 mission | **Resolved.** Version 1.0, loaded by all six active roles on 2026-12-16 |
| Lambert's Navigator persona, and her line in Mother's roster | **Superseded** by D-N12, as amended by D-N26: SquadOps's release and deployment engineer (§2.14). Her unit is disabled, so nothing loads the persona. Mother does load the roster line, so until N3L she may still describe Lambert by her old role. Both texts change with N3L's manifest change. |
| The review client's `operator` role | **Open until the live correction is verified:** the owner takes it off in the realm, and fresh tokens show it gone (§2.13) |
| D-N17's interim control | **Interim, and named so** (§2.6). `main`'s ruleset (#92) covers its checks once the owner applies it; the owner's approval of each merge stands in for the non-author approval until the sessions have their own identity |

**What governs the crew** (G10, D-N19). The root `GOVERNANCE.md` is the governance map. It exists
from N0b, not only at graduation, so the crew works under it through the exercises. It holds:
- the documents and which one wins;
- the decision rights;
- the escalation rule and its record;
- the **maturity of each rule**: documented, adopted, enforced or verified. No rule is claimed above
  its evidence.

The Constitution (`instructions.md`) reaches version 1.0 beside it: the crew's stable values and
fundamental limits, with the mission set to SquadOps.

By N11, `GOVERNANCE.md` also lists every section of the Platform Spec, the Bootstrap Plan and the
Operating Model as one of:
- adopted;
- superseded (with what supersedes it);
- deferred;
- proposed.

Nothing is left ambiguous.

**What 2.11 requires of this repository** (its §8):

| Requirement | Section |
|---|---|
| Lifecycle state | §2.1 |
| Review hand-offs | §2.5, §2.6 |
| Context management | §2.2 |
| Resource coordination | §2.8 |
| Budget enforcement | §2.10 |
| Restart recovery | §2.9 |

---

## 5. Who owns what

**The roles, as they stand at 1.0:**

| Role | Responsibility |
|---|---|
| Ripley | Engineering leadership, planning and architecture |
| Parker | Primary implementation, and complex diagnosis |
| Lambert | SquadOps's release engineering and authorized deployments, after activation, on the local model |
| Brett | Local bounded implementation, and deterministic evidence |
| Dallas | Independent assurance, and the held-out reviewing identity |
| Ash | Research and context preparation, read-only |
| Mother | Orchestration and operational coordination |

**Nostromo builds** (here, reviewed by Dallas, merged by the owner):
- B0's tests, health signal and escalation;
- `crewctl work`;
- Mother's measurement;
- the planning procedure;
- the three contracts;
- Ripley's Finding Records;
- #1's crew side;
- the guard manifest and generated `CODEOWNERS`;
- the check of SquadOps's merge executor against §2.6 (D-N22);
- the broker's deploy command and its fourth client;
- the budget ledger and its monthly reading;
- restart drills, the reboot and the backup;
- the lessons path and the knowledge transfer;
- Lambert's activation;
- #3, #16 and #56;
- `GOVERNANCE.md` and the Constitution's 1.0 version.

**SquadOps builds** (generic, in 2.11):

| Issue | What |
|---|---|
| squad-ops #3531 | The matrix and its gate |
| squad-ops #3532, #3533 | The deploy route; the worker's first three parts (the rest left 2.11 on 2026-12-24) |
| squad-ops #3534, #3535 | Held-out custody; the reviewer's play |
| squad-ops #3536 | Evidence without a shell |
| squad-ops #3537 | The rules in the repository |
| squad-ops #3538 | Review identities and `main`'s protection |
| squad-ops #3539, #3540 | The ladder; the exercises |
| squad-ops #3541 | Counted isolation |
| squad-ops #3542 | The size ratchet |
| squad-ops #3543 | The 3.0 context |
| squad-ops #3544 | The handover record |

**Joint:**

| Item | SquadOps side | Nostromo side | Proven in |
|---|---|---|---|
| Counted isolation | The lease, the engine reading (#3541) | Transition checks and admission (#1) | C |
| The workspace | The test environment | Accounts, clones, admission; D-N15 | Rung 2 |
| Review and merge | `main`'s protection and the executor (#3538) | Dallas's review; the check of both against §2.6 | Rungs 1–4, D |
| Deploy and rollback | The route (#3532) | The broker command; the post-deploy read | Rung 4, B onward |
| The feedback loop | The evidence routes (#3536) | The Finding Record and the fix | D |
| The supervisor's authority | #2760, #3525 | The broker's clients | A |
| Held-out evaluation | Custody and the play (#3534, #3535) | Dallas's identity, out of the implementing roles' reach | C |
| The handover record | #3544 | §6's rows | Graduation |

---

## 6. The crew's graduation rows

**How the rows are read.**
- **They sit in the 2.11 handover record,** beside its scorecard.
- **The owner reads both, and authorizes once.**
- **Quantitative bounds are set at the gap-assessment gate,** from baselines.
- **Acts from outside the crew are reported in 2.11 §9's four classes,** never merged:
  - planned assistance;
  - unplanned intervention;
  - owner authorization;
  - emergency recovery.
- **A Claude Code session is a lane** in that count, in either repository.

| Row | Required | Joins scorecard lines |
|---|---|---|
| **G1** The 2.11 claim | Exercises A–D and the final demonstration passed | All of 2.11 §10 |
| **G2** No silent failure, no lane on the crew's side | Zero SILENT_FAIL. Zero unplanned interventions on the crew's side. An affected attempt was repeated after any remediation. | Interventions; silent failures; routine operations needing a lane |
| **G3** Durable state and restart | §2.1's done-when, and one Spark reboot recovered from the record | Context recovered; recovery shown |
| **G4** Counted isolation | #1 in full, before C | A counted Campaign's resources isolated |
| **G5** Communication and Mother | B0's five conditions. Mother's turns inside the gate's bound through B. Every silent-failure detection reached the owner. | Supervision latency |
| **G6** Governance is structural | §2.6's controls on both repositories, verified by negative tests. Every crew merge had a non-author approval on the merged commit. Dallas caught a planted defect. WP-7's attribution and credential-removal probes recorded. | Each review bound to the exact commit; unauthorized actions |
| **G7** Economic sustainability | Each month inside the $150 cash ceiling, read by the owner from provider records. Steady progress through each month, not front-loaded and then blocked. §2.10's measures reported, with the four kinds of money apart. The minimum cadence met. A measured forecast for 3.0. | The crew's spending; throughput, consumption and cost per accepted outcome |
| **G8** Release preparation | A 2.11.x release candidate with its evidence, prepared by the crew | A release candidate prepared by the crew |
| **G9** Planning | The crew's half of the matrix, with live readings, and an adopted 2.11.x patch plan | Routine operations needing a lane (rows 15, 16) |
| **G10** Knowledge and governance | Private notes moved or named as dropped. `GOVERNANCE.md` complete, with every rule at its evidenced maturity. Each non-blocking gap below *enforced* is closed or accepted by the owner; no invariant below can be accepted this way. The Constitution at 1.0, deployed and loaded by every active role. The lessons path shown (§2.11). The Platform Spec amended. README and canvases current. | The handover record's private-notes line |
| **G11** Open items | Every Nostromo issue closed or carried with its owner named. B0, #1, #3, #16 and #56 closed. | — |
| **G12** Delegation mechanics ready | The merge executor and the deploy command built and tested, with allowed and refused cases, production grant disabled | Deploy and rollback by the crew's own route |
| **G13** The owner's decision | Graduation. The 3.0 line handed over. `v1.0.0`. The delegation's bounds set. | The graduation decision |

**Lambert's qualification is reported, not required.** If she is active, the handover record carries
her measured outcomes. If she isn't, D-N4 carries G8.

**A row not met** is fixed with a new recorded attempt, or brought to the owner. "Accepted, with an
issue" is not a disposition for a routine operation, and there is no further lane-led minor.

**Four kinds of finding, kept apart at graduation:**
1. **Commissioning invariants.** An unmet invariant blocks graduation. The owner can change one only
   by explicitly amending the commissioning claim, recorded in both repositories through the shared
   matrix and handover record, never through an acceptance under G10. The invariants are:
   - independent evaluation kept separate from the work;
   - a non-author review of every crew merge;
   - approval bound to the exact revision;
   - structural merge protection on squad-ops;
   - counted-window isolation;
   - budget admission;
   - durable work-state recovery;
   - the crew's deploy and rollback;
   - the delegation's mechanics;
   - no routine operation that needed a lane.
2. **Quantitative thresholds,** set at the gap-assessment gate.
3. **Non-blocking governance gaps,** which the owner may accept under G10.
4. **Accepted residual risks,** each stated in the handover record. One example is Nostromo's
   interim merge control (D-N17), which isn't an invariant because no crew identity writes to
   Nostromo.

**Each attempt records its configuration,** in the handover record's attempt entry:
- the Nostromo release commit and the SquadOps revision deployed;
- the Buzz build;
- the model and provider pins;
- the guard manifest's digest and the effective governance settings;
- the role and identity configuration;
- the held-out scenario ids and digests;
- the budget state.

When a later change materially affects evidence already accepted, the affected claims are named and
only those tests or exercise parts are repeated; unrelated evidence stands. **The final
demonstration (N10) runs on the configuration proposed for handover,** so the integrated whole is
shown, not only its parts.

---

## 7. The order, coordinated with 2.11 §14

**A 2.11 step doesn't start until the Nostromo work in its row is done.** Each matrix row moves to
the crew when it passes independent commissioning.

**N0 splits in two:**
- **N0a, corrective maintenance already authorized,** independent of this plan:
  - the Buzz rebuild prepared by the merged PR #61, through `build-buzz.sh` and `rollout.sh` at an
    idle moment;
  - the README's test command;
  - retiring the stale crew-check copy.
- **N0b, work this plan's adoption authorizes:** everything else below, starting with B0's tests and
  health signal.

| # | 2.11 step | Nostromo work before or with it | Who | Stage |
|---|---|---|---|---|
| N0a | — | The Buzz rebuild; the README command; the stale copy | Claude Code | Corrective maintenance |
| N0b | 1. The gap assessment | B0's dropped-connection, replay and duplicate tests on the rehearsal relay, the health signal and the escalation. Nostromo `main`'s protection, verified in the isolated test repository. CI for the suite. `GOVERNANCE.md` and `AGENTS.md` (D-N19). **Done only when:** the Constitution's 1.0 version is merged, deployed and loaded by every active role, each role's launch log showing the release commit; and the conflicts that matter during commissioning are resolved or explicitly superseded. Those are the Constitution's version 0 mission, Lambert's Navigator persona and Mother's roster line (both inactive until N3L), the review client's `operator` role, and D-N17's interim control. The full document reconciliation stays at N11. | Claude Code; the owner (settings) | Foundation |
| N1 | 1. The gap assessment and its gate | **The crew's half of the matrix**, with live readings (Ash reads, Ripley writes, Dallas challenges). The answer to squad-ops #2760. The crew's baseline costs and throughput for the gate's item 6. #3's probe. The owner's pre-link checks (§2.14). | **The crew**; the owner | Guided |
| N2 | 2. The repair fixes and P0 | `crewctl work` with D-N2's App, with its authority checks and negative tests (§2.1). The three contracts. The budget ledger, with admission, reservation, failing closed and each turn's exposure bounded (§2.10). One price table, and Claude session reporting. The Claude credits aren't a condition of it (D-N22). | Claude Code; the owner (Console, App) | Foundation |
| N3 | 3. The groundwork | §2.6's structural controls on both repositories, with negative tests and a production readback. The guard manifest and `CODEOWNERS`. The workspace with lease admission (#1's admission half). D-N15's execution boundary. Implementing roles kept from held-out material. | Claude Code; a SquadOps lane (#3538); the owner (settings) | Foundation |
| N3L | Beside N3 | **Lambert's activation**, in two steps (§2.14). First deployments and drafts: her settings, her own key, the broker's refusals and the counted window's stop. Then, once N3's controls hold: her App, policy entry and permission probes | Claude Code; the owner (App, policy) | Foundation |
| N4 | 4. Rungs 1–3, then A | The engineering loop on real issues: Ripley files, Parker implements, or Brett on a card, Dallas reviews the commit, the owner merges, a lane deploys rung 3. #56's bounded measurement after B0. The broker re-read against the 2.11 API. The stand-in replaced. The delegation draft begun. Lambert's qualification items 1–2. | **The crew** | Guided; independent for A |
| N5 | 5. Cut 2.11.0 | The crew-side lines of the floor read | — | — |
| N6 | 6. Deploy and rollback; B's prerequisites | The broker's deploy command, with the crew's failed deploy, rollback and recovery: Lambert requests the deploy, or Parker if she isn't active (§2.7). Lambert's qualification item 3, if she is. #16. The restart drill, the reboot and the backup. Dallas's identity built for R1 and D8. | Claude Code; the crew demonstrates | Foundation, then guided |
| N7 | 7. Exercise B | Nothing built in the window. Mother measured; B0's signal live, with the times it detects and notifies recorded, and its automatic ntfy fallback exercised (the review of #89). | The crew | Independent |
| N8 | 8. Exercise C | #1 complete before C's pre-registration. Supervision as §2.8 describes. | Claude Code before; the crew runs C | Independent |
| N9 | 9. Rung 4, then D | Both deployed by the crew's route. The reviewer challenge. **The merge executor built and tested, grant disabled:** SquadOps builds it, and Nostromo checks it against §2.6 (D-N22). The delegation draft final, in SquadOps's handover record. | The crew; a SquadOps lane builds the executor before D | Independent |
| N10 | 10. The final demonstration | Nothing built. Run on the configuration proposed for handover. A 2.11.x release candidate (G8) and an adopted patch plan (G9). Ash reads the 3.0 context as it lands. | The crew | Independent |
| N11 | 11. The handover record and graduation | Knowledge transfer, and `GOVERNANCE.md` completed (G10). Open items (G11). Then the owner's decision and `v1.0.0`. | Claude Code (its last act); the owner | — |
| N12 | 12. The 3.0 plan | §8.1 | The crew | 3.x |

**Where the Spark's test copy falls** (D-N27, §9.8): between N5 and the deployment of SquadOps's batch 4. That batch is N9's
rung 4, and SquadOps's plan has it before exercise B, so its deployment comes earlier than N9's row suggests.

**Why Claude Code builds the guards:** the crew doesn't write its own guardrails. 2.11 D3 rules that
a lane works here by pull request, reviewed by Dallas. These are the guards:
- the interlock;
- the held-out boundary;
- the work-state writer;
- the budget ledger;
- the guard manifest;
- the deploy command.

The merge executor is a guard as well, and SquadOps builds it (D-N22). Claude Code checks it against
§2.6's conditions.

From N7, no Claude Code session builds anything during an exercise window.

**The critical path:** N0a → B0 → the work record and the ledger (N2) → structural governance →
rungs 1–3 → A → the deploy route → B → #1 → C → rung 4 → D → the final demonstration → graduation. The deploy route and R1's design (both
SquadOps's, ruled at the gate) are the steps most likely to set the date. **Lambert's activation is
off the critical path.**

---

## 8. After graduation

### 8.1 The first assignment: the SquadOps 3.0 plan

- **Ash reads:**
  - the 3.0 context (squad-ops #3543);
  - the SIPs and ledger rows it names;
  - the inherited backlog;
  - the handover record.
- **Ripley writes,** in SquadOps's plan form:
  - the claim;
  - the gap assessment;
  - the work packages and their dependencies;
  - the proving Campaigns and pre-registered evidence;
  - decisions, each with one recommendation.
- **Dallas challenges** it as an upstream review.
- **The owner adopts, amends or returns it.**

**Its budget** is a named allowance the owner approves when the assignment opens. It is sized from
G7's forecast, and admitted only after the Campaign reservations (§2.10).

### 8.2 The four kinds of act after graduation

| Kind | What it is |
|---|---|
| **Routine autonomous work** | Inside the delegation's bounds: through the merge executor and the deploy route, with no fresh approval |
| **Owner-reserved decisions** | Escalated with their evidence, never worked around (§0's list; guarded paths; Nostromo's deploys) |
| **Optional specialist consultation** | A Claude Code session, called by name for a named task by the crew or the owner, and recorded as such. It is not a lane, not a coordinator, not a merger or deployer, and doesn't write the 3.0 plan. It may review the plan when asked. |
| **Emergency recovery** | An act to stop harm. It is recorded, and it ends the attempt or the operation it interrupts. |

**The crew's basic operating mechanisms exist before graduation** (G12). A Claude Code session is
never needed to build what the crew needs to use its delegated authority.

---

## 9. Decisions

### 9.1 Ruled by the owner on 2026-12-10

| | Ruling | Where it landed |
|---|---|---|
| D-N1 | Approved: one shared graduation gate, one matrix, one explicit authorization. Nostromo 1.0 and 2.11 graduation are the same milestone. | §0, §6 |
| D-N2 | Approved with amendments: tracking issues, a dedicated App, the `crewctl work` writer. Idempotent, conflict-safe, an explicit holder, interrupted-transition recovery, canonical links, reconciliation. No workflow engine. A coordination record, not a second system of record. | §2.1 |
| D-N3 | Approved: Claude builds guards and integration; the crew does its own work. The stages are kept distinct. A remediation in independent commissioning means a new attempt. | §0, §7 |
| D-N4 | Approved as interim: Ripley accountable, Ash drafts, Parker does the mechanics until Lambert is commissioned, Dallas reviews, the owner promotes, tags and releases. It is also the fallback. | §2.12 |
| D-N5 | Approved with sequencing: structural merge restrictions before rung 1. The executor is designed, built and tested before graduation, with its grant disabled. Negative tests in an isolated repository. Four authorizations apart. | §2.6, §7 |
| D-N6 | Approved with requirements: the $150 ceiling kept. The credits don't raise cash spending. Cost and throughput measured. The 3.0 allowance approved separately. Stronger controls. | §2.10 |
| D-N7 | Approved: Ash stays read-only research and evidence preparation, and is used to save metered context. | §2.3, §5 |
| D-N8 | Approved: the 1.8 provisions superseded. Each provision adopted, superseded, deferred or proposed. One governance map. | §4 |
| D-N9 | Approved: the crew can't weaken its own controls. Guarded paths stay owner-controlled. Nostromo's deploys stay owner-authorized. | §2.6 |
| D-N10 | Superseded by D-N12. D-N4 is the fallback. | §2.12, §2.14 |
| D-N11 | Conditionally approved: the dedicated organization, $25 and $75 workspaces, no payment method, no purchased credit, no auto-reload. Pre-link checks. Option (c) under admission controls. **Amended by D-N24.** | §2.14, §2.10 |
| D-N12 | Approved after validation: Lambert as release and bounded engineer on Sonnet 5.5, subordinate to the existing leadership, qualified on real work, and not on graduation's critical path. **Amended by D-N26:** the local model, and deployment in place of bounded engineering. | §2.14 |
| D-N13 | Approved with monitoring: Dallas binds every merge; Parker also reviews Lambert's code; the cost and latency are measured; review is never silently weakened | §2.14, §2.10 |
| D-N14 | Approved: Parker's $70 kept for at least one complete measured cycle after Lambert's activation. **Replaced by D-N25.** | §2.10 |
| D-N18 | 2026-12-15: 1.0 is SquadOps only. Other Backspring projects are set aside for now; authority over SquadOps implies none over another project. | §0, `GOVERNANCE.md` §1 |
| D-N19 | 2026-12-15: the governance amendment, from the owner's governance and hygiene guidance as reviewed. Adopted: a root `GOVERNANCE.md` now, with decision rights and each rule's maturity (documented, adopted, enforced, verified); the Constitution at 1.0; the item fields and work classes in `crewctl work` and the ledger; a check on self-generated work; learning that isn't self-modification; an `AGENTS.md` for the sessions that change this repository. Not adopted: separate policy and contract files and schemas (the tracking issue and the writer's validation serve), and cross-project governance (D-N18). | §2.1, §2.10, §2.11, §4, G10 |
| D-N20 | Supported in principle on 2026-12-22, and adopted by the merge of PR #70: the evidence-based release roadmap, 0.1 to 1.0. A release is demonstrated capability, not merged work. Existing version markers establish no release. `v1.0.0` is the commit live at graduation. No graduation row is weakened, and Lambert is a prerequisite of none. | §2.12, [the roadmap](nostromo-release-roadmap.md) |
| D-N21 | Proposed on 2026-12-26, after a reading of Buzz's current releases. **Adopted by the merge of its pull request, and not before.** The harness that Buzz deleted stays for 1.0, and its layer is frozen. Its handshake patch is prepared before exercise B. `buzz-agent-host` isn't adopted in 1.0. The owner link is decided together with the next relay upgrade, which makes it. The Desktop rehearsal that needed a second macOS account is dropped. Live activity and Stop come after the link, as a launcher change of their own. Nostromo builds no Desktop listing, and posts no pull request status that Desktop shows. No graduation row or release condition changes. | §2.1, §2.2, §10, [the alignment note](buzz-1-0-alignment.md) |

**Placed by the owner's amendments, not separately ruled:**
- B0's acceptance (§2.2);
- the structural controls (§2.6);
- admission and reservation (§2.10);
- the exercise prerequisites (§3);
- the economic measures (§2.10, G7);
- Dallas as the held-out reviewing identity, subject to the gate's security design (§2.13 row 10).

### 9.2 Settled under the owner's delegation, 2026-12-10

On merging this plan the owner delegated the three remaining decisions ("figure out the rest on your
own"). Each is settled on the most restrictive option, and each stays the owner's to reverse.

| | Settled | Why | Owner action it needs |
|---|---|---|---|
| D-N15, the implementing roles' execution boundary for SquadOps's integration suite (before N3) | **No crew account joins `docker`, or any other route to root.** **The suite's result is read from SquadOps's CI,** which runs it on every push to a pull request that changes more than documents. There is no test runner of our own (D-N22, which replaces the constrained runner first settled here). **Amended by D-N27:** a role may also run the suite inside a test copy, and CI's result stays the one that counts. DEV-010 stays as it is for editing and pushing, recorded as reconciled on that basis. | SquadOps's integration suite starts Postgres, Redis and RabbitMQ as containers (`scripts/dev/ci_integration_services.sh`). On the Spark, the `docker` group is root-equivalent (PR #17), so granting it would make every implementing role root on the box that holds every key. | None |
| D-N16, how the budget ledger reads actual spend (before N2's ledger) | **No admin credential on the Spark.** The live ledger reads each role's own session logs (`token-report.sh`, extended to Claude) at the price table's rates. The owner reconciles it monthly against the Console and the OpenAI dashboard. A log gap, or a month not reconciled, makes the state stale, and stale state refuses discretionary work (§2.10). A read-only usage credential is taken up later only if a provider offers one scoped that narrowly, read before it is chosen. | Both providers' usage APIs need an organization-admin credential, which shouldn't sit on the box the crew runs on. | A monthly reconciliation, about 10 minutes |
| D-N17, who gives the non-author approval on Nostromo's own pull requests (before N0b's protection) | **No crew App on this repository** (the scope in §0: the crew has no clone of Nostromo and no App on it). The approval is the owner's. The author is a separate identity for Claude Code sessions, so the owner isn't approving their own pull request. Dallas still reviews lane pull requests as 2.11 D3 names, by reading the public pull request; that review is advisory, not GitHub's approval. **Until the identity exists:** `main` requires the suite and forbids force-pushes and deletion, and the owner's approval of each merge stands in for the non-author approval. That control is **interim**, and never reported as equivalent to an enforced one (§2.6). At graduation it is replaced, or accepted as a stated residual risk (§6). | The plan's earlier recommendation, Dallas's App with `pull_requests: write`, would give a crew role a GitHub hold on the repository that holds its own guardrails, which the owner's scope ruling rules out. | Creating the Claude Code sessions' identity: one org-owned App with `contents: write` and `pull_requests: write` on this repository only, excluded from any bypass. **Scoped to Nostromo only.** Any identity for the squad-ops lanes is squad-ops #3538's separate decision, and no credential spans both repositories. |

### 9.3 Ruled by the owner on 2026-12-25 (D-N22)

Seven rulings, when this plan was reconciled with the backlog.

| | Ruling | Where it landed |
|---|---|---|
| 1 | The Claude credits are a condition of no release. Dallas's $25 counts as cash until they are linked. (They are: D-N24.) | §2.10, §7 (N2) |
| 2 | No discretionary work until exercise A's figures are in. The cadence and the observation period are set when A closes. Mother's bound: at most one summarizing handoff in a thread, and no message of the owner's unanswered. | §2.2, §2.10 |
| 3 | SquadOps builds the merge executor, and Nostromo checks it against §2.6's conditions. The delegation draft is kept in SquadOps's handover record, and Nostromo writes no second one. | §2.6, §5, §7 (N9) |
| 4 | The sessions' own GitHub App (D-N17) comes before release 0.3. | [The roadmap](nostromo-release-roadmap.md) |
| 5 | No test runner of our own. The integration suite's result is read from SquadOps's CI. (A role may also run it in a test copy: D-N27.) | §9.2 (D-N15) |
| 6 | The crew's contribution command is deferred past 1.0, with squad-ops #3137. | §2.13 (row 11) |
| 7 | A paid review call that a restart cut off may be made once more: only after a restart, once, and with its cost reserved again in full. Any other paid call is never repeated. | #103 (row 3), not built yet |

**At the gap-assessment gate, with measurements, not now:**
- whether a crew client is granted `box:operate` for the counted-window lease (squad-ops #3541;
  §2.8);
- the scorecard's bounds;
- the minimum cadence, which the gate didn't set: when exercise A closes (D-N22);
- the reservation sizes;
- the held-out and deploy designs.

**At graduation:** the delegation's bounds.

### 9.4 Proposed on 2026-12-27 (D-N23)

**Adopted by the merge of its pull request, and not before. Amended by D-N28 (§9.9),** which follows SquadOps's revision
4: rows 1, 2, 5 and 8 below, and the last paragraph. For squad-ops, §2.6 follows the change
control that the owner approved there on 2026-12-22 (`docs/plans/2-11-change-control-design.md`, revision
3). Nostromo's own controls don't change, and neither do G6, G12 or the invariants in §6. **None of it is
set on squad-ops yet:** each setting waits for the owner's word there. 0.3 still needs them made and read
back.

The roadmap's conflict 6 lists eight differences, and one more:

| | Settled | What holds the control |
|---|---|---|
| 1. Who approves a change to `main` | As SquadOps has it. The crew's changes need Dallas's approval and, through exercise D, the owner's | G6 asks for a non-author approval on every crew merge, and `change control` requires it on the exact commit. Lanes' changes: the first point below |
| 2. Who merges | The lanes too, until the handover | No identity of the crew's can merge, before the handover or after it. A crew change that a lane merged would still need both approvals |
| 3. While a release is open | The plan's condition stays | The built executor has to refuse it before the grant is switched on (#131) |
| 4. Material architecture | Stays the owner's | Dallas approves none before the owner has. It is a rule for the reviewer and not a program's, and the plan had nothing stronger |
| 5. Where the executor is, and who builds it | In SquadOps's owner-only repository, built by SquadOps (D-N22) | No model runs in it or reads its key. The owner ends the grant alone, or suspends its App |
| 6. What its record holds | What SquadOps's design names | The merge commit and the deployed revision are read from GitHub and from the deploy record (#131) |
| 7. The operator branch check | Goes once `change control` is required, and not sooner | The new check is stricter. It reads who pushed each commit by the account's number, and every path. The old one passes any branch without a role's prefix |
| 8. When a writing identity is added | The rule stays for the crew's. The lanes' come sooner | A lane's identity may do less than the owner's account, which it replaces |
| A rollback that restores a backup | Needs the owner's approval, each time | Stricter than the plan was |

**Two points are narrower than the plan was, and the merge accepts them:**
- **A lane's change on an unprotected path has no second approval until the handover,** by the owner's
  ruling for squad-ops of 2026-12-21, and a change of the owner's own never has. *Recommended: accept it.*
  Neither is a crew merge, which is what G6 reads, and the lanes' ends at the handover.
- **An approval that is withdrawn counts until the check has run again,** by SquadOps's estimate usually
  under a minute. A merge made with its script, or by the executor, reads a fresh state first. One made by
  hand on GitHub's page doesn't. *Recommended: accept it.* Until graduation the owner makes or approves
  each merge of the crew's.

**One is the owner's to settle before 0.3, and this amendment doesn't settle it.** The design's first step
limits the vendors' Apps to named repositories, squad-ops and the owner-only ones not among them. Until
then no repository there is the owner's alone, and the check's own code and policy could be written by an
App. On 2026-12-22 the owner decided to keep ChatGPT's connector on all of the organization's repositories
(`GOVERNANCE.md` §1). *Recommended: limit it as the design says.* Whether it keeps its access to Nostromo is
a separate choice.

### 9.5 Ruled by the owner on 2026-12-28 (D-N24)

**The question:** "Should I prepare the switch with Ripley on Opus 5.6 at $25, Parker on Sonnet 5.6 at $70,
and Dallas on GPT-5.6 Sol at $25?" **The owner:** "yeah let's do it". It replaces the raise of Dallas's limit
to $50 from the credits, which the owner ruled on 2026-12-27 and which was never merged (#164).

| What was found | What follows |
|---|---|
| The plan is Max: $100 of credits a cycle, and what is left at its end expires | Work that was cash comes from the credits: $95 of them |
| The credits are linked already, to the organization that holds `nostromo-dallas` | No new organization. D-N11's dedicated one is dropped. Two new workspaces, with a key each |
| Auto-reload is off, and no credit was bought | Nothing charges by itself. The owner keeps it so |
| The next payment is on the 1st | Anthropic's calendar-month limits and the credits' cycle line up to within a day |
| Dallas reviews Ripley's and Parker's work, and has to be on another company's model | Dallas moves to GPT-5.6 Sol as the two move to Claude |
| Batch 1's work since 2026-12-27, 10:28 pm ET, at the new models' prices: cash falls from $12.04 to $2.77, and the total from $13.78 to $7.49 | An estimate: the same tokens, which another model wouldn't use exactly |

**What it doesn't change:** each role's monthly amount, the bound on one turn (Ripley $5, Parker $10, Dallas
$4), what each may do on GitHub, the checks of Campaigns, and Dallas's place as reviewer of every merge.

**What is new in how the two work:**
- Claude Code would load squad-ops's `CLAUDE.md` by itself. That file is for the owner's AI sessions: it says to
  branch from `main`, to merge and to deploy, which no role may. The launcher turns the loading off, and Claude
  Code's own memory with it. Codex loads neither, so the two work as before. **Dallas had both on Claude, and
  has neither on Codex.**
- Claude Code would sign their commits and pull requests as the owner's AI sessions do. The launcher turns that
  off, because any act of a session counts against the crew during independent commissioning (§0).
- If the API refuses a role its model, the turn fails. Claude Code would otherwise choose another one.

**Open:** the reading of the falling balance, and the first turns on real keys
([the runbook](../runbooks/model-switch-2026-12-28.md)).

### 9.6 Ruled by the owner on 2026-12-30 and 2026-12-31 (D-N25)

**The question** came from the owner, after batch 2 had cost about $31: "What else can we do to save money? This
type of spend is really not sustainable." **The rulings:** "yes, prepare the PR with both and run the test reviews"
(the two changes of model and cache), and "yes, run the test reviews and add the caps", after the owner had set the two
limits in the Console. Adopted by the merge of this section's pull request.

| Ruling | Why |
|---|---|
| Dallas moves from GPT-5.6 Sol to GPT-6.2 Sol | Dallas is what the crew costs in cash. Batch 2's tokens cost $9.99, and $3.26 at the new model's prices. Two past reviews were repeated with it: $0.53 instead of $1.84, both with the right verdict |
| Anthropic keeps Ripley's and Parker's sessions for an hour, not five minutes | 34% and 42% of their cost was context written a second time after a longer pause. About $3.30 a batch, estimated |
| Ripley up to $75 and Parker up to $45, out of the same $100 | At $25, Ripley's limit allows about two batches a month, and leaves most of the credits unused. No cash is added. It replaces D-N14 |

[The evidence](../../infrastructure/spark/evidence/cost-per-batch-2026-12-31.md) has the measurements, the two reviews,
and the other models that were compared.

**What it doesn't change:** Ripley stays on Opus 5.6 and Parker on Sonnet 5.6, both at medium effort. Dallas stays
on another company's model than theirs, and reviews every merge as before. The bound on one turn stays, and so do the
models that check Campaigns.

**Where this is going (the owner, 2026-12-31):** all development on local models, with the paid ones for design, dev
lead and adversarial review. Not yet: the crew is to run by itself first, and the local model isn't strong enough for
the main development. So Parker's $45 is expected to shrink.

**Open:**
- the installed Codex doesn't know GPT-6.2 Sol, and runs it with its fallback settings. A Codex that knows it needs a
  newer adapter, which our harness refuses (D-N21);
- the saving from the one-hour cache, which the next batch will show;
- Ripley's checks of Campaigns are still on GPT-5.6 Sol, and Dallas's on Opus 5.5. Both can move with the next change to
  the Campaign broker.

### 9.7 Directed by the owner on 2026-12-31 (D-N26)

**The direction:** "amend D-N12 to use the existing local Qwen model through buzz-agent instead of paid Claude
inference. Lambert should own release engineering and deployment execution for SquadOps next, operating from the
stable Nostromo environment." It adds: "Keep execution deterministic through the existing deployment broker.
Preserve all authorization and separation-of-duty controls", "Avoid introducing new infrastructure or delaying
crew graduation", and "Qualify Lambert through real batch work before considering any paid inference." The direction had
Dallas verify deployments. The owner changed that the same day: "I don't think we need a paid review for a deployment;
we could have Brett verify everything came up properly". Adopted by the merge of this section's pull request.

| Who | What, for SquadOps |
|---|---|
| Parker | Development |
| Lambert | The build and release mechanics, and requesting authorized deployments of `next` |
| Brett | Requesting the verification of each deployment and rollback, and reporting its result |
| Dallas | Reviewing every change before it is merged, as now. No part in a deployment |
| Mother | Coordinating operations, and requesting a rollback |
| Ripley | Substantive technical decisions |
| The owner | Authorizing each named revision until graduation, and every rollback that restores a backup |

**Why Brett can verify:** the verdict isn't his. SquadOps's service reads every container's image, files, migrations and
health against the commit, by code that the deployed revision can't change (SIP-0119 §3.6), and it refuses a
verification from the client that deployed. When the result is `not_matched`, Mother requests the rollback, and Ripley is
asked only if there is something technical to decide.

**What it costs:** the normal path takes no paid turn. Parker as the fallback takes one, and so does a question for Ripley.

**What it doesn't change:** the four authorizations (§2.6), the two deploy clients bound to distinct callers (§2.7),
D-N13's two reviews of Lambert's changes, D-N15 (no route to root), D-N9 (Nostromo's own deploys), and every row of §6.

**How four points were read, each the owner's to correct:**
- **"SquadOps next":** the branch `next`, where a batch runs before `main` takes it (§2.7).
- **"Without delaying graduation":** Parker stays the fallback for requesting a deploy. Graduation needs the crew's own
  deploy and rollback (§6), and would otherwise wait for Lambert.
- **"Parker owns development":** Lambert no longer does bounded implementation. Brett does, on the same model.
- **"The existing deployment broker":** the crew's broker exists, and SquadOps's deploy service is in service. The broker's
  command on it isn't built (#128). Until it is, a lane asks that service for each deploy, as now.

**Open:** whether the local model is good enough for this work, and whether a third crew role on it slows the others.
Her qualification answers both.

### 9.8 Ruled by the owner on 2026-12-29 and 2027-01-02 (D-N27)

**On 2026-12-29** the owner accepted SquadOps's design for a test copy (squad-ops SIP-0120, §3.9), and amended the ruling
of 2026-12-25 with it: a builder may also run the integration suite inside a test copy. CI's result stays the one that
counts, and the crew still builds no test runner of its own.

**On 2027-01-02** the owner wanted the Spark's test copy ready before batch 4, so that the crew goes through the whole
sequence on the first deployment of its own, and had the order settled with the SquadOps session. Both sessions agreed on it
that day:

| order | what | waits for |
|---|---|---|
| 1 | Exercise A, then the 2.11.0 release. Nothing of the Spark's test copy comes into it | The owner's go for the exercise, and squad-ops's change control (squad-ops #3538) |
| 2 | The rest of squad-ops #3913: `next` is deployed with the runtime's part in it, by SquadOps's own session. Then the login to the live realm, a key for each builder, and one real change that a builder takes through a test copy | The cut, and the owner's yes to each |
| 3 | Batch 4: the crew tries all of `next` in a test copy, the owner sees that and authorizes, Lambert requests the one deployment, and Brett its verification | 2, and the look at the way back (below) |
| 4 | The crew's demonstration of a failed deployment, a rollback and a recovery (§2.7), then exercise B | 3 |

- **What was tried is bound to the commit.** The owner authorizes one exact commit, and only a record of a test copy that
  ran that commit, on a clean machine, counts for it. A commit added to `next` afterwards needs a new try. On the Spark the
  host itself records which commits were sent to a machine, and any account there can read that. So when step 2 is built, a
  program compares the two, and nobody has to take a role's word for it.
- **If step 2 is late,** the owner decides whether batch 4 waits. SquadOps's session advises that it doesn't: each push to
  `next` already starts a test copy on GitHub, with one scripted cycle.
- **Why the demonstration comes after batch 4:** it starts from an ordinary deployment that was verified, and needs two
  verified revisions to go back to, which batch 4 leaves. A planned failure is also the riskier of the two: in SquadOps's
  own demonstration the rollback failed, and SquadOps was down for almost four hours (squad-ops #3892).
- **The look at the way back, before batch 4's deployment is requested.** If that deployment goes wrong, Mother's rollback
  is a first use too. So she reads, and changes nothing:
  - `deploy-current`: the revision in service is verified. It is the one that a rollback of batch 4 returns to, so
    `known_good` counts here. `rollback_returns_to` names the one before it until batch 4 is deployed;
  - SquadOps's written procedure (its `docs/ops/deploy_recovery.md`). **The broker has no command that shows it.** That
    small, read-only one is built before batch 4;
  - whether a migration in batch 4 says `-- rollback: restore`. A rollback then needs the owner's authorization, so the
    owner hears it before they authorize the deployment.
- **How the demonstration is done is open.** SquadOps's script for it needs rights that no role gets: `sudo`, Docker, and the
  account that owns the deploy's folder. So either the owner does those acts, or the crew shows a smaller form: an
  equivalent controlled failure, a rollback and a recovery. SquadOps's session looks for a failure that takes none of these
  rights (squad-ops #3532). The owner chooses when it comes up.
- **Where it stands:** the host's side is installed on the Spark since 2027-01-01, and its proof held, 312 of 312. Until
  step 2 is done, the crew can't open a session.
- **Who gets a key:** the builders who open a session, and SquadOps's session had planned for two. Ripley proposes which,
  and who tries all of `next`, best a role that didn't write most of the batch. The owner approves each key. Reading the
  evidence needs none.
- **What each such account needs from us:** an SSH key pair made in that account, whose private half never leaves it, and
  the two settings that SquadOps's `docs/ops/engineering_sessions.md` §1 names. How the crew is told to use it is a change to
  its prompts, made with step 2 by reviewed pull request.
- **What a test copy can't show:** anything about a model or a prompt, because the answers in it are recorded. The batch's
  application build stays on the real deploy.
- **What it doesn't change:** the four authorizations (§2.6), who asks for a deployment (§2.7), and D-N15's rule that no crew
  account gets a route to root. In a test copy a role administers only the throwaway machine.

### 9.9 Ruled by the owner on 2027-01-02 (D-N28)

**The ruling,** in SquadOps's session: "yes, I approve #3961 with no new apps". It is revision 4 of SquadOps's change
control (`docs/plans/2-11-change-control-design.md` §7), and amends 2.11's D10. Changes have gone through the branch `next` in
batches since 2026-12-27, and the check as first designed judged changes into `main` alone, so it would never have
judged one of the crew's. §2.6 follows revision 4, adopted by the merge of this section's pull request.

| | Before (D-N23) | Now |
|---|---|---|
| What the owner approves | Each of the crew's merges, through exercise D | Each batch into `main`, and each crew change to a protected path |
| What a crew change needs to enter `next` | The check didn't look at `next` | Dallas's approval on the exact commit and, on a protected path, the owner's too |
| The check's home | An App and a repository of its own | squad-ops itself, run from `main`'s copy. No App, no key, no repository of its own |
| The lanes, until the handover | An App for each | The owner's account, as now |

**Why G6 and the invariants of §6 are no weaker:**
- Every crew merge still has an approval by somebody other than its author, on the exact commit, and the check requires it.
- No crew change gets into a deployment or into `main` without the owner: each deployment and each batch needs their word.
- No crew identity can merge. Read on GitHub on 2027-01-02: only the owner's account may push to or merge into `next` and
  `main`, and the limits hold for administrators too.

**Two things are given up, and the merge accepts them:**
- **A crew change on an unprotected path enters `next` on Dallas's approval alone.** *Recommended: accept it.* The owner
  sees it in its batch, whose result lists each change, its author and who approved it.
- **Until the handover GitHub can't tell the owner from a lane,** because the lanes work under the owner's account. So
  "the owner approved this batch" rests on a rule until then. *Recommended: accept it.* It ends at the handover, when the
  lanes' machines are signed out.

**What it settles in D-N23:** the vendors' Apps had to be limited before the check's own repository was the owner's alone.
That repository isn't made, and SquadOps reads that no vendor's App covers squad-ops. Which repositories ChatGPT's connector
sees besides, Nostromo among them, stays a separate choice of the owner's.

**Open: the merge executor,** as SquadOps's session described it on 2027-01-02. One was built for revision 3, and tried on a
scratch repository on 2026-12-27, where all 49 attempts held. It merges into `main`, and reads its grant from the repository
that isn't made. The version for revision 4 doesn't exist yet: into `next` alone, on `change control (next)`, with its grant
in the policy's variable. Two points are the owner's, and SquadOps's session brings them:
- **Where it is kept,** and how its key stays out of reach of whoever can write there.
- **Whether the adapted version is tried on a scratch repository before graduation,** with an App of its own. That session
  would rather make the try the first step of the grant. That loosens what both plans ask for, so **until the owner decides,
  G12 and §2.6 stand:** built, tested and off before graduation, with allowed and refused cases on GitHub.

Neither is needed for the exercises, the 2.11.0 cut or batch 4.

**Not in force yet.** The check is in review (squad-ops #3962), and each setting waits for the owner's word. Exercise A
waits for it (§9.8).

---

## 10. What this plan leaves out, on purpose

Graduation needs none of these:
- the delegation experiment, and Brett's further qualification;
- a GitHub Project board, contract schemas, and a Measurement Steward;
- Lambert's source-manifest and education system;
- live links on cards (#43);
- an operator console. The owner's Continuum is where one would go, as a plugin, when a need exists;
- crew-to-crew direct messages, and the NIP-OA profile fix;
- a move to `buzz-agent-host`, and a listing of the crew in Desktop before Buzz releases its own way
  to list agents that run on a server (D-N21);
- model routing, or a new inference architecture, unless the measured economics show one is needed.
