# Nostromo 1.0 commissioning plan: the crew takes over SquadOps engineering at 3.0

**Status: DRAFT for the owner's adoption and for outside review, 2026-12-10. Not adopted.** Nothing
here is built, granted or placed until the owner adopts it. Each decision in §9 has one
recommendation.

- **Where it comes from:** the owner's direction of 2026-12-10. Nostromo is to take primary
  engineering and operational leadership of SquadOps from 3.0. Its commissioning plan runs in
  parallel with the SquadOps 2.11 plan (squad-ops PR #3523, draft revision 5, 2026-12-08) and is
  coordinated with it.
- **What it reads:**
  - the Platform Spec, the Bootstrap Plan and the Operating Model;
  - the manifests in `crew/`, the campaign broker and the runtime;
  - this repository's open issues;
  - a live reading of the Spark, taken 2026-12-10 (§1).
- **What it does not do:** redesign the architecture. Buzz, systemd, the per-role accounts, GitHub
  Apps, the broker and its signed decisions all stay. Every item below reuses something already
  built or designed. Where a design exists, the plan names it and builds it. Where none exists, the
  plan names the gap and the smallest thing that closes it.
- **Vocabulary:** the *crew* is Nostromo's roster, the *squad* is SquadOps's agents, and a *team* is
  Buzz's grouping. The 2.11 plan says "the operator's crew" because SquadOps names no crew
  (squad-ops SIP-0115 §10e); this repository says "the crew". Issue numbers are this repository's
  unless written `squad-ops#n`.

**The claim, drafted:**

> **Nostromo 1.0: the crew is SquadOps's primary engineering and operating lead.**
> - It plans, builds, reviews, tests, merges under delegation and deploys SquadOps changes, and runs
>   and supervises SquadOps Campaigns, inside the owner's authority and budget.
> - Its state, its context and its budgets survive a restart, a working night and a month.
> - A Claude Code session is a specialist the crew or the owner calls on for a named task. It is no
>   longer a required coordinator.

**One gate, not two.** SquadOps 2.11's handover and Nostromo 1.0 are the same event. The 2.11
handover record (its §8) carries this plan's gate (§6) as a section, and the owner's one
authorization does three things:
- hands the crew the 3.0 line;
- marks Nostromo 1.0;
- grants or withholds the standing merge delegation.

**The first assignment after graduation:** the crew authors and proposes the SquadOps 3.0 plan (§8).

**This is the last Claude-led commissioning effort.** Claude Code sessions build what §7 assigns
them and stop at the gate. After it they are specialists (§8.2).

**What the claim is not.**
- **Not a transfer of owner authority.** Intent, scope, material architecture, security
  boundaries, spending, external release and every owner-reserved act in Operating Model §13 stay
  the owner's.
- **Not a reliability claim.** The exercises show the crew can do each thing under stated
  conditions, as the 2.11 plan says of its own.
- **Not more crew.** No role is added and Lambert stays deferred. Nothing the Operating Model
  defers (§43.3) is pulled forward. Every item passes the test "does this make the crew more
  trustworthy, or is it just more crew?"

---

## 1. Where the crew stands (live reading, 2026-12-10)

| What | Reading | How it was read |
|---|---|---|
| Release | `18c5d09` (main), live since 2026-11-11. No Nostromo commit since. | `/opt/nostromo/state/releases.jsonl` |
| Roles | Mother, Ash, Ripley, Dallas, Parker, Brett active since 2026-12-06 10:55. Lambert disabled. | `crewctl status` |
| Spark mode | `development`. No budget pause recorded. | the mode file; `state/budget/` |
| Campaign control | Broker and watcher running; launch, advance, review and window timers waiting | `systemctl list-units 'nostromo*'` |
| **Buzz runtime** | **Still `0cc63fe3`, built 2026-09-28.** PR #61 prepared the rebuild to `cc28660`, and it was never run. | binary timestamps and `buzz-build.sha256` |
| Tests | 538 passed, 2 skipped, through `uv run python -m pytest`. **The README's `uv run pytest` fails at collection** (`No module named 'runtime'`). | run 2026-12-10 |
| squad-ops `main` | Required checks only. **0 approving reviews required, no restriction on who merges.** | `gh api …/branches/main/protection` |
| Crew rights on squad-ops | Ripley, Parker and Brett hold `contents: write` and `pull_requests: write`. Their rulesets guard their own namespaces, not `main`. | `crew/manifest.yaml`; the live rulesets |
| Crew path check | `nostromo crew checks` is gone. The generic `operator branch checks` (squad-ops #2975) replaced it, with its policy in an admin-only repository variable. **This repository's copy under `infrastructure/github/squad-ops-check/` is stale.** | the squad-ops workflows; required checks |
| Nostromo `main` | **Unprotected**: no protection and no rulesets | `gh api` |
| Campaigns | Crew-supervised ShelfNote Campaigns 1–6, 2026-11-01 to 11-03. Both 2.10 certification attempts were supervised by a SquadOps lane, not the crew (2.11 plan §1). | PR history; the 2.11 draft |

**Two readings matter most:**
- **The Buzz runtime gap is live.** On 2026-11-11 every role had received nothing since its
  2026-11-05 start (PR #61). The cause is the replay gap across a dropped socket that block/buzz
  #8653 fixes, and the crew still runs the binaries without that fix. A crew that can go deaf for
  six days without noticing can't lead anything. This is the first blocker (§3).
- **The owner's control of a merge is a convention.** "Merge to main is owner-reserved" (Operating
  Model §13 #11; 2.11 D10) is enforced by prompts. Going by GitHub's rules, a crew App with
  `contents: write` could merge any green pull request. This is not probed, because the probe is a
  real merge. A standing delegation (§2.6) is meaningless until the default is structural.

---

## 2. Assessment of the twelve areas

**Status words:**
- **Implemented:** built and running.
- **Partial:** built in part, or built and not shown working at the needed scale.
- **Designed:** specified in a governing document, not built.
- **Missing:** neither.

**Owner of the work:**
- **N:** Nostromo, this repository and the Spark's crew side.
- **S:** SquadOps, generic and naming no crew.
- **J:** joint, with an interface on each side.

| # | Area | Status | Owner | Blocks |
|---|---|---|---|---|
| 1 | Durable engineering work-item state | Designed (Operating Model §23–25), not built | N | Exercise B |
| 2 | Mother's context and orchestration reliability | Partial | N | Exercise A |
| 3 | Independent engineering planning and backlog | Partial: Campaign drafting only | N | The gate |
| 4 | Campaign-to-framework feedback loop | Partial: manual | J | Exercise D |
| 5 | Role-bounded implementation, verification, review | Partial | J | Ladder rung 1 |
| 6 | Standing merge delegation and release governance | Designed (Operating Model §12.1, §22), not built; default unenforced | J | Ladder rung 1 (structural default); the gate (delegation) |
| 7 | SquadOps deploy and rollback interfaces | Read only; deploy and rollback missing on both sides | S then J | Exercise B (2.11 D7) |
| 8 | Spark coordination and counted-window isolation | Partial (#1) | J | Exercise C |
| 9 | Restart recovery and context continuity | Partial | N | Exercise B |
| 10 | Provider budgets across concurrent workloads | Partial | N | Exercise B; the gate |
| 11 | Institutional learning and knowledge retention | Partial: thin | N | The gate |
| 12 | Release preparation while Lambert is deferred | Missing | N | The gate |

### 2.1 Durable engineering work-item state: Designed, not built

- **What exists.**
  - Campaign state is fully durable. SquadOps owns it. The broker's SQLite holds approvals,
    receipts, launches, review jobs and deadlines (`runtime/campaigns/core.py`), and is backed up
    on upgrade.
  - Engineering state exists only implicitly: squad-ops issues and pull requests, plus one Buzz
    thread per item in `#squadops-dev`.
  - `crew/lifecycle.yaml` is a list of 17 state names. Nothing reads it except a test of the names.
  - Platform Spec §14 requires that lifecycle state never live only in Mother's memory, and that a
    restart not erase it. Nothing enforces that today.
- **The design that exists.** Operating Model §23–25:
  - two lanes (feature, fix);
  - one tracking issue per item **in this repository**, with state and lane labels;
  - only provenance labels on squad-ops;
  - recovery by listing the open tracking issues.
- **A contradiction to settle.** The README's "open decisions" names squad-ops issue labels as the
  candidate store. That is what Operating Model §25 rejects, and squad-ops now names no crew
  (SIP-0115 §10e). This plan takes §25's design (D-N2).
- **1.0 work (N).**
  - Make `crew/lifecycle.yaml` the two-lane table of §24, with its transitions.
  - Add one deterministic writer: a `crewctl work` subcommand, so that no model edits labels by
    hand. It opens, moves and closes a tracking issue, refuses an illegal transition, and records
    the actor.
  - It writes under an identity that holds `issues: write` on this repository only. Mother has no
    GitHub App today (Operating Model §45 lists `nostromo-mother` as not started). The identity is
    D-N2.
  - No GitHub Project board (deferred by Operating Model §43.3) and no workflow engine (Bootstrap
    Plan §16.5).
- **Done when:** every engineering item of the ladder and of exercises B and D has a tracking issue
  whose history matches the squad-ops record. A role restarted mid-item resumes from that issue
  alone (§2.9).

### 2.2 Mother's context and orchestration reliability: Partial

- **What exists.**
  - The mechanical Campaign work is off the model. Launch, advance, watch, the decision cards and
    the canvases are deterministic services (`docs/campaign-execution-harness.md`). That is the
    main reliability lever, and it works.
  - PR #59 (2026-11-03) gave Mother `session_policy: thread` and `max_turns_per_session: 6`, and
    stopped her reading the 29 KB runbook whole. Before it, one Campaign night ran 10 summarizing
    handoffs and lost 36 minutes.
  - Her fixed load is about 30 KB:
    - `base-mother.md`, 8 KB;
    - her persona, 9.7 KB;
    - `instructions.md`, 11.8 KB;
    - plus the last 12 channel messages (buzz-acp's default; `context_message_limit` is not set).
  - The usable window is about 53k tokens of 65,536.
- **The gap.**
  - #59's effect was never measured, so #56 is still open.
  - There is no deterministic orchestration for *engineering* work. Routing, hand-offs and "who
    holds this item" would fall to Mother's prompt, which is exactly what Operating Model §8 and
    §35.2 say must be extracted into scripts.
  - The Buzz replay gap (§1) makes every role, Mother included, unreliable across a dropped
    connection.
- **1.0 work (N).**
  - Rebuild the Buzz binaries (§4, B0).
  - Measure Mother's turns, then decide on #56 (§3).
  - Set `context_message_limit` explicitly.
  - Keep engineering routing out of her prompt: `crewctl work` (§2.1) holds the state and names the
    next holder. Mother announces and nudges. She is not the record.
  - The Operating Model §8 presence check (who is up and who is paused) is a read of `crewctl
    status`, which exists, not a new script.
- **Done when:** in exercise B, Mother's turns are measured from her harness log, and every handoff
  and every lost turn is on the record under the threshold the owner sets at the gate (proposed: no
  more than one summarizing handoff per thread, and no lost owner message).

### 2.3 Independent engineering planning and backlog: Partial

- **What exists.**
  - Ripley drafts Campaigns from a plain-language goal (`campaignctl draft` and `propose`;
    `drafting.py`). Dallas challenges, and the owner approves by reply.
  - Ripley's persona gives her the squad-ops ROADMAP and plan authoring (Operating Model §4).
  - Ripley's analyses are signed and stored.
  - There is no backlog store, no ranking and no planning procedure beyond the persona.
- **The evaluation gap.**
  - Plan authoring is frontier work (`maintainer-work-archetypes.md` type 12). The evaluation
    framework deliberately leaves it out of its benchmark (§2). The only check in the record is the
    owner's review.
  - The first assignment after graduation is a plan, so the gate must contain a plan the crew wrote
    and the owner adopted.
- **1.0 work (N).**
  - **A written planning procedure,** reusing SquadOps's own plan conventions:
    - grounded in the record;
    - every deferral an issue (`maintainer-interface-handoff-contracts.md` T10; lessons F1);
    - decisions each with one recommendation;
    - a "decisions under delegation" section (T13).
  - **The reading goes to Ash** (subscription, read-only, no lease). **The writing goes to Ripley**
    (metered). **The challenge goes to Dallas** (contrasting family). This is the division the
    owner agreed on 2026-10-03 (Operating Model §35.5).
  - **The backlog is squad-ops's issues and milestones.** SquadOps already holds them, with its
    ledger. The crew adds no second backlog. Its ranking is a section of a plan, not a store.
  - **Two rehearsals, both real work** (§6, G9):
    1. the crew's side of the 2.11 gap assessment (2.11 §0 and §3);
    2. one 2.11.x patch plan, authored by Ripley and adopted by the owner.

### 2.4 Campaign-to-framework feedback loop: Partial (manual)

- **What exists.**
  - The watcher's closing record and Ripley's signed analysis.
  - `campaigns/defects/*.md`: two defect drafts, written by hand by an assistant session.
  - `drafting.unmerged_work`: a stand-in for the signal SquadOps now serves
    (`GET /api/v1/projects/{id}/unintegrated-increments`, squad-ops #2920, 2026-11-04).
  - Ruled: platform gaps found by a Campaign are drafted by Ripley and filed on the owner's say-so
    (`plain-language-campaigns.md`, "Decided").
- **The gaps.**
  - **No evidence path without a shell.** A diagnosis reads container logs, the database's play
    records and a worker's log on the MacBook. That is the 2.11 plan's §3 row 6 and §5 "Evidence
    readable without a shell" (S).
  - **No crew identity has ever filed a squad-ops issue in this loop.** Ripley's App has
    `issues: write`.
  - **A contradiction:** Operating Model §17 has Mother open the Finding Record on squad-ops, and
    §25 gives her no squad-ops write.
- **1.0 work.**
  - **N:** Ripley files the Finding Record (Operating Model §17) as a squad-ops issue under her
    App, after Dallas's challenge, and on the owner's say-so until the gate.
  - **N:** replace the `unmerged_work` stand-in with SquadOps's route. It is a read under
    `cycles:read`, which the broker's evidence client holds.
  - **S:** the evidence routes 2.11 §5 lists, under the read-only triage role.
  - **J:** exercise D is the proof.

### 2.5 Role-bounded implementation, verification and independent review: Partial

- **What exists.**
  - One Unix account per role, with 77 isolation checks.
  - Four GitHub Apps (Ripley, Parker, Brett, Dallas). Dallas holds no content write.
  - Branch rulesets for all seven roles on squad-ops.
  - The generic operator branch check, required on `main`.
  - For Campaigns, Dallas's review is bound to Ripley's exact ruling by digest, and the broker
    verifies every signed decision (`core.py:gate`, `decisions.py`). This is the strongest control
    the crew has.
- **The gaps.**
  - **For engineering work, review is a prompt.** squad-ops `main` requires no approving review, so
    nothing makes "Dallas reviewed this exact head" a precondition of a merge.
  - **The Bounded Task Card** (Operating Model §16) does not exist in any form
    (`maintainer-interface-handoff-contracts.md`, last section).
  - **There is no crew checkout with SquadOps's test environment.** 2.11 §5 row 1 calls for one,
    scheduled away from a Campaign's window.
  - **DEV-010:** Ripley and Parker run with no harness sandbox.
  - **Stale:** this repository's staged crew check.
- **1.0 work.**
  - **J, the review binding:** a merge requires an approving review, by an identity other than the
    author, on the merged head. Dallas's App holds `pull_requests: write` and can give one. How
    `main` enforces it is a SquadOps setting, decided with 2.11 D10 (D-N5).
  - **N:** three contracts only, as templates under `docs/contracts/`:
    - the Finding Record (§17);
    - the Bounded Task Card (§16);
    - Change Evidence (§18).

    The other four of the seven (Operating Model §15.1) wait for a need.
  - **J, the crew's workspace:** Parker's and Brett's clones get SquadOps's regression and
    integration environment. Admission to run heavy tests goes through the same lease as inference
    (§2.8). SquadOps supplies the environment, and the crew supplies the accounts and the admission.
  - **N, housekeeping:**
    - retire `infrastructure/github/squad-ops-check/`;
    - keep the crew's intended `OPERATOR_BRANCH_POLICY` as a non-secret record here, for the owner
      to apply. Today's live policy refuses Dallas, which fails closed and is correct.
  - **N:** re-read DEV-010 before Parker runs SquadOps's suite in his own clone.

### 2.6 Standing merge delegation and release governance: Designed, not built

- **What exists.**
  - The design: Operating Model §12.1, §22 and §47 Q16. A Standing Delegation in a file names a
    class of change and its conditions. Mother merges only on a recorded approval with every job
    green.
  - SquadOps's lanes each merge their own changes on green through `safe_merge.sh` (2.11 §5).
  - 2.11 D10: through the ladder and exercise D, every crew merge is the owner's approval, given on
    the pull request. A standing delegation is decided at the handover, on what was shown.
  - For Nostromo itself, the owner says "merge" and a Claude Code session merges and deploys
    (`docs/runbooks/deployment.md`). Nostromo's `main` is unprotected.
- **What this plan adds, without redesign.**
  1. **The default becomes structural before ladder rung 1 (J).** Only the owner, or the
     delegation's identity, can merge to squad-ops `main`, and an approving non-author review on
     the head is required. Which GitHub setting does this, and how the lanes' own `safe_merge.sh`
     flow lives with it until the handover, is SquadOps's to design. It is generic: it names no
     operator.
  2. **The delegation is a file, then a grant.**
     - `docs/ops/standing-delegation.md` (Operating Model §22) is written during the ladder.
     - It names its classes: documentation, test-only, and small fixes with a loaded check
       (ladder rungs 1–3).
     - It names its conditions:
       - Dallas's approval on the exact head;
       - every required check;
       - no release open;
       - no guarded path;
       - a reading after deploy.
     - It names the evidence that granted it.
     - The owner grants it, or not, at the gate (2.11 D10).
  3. **Who presses merge under the delegation.** Operating Model §12.1 names Mother, who has no
     GitHub identity. The broker pattern already holds a credential no model reads, and acts only on
     a verified, signed, bound record. A merge executor on that pattern is the smallest extension:
     it checks the delegation's conditions and merges. **It is designed in this line, and built only
     if the owner grants the delegation** (D-N5). No model ever holds a merge-capable token.
  4. **Nostromo's own `main` is protected (N, the owner's setting):** required checks, and a
     review by a non-author. **Guarded paths stay owner-merge after 1.0, under any delegation**
     (D-N9):
     - `crew/manifest.yaml`, `crew/budgets.yaml`, `crew/allowlist.yaml`;
     - `runtime/campaigns/auth.py` and the broker's role checks;
     - `infrastructure/spark/bin/launch-role.sh`;
     - the systemd and polkit files;
     - the rulesets;
     - this repository's review policy.

     The crew never widens its own guard.
- **Release governance** is in §2.12.

### 2.7 SquadOps deploy and rollback interfaces: missing beyond reads

- **What exists.**
  - The crew reads which SquadOps revision is live (`campaignctl squadops-deploy`, PR #58).
  - The broker's writes are Campaign and gate calls only.
  - On SquadOps's side, deploy is `rebuild_and_deploy.sh` from a lane's shell. **No framework
    rollback is documented** (2.11 §3 row 13, "the largest gap").
  - Nostromo's own deploy and rollback are implemented (`nostromo-release.py`: read-only releases,
    `current`/`previous`, a rollback that respects the merge gate).
- **1.0 work.**
  - **S:** 2.11 D7 designs the deploy route, its record, a rollback shown live, and a way to try a
    change outside production. They are the owner's to rule before any is built.
  - **J:** once D7's route exists, the broker gains one command on it, with the existing pattern:
    - a role check (Parker requests, or Mother for a routine redeploy);
    - a signed decision bound to the merged commit;
    - a recorded receipt;
    - a post-deploy read through `squadops-deploy` and the loaded-check reading.

    No crew role gets a shell on SquadOps's side.
  - **Until D7's route exists:** a SquadOps lane runs rung 3's deploy on the crew's request, as 2.11
    §5 rules. It is recorded as a dependency, not counted as an intervention.

### 2.8 Spark coordination and counted-window isolation: Partial (#1)

- **What exists.**
  - The `development`/`counted` mode file, with local launchers exiting 75 in counted mode.
  - The broker's exclusive window:
    - it takes the SquadOps lease;
    - stops Mother and Brett and proves them quiescent;
    - keeps them down across a reboot;
    - closes 60 seconds before the lease expires.
  - Shared inference for ordinary Campaigns.
  - On SquadOps's side, the box-level operator lease now exists (squad-ops #3099 and #3100, closing
    #2287, 2026-11-15). A lease taken beside a counted roll is recorded as an intervention, and the
    roll isn't counted.
- **The gap: #1 as written.** The guard covers only local inference.
  - The cloud-backed roles can still mutate a repository or run tests on the Spark during a counted
    window.
  - A return to development takes no lease.
  - Nothing records the engine and memory reading.
- **What changed since #1 was filed:** the generic lease interface it asks SquadOps for exists. The
  work left is the crew's integration.
- **1.0 work (J, mostly N).** #1's acceptance evidence, unchanged:
  - counted entry refuses while crew work mutates or runs tests;
  - development entry holds the lease;
  - admission is coordinated with transitions;
  - restart, reboot, expiry and concurrency each fail closed with evidence;
  - commissioned on the Spark with paired allowed and refused cases.

  The admission point for heavy crew work (§2.5's workspace) is the same gate. **The crew never
  stops the squad's engine to stop its own inference** (#1).
- **Done when:** #1's evidence is recorded, before exercise C (the counted certification attempt).

### 2.9 Restart recovery and context continuity: Partial

- **What survives a restart today:**
  - the broker's and the watcher's SQLite;
  - budget-watch's state, re-applied at start;
  - the window flags;
  - the relay's history;
  - each role's Buzz core memory;
  - systemd restarting every role.
- **What is lost:**
  - every harness session (buzz-acp keeps sessions in worker memory, with no `session/load`);
  - every in-flight turn (a restart cancels it);
  - every message sent while a socket was silently dropped, until the Buzz rebuild.

  Engineering continuity is "re-read GitHub and Buzz" (`instructions.md`), which is a prompt.
- **Recorded, never shown:** a Spark reboot with the crew up (Bootstrap Plan §18.1), and a
  Spark-side backup of the roles' state (§18.5). A reboot's GPU device step needs the owner (2.11
  §3 row 14).
- **1.0 work (N).**
  - The Buzz rebuild (B0).
  - Durable work state (§2.1).
  - A restart drill per role, resuming from the tracking issue (Operating Model §43.1 #3).
  - One Spark reboot with the crew up, in a window the owner chooses.
  - A backup of each role's non-secret state (Bootstrap Plan §18.5). This means the clones'
    unpushed work and Buzz core memory. Keys keep their existing encrypted backup.
- **Done when:** exercise B's restart (2.11 §6, "a restart is recovered inside the window") is
  recovered by the crew from the record, with no session's help.

### 2.10 Provider budgets across concurrent engineering and Campaign work: Partial

- **What exists.**
  - Provider-side hard limits: Parker $70, Ripley $25, Dallas $25, and ChatGPT Plus $20 fixed for
    Ash, against a $150 ceiling.
  - `budget-watch` pauses a role at refusal and resumes it at reset.
  - Campaign review allowances are owner-approved and immutable, at most $25 and 60 calls each,
    reserved per call and never refunded.
  - `token-report.sh` covers the Codex roles.
- **The gaps.**
  - **One allowance, two masters.** Ripley's $25 now has to pay for gate rulings *and* plan
    authoring *and* Finding Records. Parker's $70 has to pay for SquadOps implementation. Nothing
    divides a month between Campaign and engineering work. A paused Ripley stalls both.
  - **Prices moved.** `gpt-5.6-sol`'s promotion ended 2026-11-21 (`crew/prices.yaml`). Every review
    reservation now doubles, and no month has been measured at the new price.
  - **Measurement is incomplete.**
    - Dallas's spend is not measured on our side.
    - Subscription refusals (Ash) are not classified by `budget-watch`.
    - `review.py` keeps a second price table beside `crew/prices.yaml` (lessons C4:
      derive a fact the system holds; never restate it).
  - **No monthly reading against `crew/budgets.yaml`.** No code reads that file.
- **1.0 work (N).**
  1. **One price table:** `review.py` reads `crew/prices.yaml`.
  2. **A monthly reading** per role, from the providers' own records, as the 2.11 scorecard's
     spending row requires. The owner reads it; the crew posts it.
  3. **A split that needs no new machinery.** Campaign review allowances stay the owner's
     per-Campaign grant. Engineering work runs on what is left. A role whose month-to-date reaches
     a threshold the owner sets (proposed: 80%) stops taking new engineering items and says so.
     Gate rulings keep priority, because a stalled Campaign wastes the squad's night.
  4. **A forecast before the gate:** December's measured spend, at current prices, scaled to the
     3.0 workload. The owner sets the ceiling from it (D-N6). This plan does not guess the number.

### 2.11 Institutional learning and knowledge retention: Partial (thin)

- **What exists.**
  - Generated canvases (`#nostromo`, `#squadops`, the live Campaigns canvas).
  - Each role's Buzz core memory.
  - The static maintainer references (`docs/specs/maintainer-*.md`).
  - `docs/deviations.md`.
  - The evidence directories.
- **The gaps.**
  - There is no path by which the crew writes a lesson down. The crew cannot merge here, and core
    memory is per role and invisible to the others.
  - **Much of what keeps the crew running is in Claude Code's private notes, not in this
    repository.** Examples:
    - the traps already paid for;
    - the deploy path;
    - which account a session uses;
    - how to rebuild Buzz safely;
    - the history behind each manifest setting.

    This is the 2.11 plan's "what a lane knows that the repository doesn't say", on Nostromo's side.
- **1.0 work (N).**
  - **Move what is durable from the Claude Code sessions' notes into `docs/runbooks/` and a
    lessons section here, and name what is dropped.** This is the precondition for Claude stepping
    back (G10).
  - **The crew writes lessons by pull request.** A lesson is a change to the rule, prompt, test or
    runbook it corrects, written in place and dated (lessons C1, F2), not a diary.
  - **After a Campaign or an exercise,** Ripley's analysis names any lesson, and the change that
    carries it becomes a tracked item (§2.1).
  - **Not built:** no retrieval system, and no education or source-manifest system (Operating Model
    §10A stays deferred with Lambert).

### 2.12 Release preparation while Lambert is deferred: Missing

- **What exists.**
  - Lambert is the designed Navigator (Operating Model §10A.6, §10A.6a). She owns the cut
    sequence's steps 1–4 and 7, never step 5 (SIP promotion). Step 6 (the tag) is the owner's go.
  - She is deferred: no ACP harness, and her unit is disabled (manifest, 2026-10-03).
  - The Operating Model records no deferral and names no fallback.
  - No release, changelog or cut code exists here.
  - Nostromo has no tag and no release.
- **The assignment while she is deferred (D-N4).** Bring no one back, and reassign by the cost of
  being wrong (`maintainer-work-archetypes.md` type 14):
  - **Ripley is accountable:** the cut record, "what the evidence does not cover", the SIP sweep and
    the ROADMAP entry.
  - **Ash drafts** the release notes and the package's reading from closed work. This is read-only,
    and Ash's subscription pays for it.
  - **Parker runs the maintainer scripts** on a branch (the guarded steps 1–3, L+), opens the pull
    request, and Dallas reviews the release record.
  - **The owner keeps** step 5 (promotion) and step 6 (the tag), as now.
  - **No merge while a release is open** (lessons E1, G1): it is one of the delegation's
    conditions.
- **Nostromo's own releases:** 1.0 is the first tag (`v1.0.0`, on the gate's commit). Later
  releases follow the same assignment, with a changelog kept from that tag.
- **Lambert's return** is a separate owner decision. It opens when a Gemini harness speaks ACP
  again. Nothing here waits for it.
- **Done when:** the crew prepares one 2.11.x patch's release from start to finish, and the owner
  tags it (G8).

---

## 3. The four issues named as possible blockers

| Issue | Verdict | Why | What closes it | Before |
|---|---|---|---|---|
| **#1** Counted-window isolation | **Blocker** | Exercise C is counted. Without #1, a cloud role's test run or a stray inference could share the box with a measured roll, and the result could not be trusted. | #1's own acceptance evidence (§2.8). SquadOps's lease, its half, exists now (#3099, #3100). | Exercise C. Its admission part comes before ladder rung 3, when crew tests first run on the Spark. |
| **#3** Crew TensorFold keys survive reconciliation | **Not a blocker. Verify and close.** | SquadOps fixed it: readers take the `squadops` line by label, and rotation rewrites only that line (`e4a3d20d`, 2026-10-24). The hand path for an operator key is documented (squad-ops #2980, closing #2286). | #3's last acceptance line: a probe through the running server that authenticates Mother's and Brett's labels after a reconciliation. Run it at the next idle switch, then close. | Exercise A |
| **#16** Review packets: margin, Dallas pre-check, per-tick rebuild | **Blocker for unattended nights only.** It fails closed, so nothing unsafe happens. | Exercise B runs 8–12 hours across increments. Item 1 makes later plan gates park on `evidence_size_hold`. Item 3 can park a Campaign mid-review on a transient refusal, after a paid call. Either is a stalled night. Item 2 wastes a paid Ripley call. | All three, as #16 specifies, with the campaign-sized log test | Exercise B |
| **#56** Mother's context fills almost at once | **Blocker until measured.** Probably mostly fixed. | #59 shipped the fixes: a session per thread, rotating after 6 turns, and no whole-runbook reads. Nobody measured them, and the Buzz replay gap clouds any reading taken before the rebuild. | Measure her turns over one Campaign after B0 (a table like #59's). Close, or take the next step: a smaller `context_message_limit`, or a lighter persona. | Exercise A |

**Not named, and a blocker:**
- **B0, the Buzz runtime rebuild** (§1). PR #61 prepared it, and it is heavy CPU on the Spark, so it
  waits for the squad's cycles to be idle. It comes before anything else.

**Not blockers, and in the plan anyway:**
- the README's test command (§1);
- the stale crew-check copy (§2.5);
- #43, live links on cards. It needs SquadOps's Prefect and console ids, and is deferred past 1.0.

---

## 4. Reconciling the Operating Model's outstanding commissioning work

The Operating Model's Parts XI–XII commission the crew for SquadOps **1.8**. SquadOps is at 2.10.
Most of that work never ran (§45, status 2026-09-23). Its gate (§43.1) is still the right shape.
This plan carries each piece forward, replaces it with a 2.11 exercise that tests the same thing
on real work, or drops it by name.

| Operating Model item | Status | Here |
|---|---|---|
| P0: the six Platform Spec amendments (§1.3) | Not applied. The spec still describes Herdr, OpenCode Brett, Ash and Lambert on the Mac, and a single ladder. | **Carried.** Applied in one documentation pull request at N9, with the stale 1.8 assumptions the Operating Model itself carries (Ollama, one resident engine, "never concurrent", Herdr) marked superseded in place |
| P0: the two-lane `lifecycle.yaml` (§23–24) | Not started | **Carried** (§2.1) |
| P0: `contracts/`, seven contracts (§15) | Not started | **Three carried** (Finding Record, Task Card, Change Evidence). Four wait for a need. |
| P1: the `nostromo-mother` App | Not started | **Replaced** by D-N2's identity, scoped to issues on this repository |
| P1: Ash and Lambert Apps | Not started | **Dropped for 1.0.** Ash stays read-only research (D-N7). Lambert is deferred. |
| P1: non-author review rule | Not verified, and not in force | **Carried and made structural** (§2.5, §2.6) |
| P2: doctrine in `instructions.md` (§32.2), personas | 7 personas exist; doctrine not added | **Carried** with the planning procedure (§2.3) and the lessons path (§2.11) |
| P3: synthetic contract runs, presence check | Not started | **Replaced.** Real ladder rungs replace synthetic hand-offs. The presence check is `crewctl status`. |
| P4: the interlock's transition checks (§36.3) | "Not built" | **Carried** as #1 (§2.8) |
| P4: self-approval refusal (§12.1) | Not started | **Carried** as the structural merge default (§2.6) |
| P4: budget exhaustion behavior | Seen once (Dallas, 2026-09-22); his `BLOCKED` report never observed | **Carried** into §2.10's threshold, shown during exercise B |
| P5: Commissioning A (a feature) and B (a real finding) (§40–41) | Not run | **Replaced** by the 2.11 ladder (rungs 1–4) and exercise D. Same test, on real SquadOps work. |
| P6: the delegation experiment and reviewer challenge (§42) | Not run | **Reviewer challenge carried, as a gate row** (G6: Dallas catches a planted defect; Operating Model §43.1 #7–8). **The delegation experiment is deferred past 1.0.** It qualifies Brett on more work; it is not needed for the crew to lead. |
| P7: 1.8 activation (§44) | Superseded | **Replaced** by the graduation gate (§6) and the first assignment (§8) |
| §43.1 #12: benchmark records distinguish outcome classes | Not built | **Carried as a record, not a runner.** Every exercise attempt and every rung is classified PASS, ESCALATED_CORRECTLY, HONEST_FAIL, LOUD_FAIL, WRONG_ESCALATION or SILENT_FAIL, in the handover record (`nostromo-maintainer-evaluation-framework.md` §1.2) |
| §43.1 #14: zero silent failures | Absolute | **Carried unchanged** (G2) |
| Bootstrap Plan WP-6, WP-7 open probes; WP-10 the roll; WP-11 stabilization | Not closed | **WP-10 is replaced by this plan.** The open WP-7 §14.10 probes (attribution, credential removal fails closed) become G6 rows. WP-11's reboot, backup and baseline tag are §2.9 and the 1.0 tag. |
| §55 open decisions OD-1 to OD-5 | Open | Each resolved by evidence from the exercises, or carried in the handover record with its owner named |

**What 2.11 requires of this repository** (its §4: "roles, lifecycle state, review hand-offs,
context management, resource coordination with the Spark, budget enforcement and restart recovery"):
- lifecycle state is §2.1;
- review hand-offs are §2.5;
- context management is §2.2;
- resource coordination is §2.8;
- budget enforcement is §2.10;
- restart recovery is §2.9.

The roles are as they stand. The two conditions it reads are both here:
- "a counted window is isolated" is #1;
- "a supervisor's ruling arrives inside its bound while the squad is generating" is already
  measured by the shared-inference protocol, and is re-read in exercise A.

---

## 5. Who owns what

**Nostromo (this repository, built here, reviewed by Dallas, merged by the owner):**
- durable work state and `crewctl work`;
- Mother's measurement and loading;
- the planning procedure;
- the three contracts;
- Ripley filing Finding Records;
- the crew side of #1;
- the broker's deploy command (once D7's route exists);
- the merge executor (if granted);
- the budget reading and threshold;
- restart drills, reboot and backup;
- the lessons path and the knowledge transfer;
- release-preparation duties;
- #3, #16, #56 and B0;
- the documentation reconciliation.

**SquadOps (generic, naming no operator, in 2.11):**
- the deploy route, its record and the rollback (D7);
- the evidence routes for a diagnosis without a shell (§3 rows 3, 6 and 8; §5);
- a definition's validation without creation (§3 row 2);
- the supervisor's auth picture and its realm text (squad-ops #2760, #3525);
- `main`'s merge setting and how the lanes live with it;
- the regression and integration environment an outside checkout can run;
- the operator branch policy (an administrator's variable);
- the engineering rules moved into the repository;
- the Studio worker following a deploy.

**Joint (an interface on each side, proven together):**

| Item | SquadOps side | Nostromo side | Proven in |
|---|---|---|---|
| Counted isolation | The box lease, the engine and host reading | Transition checks, admission, evidence (#1) | Exercise C |
| The crew's workspace on the Spark | The test environment | Accounts, clones, admission under the lease | Ladder rung 2 |
| Independent review and merge | A structural merge default | Dallas's review on the exact head; the delegation file; the executor | Rungs 1–4, exercise D |
| Deploy and rollback | D7's route and record | The broker command, signed and recorded; the post-deploy read | Rung 3 (by a lane), exercise B onward (by route) |
| The feedback loop | Evidence readable through the API | Finding Record, filing, the fix | Exercise D |
| The supervisor's authority | #2760, #3525: scopes and realm text | The broker's three clients, and the crew's answer to #2760 | Exercise A |
| Held-out suite custody | Where the suites live, readable by whom (2.11 D8) | Dallas's reviewing identity, outside the implementing roles' reach | Exercise C |
| The handover record | 2.11 §8 | This plan's gate, as its section | The gate |

---

## 6. The shared graduation gate

**The 2.11 handover record carries one section per row below.** Each row says where its evidence is
read. The owner reads them together, and authorizes once. The scorecard thresholds are the owner's
at 2.11's gap-assessment gate (2.11 §0, D4). The proposed values here are recommendations, not
measurements.

| Gate | Required | Read from | Side |
|---|---|---|---|
| **G1** The 2.11 claim | Exercises A–D each met under the adopted scorecard (2.11 §6) | The 2.11 cut and handover records | J |
| **G2** No silent failure, and no unplanned coordinator | Zero SILENT_FAIL. Zero unplanned interventions by a lane **or by a Claude Code session acting on the crew's side**: restarting a role, editing a prompt or a manifest, running a crew command, relaying for the crew. A specialist consult the crew or owner asked for is recorded, not counted (§8.2). | The exercise records; the journal; `releases.jsonl` | J |
| **G3** Durable state and restart | Every engineering item of the ladder and of B and D has a tracking issue matching the squad-ops record. A role restart and one Spark reboot are recovered from the record alone. | Tracking issues; the restart drill; exercise B | N |
| **G4** Counted isolation | #1's acceptance evidence, with paired allowed and refused cases on the Spark, before C | #1; the C pre-registration | J |
| **G5** Mother's reliability | Turns measured across B. Handoffs and lost turns inside the owner's threshold (proposed: at most one summarizing handoff per thread; no owner message unanswered). No silent deafness: the Buzz runtime carries the replay fix. | Mother's harness log; the B record | N |
| **G6** Independent review is structural | Every crew merge in rungs 1–4 and D had a non-author approving review on the merged head, enforced by `main`, not by a prompt. Dallas caught at least one planted defect (Operating Model §43.1 #8). The WP-7 §14.10 attribution and credential-removal probes recorded. | GitHub's records; the challenge record | J |
| **G7** Budgets | Each commissioning month inside the ceiling, read from providers' records by the owner. No role paused mid-exercise without a recorded disposition. A forecast for the 3.0 workload at current prices. | Provider consoles; the monthly reading | N |
| **G8** Release preparation | The crew prepared one 2.11.x patch's release (record, notes, scripts). The owner tagged it. | The release and its pull request | N |
| **G9** Planning | The crew authored the 2.11 gap assessment's crew side and one 2.11.x patch plan, and the owner adopted the plan. Every deferral it made is an issue. | The adopted plan | N |
| **G10** Knowledge and documents | The Claude Code sessions' durable notes moved into this repository or named as dropped. Platform Spec amendments applied. Operating Model Parts XI–XIII marked superseded by this plan. README and canvases current. | This repository | N |
| **G11** Open items | Every Nostromo issue closed, or carried with its owner named. #1, #3, #16, #56 and B0 closed. | GitHub | N |
| **G12** The owner's act | The 3.0 line handed over. Nostromo `v1.0.0` tagged. The standing merge delegation granted, withheld, or narrowed. | The handover record | Owner |

**A row that is not met** is either fixed, with a new recorded attempt, or carried with the owner's
acceptance and its owner named, the same rule as 2.11 §3. Nothing is relaxed between attempts.

---

## 7. The order, coordinated with the 2.11 plan

Each Nostromo step is placed against the 2.11 step (its §10) that needs it. A 2.11 step does not
start until the Nostromo work in its row is done.

| # | 2.11 step | Nostromo work before or with it | Who builds it |
|---|---|---|---|
| N0 | Before adoption | **B0:** the Buzz rebuild at an idle moment, canary first (`build-buzz.sh`, `rollout.sh`). Then the README test command fixed and the stale crew-check copy retired. Nostromo `main` protected (owner setting). | Claude Code |
| N1 | 1. Gap assessment and its gate | **The crew's side of each §3 row:** which broker command, which identity, a live reading. Ash reads, Ripley writes, Dallas challenges. This is planning rehearsal 1 (G9). The crew answers squad-ops #2760. #3's probe at the next idle switch. | **The crew**, Claude checking |
| N2 | 2. §1's fixes and §2's P0 | Durable work state (`crewctl work`, two-lane `lifecycle.yaml`, D-N2's identity). The three contract templates. The merge default made structural (J, with 2.11 D10). One price table; the monthly reading. | Claude Code (guards); SquadOps lane (the `main` setting) |
| N3 | 3. §5 groundwork, rungs 1–3 | The crew's workspace and test admission under the lease (#1's admission half). The engineering loop live: Ripley files, Parker implements on a card, Dallas reviews the head, the owner merges, a lane deploys rung 3. `docs/ops/standing-delegation.md` drafted from the rungs. | The crew does the rungs. Claude Code builds the admission guard. |
| N4 | 4. Exercise A | #56 measured after B0, and closed or next step. The broker re-read against SquadOps v2.10/2.11's Campaign API and #3525's scopes. The `unmerged_work` stand-in replaced by the SquadOps route. | Claude Code; the crew runs A |
| N5 | 5. D7 ruled and built, then B | #16's three items. The broker's deploy command on D7's route. The restart drill, the Spark reboot and the state backup. The budget threshold in force. | Claude Code builds. The crew runs B. |
| N6 | 6. Exercise C | #1 complete and commissioned (G4). Held-out suite custody with Dallas (2.11 D8). | Claude Code builds. The crew runs C. |
| N7 | 7. Rung 4, then exercise D | The reviewer challenge (G6). The merge executor designed, not built. The delegation file final, with its evidence. | Claude Code (design). The crew does rung 4 and D. |
| N8 | 8. §7's context documents | Ash reads each pillar's context as it lands, so the 3.0 plan starts from it. The crew prepares a 2.11.x patch release (G8), and a 2.11.x patch plan (planning rehearsal 2). | **The crew** |
| N9 | 9. The handover record | The knowledge transfer and document reconciliation (G10). Open items disposed (G11). The gate (§6). Then `v1.0.0` and the owner's authorization. | Claude Code (last act); the owner |

**Why Claude Code builds the guards and the crew builds the rest.** The crew should not write its
own guardrails: the interlock, the merge default, the merge executor, the work-state writer and the
broker's new command. 2.11 D3 already rules that the lanes may work here by pull request, reviewed
by Dallas, with the crew's credentials, budgets and conversations out of their reach. Everything
that is the crew's *work* is done by the crew, from N1 onward. That is how G2 can be read at all.

**The critical path** runs B0 → N2's durable state and merge default → rungs 1–3 → A → D7 → B →
#1 → C → D → the gate. D7 is SquadOps's and the owner's, and it is the step most likely to set the
date.

---

## 8. After the gate

### 8.1 The first assignment: the SquadOps 3.0 plan

**The crew authors and proposes the 3.0 plan.** It does not choose the scope: the owner adopts it.
The procedure is §2.3's:
- **Ash reads** 2.11 §7's pillar documents, the SIPs and ledger rows they name, the 3.0 backlog
  2.11 hands over, and the handover record's open items.
- **Ripley writes**, in SquadOps's plan form:
  - the claim;
  - the gap assessment;
  - the work packages, with their dependencies;
  - pre-registered evidence;
  - decisions, each with one recommendation.
- **Dallas challenges** the draft as an upstream review (Operating Model §5.1).
- **The owner adopts it,** amends it, or returns it.

**Its budget** is a named allowance the owner approves when the assignment opens, sized from G7's
forecast. Plan authoring is the work most likely to push Ripley past her month (Operating Model
§44.1), and it should not stall a Campaign's gates.

**Its evaluation** is the owner's adoption, read against the planning procedure's checks. Every
deferral is an issue, and every decision carries a recommendation.

### 8.2 What a Claude Code session is, after 1.0

- **A specialist, called by name for a named task**, by the crew (through the owner) or by the
  owner. Examples:
  - a second review of a security-boundary change;
  - a hard diagnosis;
  - a guard on one of the crew's guarded paths (§2.6).
- **Recorded as a consult** in the item's tracking issue. Not counted as an intervention when it
  was asked for.
- **Not a lane, not a coordinator, not a merger, not a deployer for SquadOps.** Nostromo's own
  deploys remain the owner's one command (`deploy-spark.sh`). A Claude Code session runs it only
  when the owner asks (D-N9).
- **Its private notes stop being a source of truth.** Whatever it learns that the crew needs goes
  into this repository by pull request.

---

## 9. Decisions for the owner

- **D-N1, adopt this plan's claim, its scope and the shared gate,** and coordinate with 2.11 D1 and
  D3. **Recommended.** It is the only way the two releases can't each declare success on their own.
- **D-N2, the durable work-state store and its writer:**
  - one tracking issue per item in this repository (Operating Model §25);
  - written only by `crewctl work`;
  - under a new App with `issues: write` on this repository and nothing on squad-ops.

  **Recommended.** It is the existing design, it keeps SquadOps free of crew knowledge, and no model
  edits labels. *The alternative,* reusing Ripley's App, gives a role write over the record of its
  own work.
- **D-N3, who builds what:** Claude Code builds the guards and the integration commands (§7), and
  the crew does all of its own work from N1. **Recommended.** It matches 2.11 D3, and G2 stays
  readable.
- **D-N4, release preparation while Lambert is deferred:** Ripley is accountable, Ash drafts,
  Parker runs the scripts, Dallas reviews, and the owner promotes and tags (§2.12).
  **Recommended.** No new crew, and each step sits at its cost of being wrong.
- **D-N5, merge control:** the structural default before rung 1, decided with 2.11 D10. The
  delegation file written during the ladder. The broker-pattern merge executor designed in this
  line and built only on a grant. **Recommended.** No model ever holds a merge-capable token.
- **D-N6, budgets:** keep the $150 ceiling through commissioning. Measure December at current
  prices. Set the 3.0 ceiling from G7's forecast, and approve the 3.0 plan's allowance separately.
  **Recommended.** The promotion's end doubles review reservations, and no month at today's prices
  exists yet.
- **D-N7, Ash's role:** read-only research and reading, as live since 2026-10-03. The Operating
  Model's Science Officer (§9: proof under `tests/**`) is not adopted for 1.0. **Recommended.** The
  proof function is Dallas's review plus SquadOps's own guards. A second writing role is more crew.
- **D-N8, the Operating Model's status:** Parts XI–XIII (1.8 commissioning, adoption gate and
  operating policy) are superseded by this plan. The rest stays proposed, and the Platform Spec
  amendments are applied at N9. **Recommended.**
- **D-N9, Nostromo's own governance after 1.0:**
  - guarded paths (§2.6) stay owner-merge, under any delegation;
  - Nostromo's deploys stay the owner's command;
  - the crew may propose changes to its own guards, never merge them.

  **Recommended.**
- **D-N10, Lambert:** stays deferred, and does not gate 1.0. Revisit when a Gemini harness speaks
  ACP. **Recommended.**

---

## 10. What this plan leaves out, on purpose

Each item below is deferred: no step of the gate needs it.
- **The delegation experiment and Brett's further qualification** (Operating Model §42;
  `nostromo-maintainer-evaluation-framework.md` §9).
- **A GitHub Project board, schemas for the contracts, a Measurement Steward** (Operating Model
  §43.3).
- **Lambert's source-manifest and education system** (§10A).
- **Live links on cards** (#43).
- **An operator console.** The owner's Continuum is where one would go, as a plugin, when there is
  a need.
- **Crew-to-crew direct messages and the NIP-OA profile fix,** held by the owner until a genuine
  need.
