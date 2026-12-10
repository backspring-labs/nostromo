# Nostromo 1.0 commissioning plan: the crew takes over SquadOps engineering at 3.0

**Status: DRAFT, revision 2, for the owner's adoption and for outside review, 2026-12-10. Not
adopted.** Nothing here is built, granted or placed until the owner adopts it. Each decision in §9
has one recommendation.

- **Where it comes from:** the owner's direction of 2026-12-10. Nostromo is to take primary
  engineering and operational leadership of SquadOps from 3.0. Its commissioning plan runs in
  parallel with the SquadOps 2.11 plan (squad-ops PR #3523) and is coordinated with it.
- **Revision 2** follows the 2.11 plan's revision 6 (`83178363`). The owner reviewed that plan on
  2026-12-10 and ruled its D1 to D11, then approved its R1 and adopted it, at revision 8
  (`1b6a5602`). This revision takes on:
  - its three separate milestones;
  - its commissioning matrix, whose 25 row numbers are the key shared by both repositories;
  - its four stages of responsibility;
  - its four classes of act;
  - its four separate authorizations.

  §2.13 is new. It holds the crew's half of each matrix row, written in this repository as 2.11 §1
  and §8 ask.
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

**One graduation, not two.** The 2.11 plan has three separate milestones (its §0, D1):
1. the 2.11.0 release floor;
2. commissioning complete;
3. graduation.

Nostromo adds no fourth milestone and no completion criterion of its own:
- **Its 1.0 is the graduation milestone.** The 2.11 handover record (its §12) carries this plan's
  gate rows (§6) beside its scorecard.
- **The crew-side work each earlier milestone needs is placed against that milestone's step**
  (§7).
- **The owner's one graduation decision does three things:**
  - hands the crew the 3.0 line;
  - marks Nostromo 1.0;
  - sets the standing delegation's bounds (2.11 §5, D10).

**The first assignment after graduation:** the crew authors and proposes the SquadOps 3.0 plan (§8).

**This is the last Claude-led commissioning effort.** The stages follow 2.11 §0:
- **Foundation:** Claude Code sessions build what §7 assigns them.
- **Guided commissioning:** they observe, and fix the gaps the crew's execution finds.
- **Independent commissioning:** they do nothing. A Claude Code session working in this repository
  is a lane in 2.11's sense (its §8), and any act of one counts as an intervention.

After graduation, Claude Code sessions are specialists (§8.2).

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
| Campaigns | Crew-supervised ShelfNote Campaigns 1–6, 2026-11-01 to 11-03. Both 2.10 certification attempts were supervised by a SquadOps lane, not the crew (2.11 plan §2). | PR history; the 2.11 draft |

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

The "matrix rows" column gives the 2.11 matrix rows (its §4 and §5) each area serves. §2.13 gives
the crew's half of every row.

| # | Area | Status | Owner | Matrix rows | Blocks |
|---|---|---|---|---|---|
| 1 | Durable engineering work-item state | Designed (Operating Model §23–25), not built | N | 15, 24 | Exercise B |
| 2 | Mother's context and orchestration reliability | Partial | N | 6, 24 | Exercise A |
| 3 | Independent engineering planning and backlog | Partial: Campaign drafting only | N | 2, 15, 16 | Graduation |
| 4 | Campaign-to-framework feedback loop | Partial: manual | J | 12, 23 | Exercise D |
| 5 | Role-bounded implementation, verification, review | Partial | J | 17 | Ladder rung 1 |
| 6 | Standing merge delegation and release governance | Designed (Operating Model §12.1, §22), not built; default unenforced | J | 17, 19 | Ladder rung 1 (structural default); graduation (delegation) |
| 7 | SquadOps deploy and rollback interfaces | Read only; deploy and rollback missing on both sides | S then J | 3, 13, 18 | Rung 4 and B (2.11 step 6) |
| 8 | Spark coordination and counted-window isolation | Partial (#1) | J | 4, 22 | Exercise C |
| 9 | Restart recovery and context continuity | Partial | N | 14, 20, 24 | Exercise B |
| 10 | Provider budgets across concurrent workloads | Partial | N | 21, 22 | Exercise B; graduation |
| 11 | Institutional learning and knowledge retention | Partial: thin | N | 2.11 §12 (private notes) | Graduation |
| 12 | Release preparation while Lambert is deferred | Missing | N | 19 | A 2.11.x candidate (2.11 §10) |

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
  and every lost turn is on the record under the bound the owner sets at 2.11's assessment gate (proposed: no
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
  - The first assignment after graduation is a plan, so graduation must rest on a plan the crew wrote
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
    1. the crew's side of the 2.11 gap assessment (the crew's half of the matrix, §2.13; 2.11 §1);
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
    records and a worker's log on the MacBook. That is the 2.11 matrix's rows 6 and 23 (S).
  - **No crew identity has ever filed a squad-ops issue in this loop.** Ripley's App has
    `issues: write`.
  - **A contradiction:** Operating Model §17 has Mother open the Finding Record on squad-ops, and
    §25 gives her no squad-ops write.
- **1.0 work.**
  - **N:** Ripley files the Finding Record (Operating Model §17) as a squad-ops issue under her
    App, after Dallas's challenge, and on the owner's say-so until graduation.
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
  - **There is no crew checkout with SquadOps's test environment.** 2.11 §5's "a place to work" calls for one,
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
  - 2.11 D10, as ruled 2026-12-10, keeps four authorizations apart:
    - independent review, by the crew's reviewing identity on the exact commit;
    - merge: the owner's approval on each pull request through the ladder and exercise D, then a
      bounded standing delegation for routine changes from graduation;
    - deploy: the owner authorizes each named revision, and from graduation it is set with the merge
      delegation and never wider. A rollback to the known-good revision needs no fresh approval;
    - public release, which stays the owner's.

    Material architecture, security-sensitive changes and privileged operations keep the owner's
    approval. The bounds go into the handover record's authority matrix (2.11 §12).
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
     - It is the crew's draft of the merge and deploy rows of the authority matrix. The owner sets
       the bounds at graduation (2.11 §5, §12).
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
    rollback is documented** (2.11 §4 row 13).
  - Nostromo's own deploy and rollback are implemented (`nostromo-release.py`: read-only releases,
    `current`/`previous`, a rollback that respects the merge gate).
- **1.0 work.**
  - **S:** 2.11 §6 (D7, approved as hardening) is designed in the gap assessment and approved at its
    gate. It is built after 2.11.0 and before exercise B. Its requirements bear directly on the
    crew's client:
    - an approved, immutable revision;
    - a durable deploy record;
    - verification by an identity other than the deployer;
    - a known-good rollback target, readable while the runtime is down;
    - refusal during a counted Campaign;
    - idempotent operations;
    - **a deploying identity that can do nothing else;**
    - no shell;
    - hosting outside the instance it changes.
  - **J:** the broker gains one command on that route, on its existing pattern:
    - a role check (Parker requests, or Mother for a rollback to the known-good revision);
    - a signed decision bound to the merged commit and to the owner's authorization of that
      revision;
    - a recorded receipt;
    - a post-deploy read **by a different client**: today's `squadops-deploy` read plus the deploy
      record.

    The deploy credential is **a fourth broker client** with only the deploy scope. It is never one
    of the three Campaign clients. No crew role gets a shell on SquadOps's side.
  - **Rung 3's deploy is the one designated training rung** (2.11 §5). A lane deploys it on the
    crew's request, and it is recorded as planned assistance, never as evidence of independence.
    **Rung 4, exercise D and the final demonstration deploy through the crew's own route.**
  - **Shown, not described:** a controlled failed deploy, a rollback and a recovery, by the crew
    (2.11 §6).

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
- **What changed since #1 was filed.**
  - The generic lease interface #1 asks SquadOps for now exists.
  - An operator's lease is refused while a run is in flight or a Campaign is live, and it holds the
    squad's launches while it is held.
  - The work left is the crew's integration.
- **Neither side enforces a counted window today** (the 2.11 plan's revision 7, row 22). Since
  SIP-0109 §24cu a busy engine counts as quiet, so nothing in SquadOps keeps another client off the
  engine during a counted Campaign. Two of its runbooks still say the launch gate does (squad-ops
  #3530, filed 2026-12-10). The box lease is the interface both sides will use.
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
- **Done when:** exercise B's restart (2.11 §9: "a controlled interruption inside the window is recovered") is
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
  4. **A forecast for 2.11's assessment gate (its item 6, commissioning's size and cost):** December's measured spend, at current prices, scaled to the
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
- **Nostromo's own releases:** 1.0 is the first tag (`v1.0.0`, on the commit live at graduation). Later
  releases follow the same assignment, with a changelog kept from that tag.
- **Lambert's return** is a separate owner decision. It opens when a Gemini harness speaks ACP
  again. Nothing here waits for it.
- **Done when:** the crew prepares one 2.11.x patch's release from start to finish, and the owner
  tags it (G8).

### 2.13 The crew's half of the commissioning matrix

This is the crew's side of each row of 2.11 §4 and §5, keyed by its row number. It is read from the
broker's code at `18c5d09` and the live reading of §1. The live verification column is the gap
assessment's to fill, under the identity that will use each row.

**How the crew reaches SquadOps.** One broker (`runtime/campaigns/service.py`):
- a Unix socket that knows each caller by uid, with no raw API pass-through;
- three `private_key_jwt` clients in realm `squadops-local`:
  - `campaign-operations` → `campaign-supervisor` ("control");
  - `campaign-review` → `campaign-supervisor` + `operator` ("review", for gate submissions);
  - `campaign-evidence` → `campaign-triage` ("read").
- Provisioning refuses `admin`.
- **The review client's `operator` role** is held because the deployed API contract required it
  (`docs/campaign-execution-harness.md`). It is re-read against least privilege with squad-ops
  #2760 and #3525.

**Each route this client calls is an interface 2.11 §8 announces before a change merges:**
- `POST /api/v1/campaigns`;
- `/campaigns/{id}`, and `/{start,pause,resume,abort,package,lease,lease/release}`;
- `GET /campaigns/{id}/{control-log,ledger,escalations,package,lease}`;
- `/projects/{p}/cycles/{c}`, `/runs/{r}`, and `POST …/gates/{gate}`;
- the artifact listing, metadata and download routes;
- `/projects/{p}/source-file`;
- `/health/host`;
- `/health/agents`.

| row | the crew's interface today | as whom | crew-side gap | stage |
|---|---|---|---|---|
| 1 Discover Projects and baselines | Not the API. A one-entry local registry (`campaigns/projects/shelfnote.yaml`), and `source`/`goals` at the integrated commit | read client; Mother, Ripley, Dallas | Read `GET /projects` and `/baseline` instead of keeping a registry by hand | Foundation |
| 2 Draft and validate a definition | `campaignctl draft`, a deterministic check that stores nothing. The owner approves the exact definition and budget, which the broker stores immutably. | Ripley or Mother; the owner | None on the crew side. It depends on SquadOps's row 2. | Guided |
| 3 Deployed revisions | `campaignctl squadops-deploy` reads `/health/agents`. It doesn't cover a runtime-only change, and there is no deploy record. | unauthenticated fixed read | Read the deploy record once it is served | Foundation |
| 4 Availability | `/health/host`, to check the engine, the box lease and quiet before restoring shared inference | broker | `/models` and `/workers` not read | Foundation |
| 5 Create and launch | **Done.** A durable launch worker. One owner approval buys one Campaign. Used on ShelfNote Campaigns 1–6. | control client; Mother | Re-read against the v2.10/2.11 API (§7, N4) | Guided |
| 6 Monitor | **Done for what is served.** The watcher (no model) polls every 60 s: status, log, ledger, escalations, package, cycles, runs, artifacts. | read client | No logs. That is SquadOps's row 23. | Guided |
| 7 Gate rulings | **Done.** Ripley submits. The broker refuses any submission without Dallas's signed review bound by digest to the exact ruling. | review client; Ripley, Dallas | None | Guided |
| 8 Retries and repairs | None. The crew observes SquadOps's rules. A failed crew review job is recovered on the owner's authorization. | — | None, if SquadOps's rules cover it | — |
| 9 Pause, resume, abort | **Done.** Resume is refused unless the pause was the supervisor's own. A no-model deadline service aborts at the cutoff. | control client; Mother | None | Guided |
| 10 Outcome evaluation | **None.** Ripley's analysis judges a Campaign; it is not an outcome evaluation. | — | R1, approved 2026-12-10 (squad-ops #3535). A separately authorized reviewing identity requests a held-out play against an exact commit and reads its evidence, through the Studio worker as it is. **Which crew identity is the reviewing one, and how it is kept from the implementing ones, is this repository's half, and the owner's to rule.** The proposal is Dallas's, out of the implementing roles' reach, with #3534. | Foundation |
| 11 Closing report and contribution | **Done** for the report: the watcher's closing record, plus Ripley's signed analysis, after a cutoff too. `materialize` is `POST /package`. The contribution routes are not called. | control, read; Mother, Ripley | A contribution command, with squad-ops #3137 | Guided |
| 12 Failure → issue | Capability only. Ripley's App has `issues: write`, and has never filed. | Ripley | §2.4 | Foundation |
| 13 Deploy and verify | None | — | §2.7 | Foundation |
| 14 Recovery | Crew side only: systemd restarts every role; the broker, watcher, launch and deadline state is durable. Nothing recovers SquadOps. | — | B0, and §2.9 | Foundation |
| 15 Engineering issues | Capability only (Ripley's App) | Ripley | §2.1 and §2.3 | Foundation |
| 16 SIP intake and ledger | None. The maintainer scripts are SquadOps's and run from a lane's shell. | — | Ripley authors amendments by pull request. The scripts run under the route SquadOps chooses. | Foundation |
| 17 Review and merge | Parker, Brett and Ripley hold write. Dallas can give a recorded non-author review. Path and author limits come from the operator branch policy. | the four Apps | A structural `main` (§2.6); the review bound to the exact commit | Foundation |
| 18 Deploy and roll back | None | — | §2.7 | Foundation |
| 19 Release | None | — | §2.12 | Foundation |
| 20 Worker and engine recovery | **By rule, none.** The crew never restarts the squad's engine or the MacBook worker. The Mac runs no agents. | — | None, if 2.11 §6's worker lifecycle holds | — |
| 21 Credentials | Per role: provider keys, a GitHub App key, a Nostr key. The broker's three client keys. Two labelled TensorFold keys. App tokens are minted per use. | each role; the broker | An inventory of each credential's lifetime and who renews it. `budget-watch` classifies budget and model refusals, not an expired credential. #3's probe. | Foundation |
| 22 Budget and resources | Spending: enforced (provider hard caps and `budget-watch`). Isolation: **local roles only** (#1). | the supervisor account; the broker | #1, and §2.10's threshold | Foundation |
| 23 Evidence access | The artifacts under `campaign-triage` | read client | SquadOps's routes. Ripley and Brett read them when they exist. | Guided |
| 24 Context recovery | From the API **plus the crew's own durable store**: approvals, signed decisions, receipts, review jobs, deadlines, cards. Never from a model's memory. Harness sessions are lost on a restart. | — | B0; durable engineering state (§2.1); shown under B's fixture. "From the API alone" is not the target: the crew-held signed approvals would have to be copied into SquadOps, which 2.11 §8 rules out. | Foundation |
| 25 Dependency maintenance | The crew's own pins: `versions.lock`, `build-buzz.sh`, `docs/source-baseline.md`. Nothing on squad-ops. | — | After graduation, the weekly refresh's pull request is a routine crew duty. Parker opens it and Dallas reviews it. | Foundation |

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
| P0: the six Platform Spec amendments (§1.3) | Not applied. The spec still describes Herdr, OpenCode Brett, Ash and Lambert on the Mac, and a single ladder. | **Carried.** Applied in one documentation pull request at N11, with the stale 1.8 assumptions the Operating Model itself carries (Ollama, one resident engine, "never concurrent", Herdr) marked superseded in place |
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
| P7: 1.8 activation (§44) | Superseded | **Replaced** by the graduation rows (§6) and the first assignment (§8) |
| §43.1 #12: benchmark records distinguish outcome classes | Not built | **Carried as a record, not a runner.** Every exercise attempt and every rung is classified PASS, ESCALATED_CORRECTLY, HONEST_FAIL, LOUD_FAIL, WRONG_ESCALATION or SILENT_FAIL, in the handover record (`nostromo-maintainer-evaluation-framework.md` §1.2) |
| §43.1 #14: zero silent failures | Absolute | **Carried unchanged** (G2) |
| Bootstrap Plan WP-6, WP-7 open probes; WP-10 the roll; WP-11 stabilization | Not closed | **WP-10 is replaced by this plan.** The open WP-7 §14.10 probes (attribution, credential removal fails closed) become G6 rows. WP-11's reboot, backup and baseline tag are §2.9 and the 1.0 tag. |
| §55 open decisions OD-1 to OD-5 | Open | Each resolved by evidence from the exercises, or carried in the handover record with its owner named |

**What 2.11 requires of this repository** (its §8: "roles, lifecycle state, review hand-offs,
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

**SquadOps's issues for its half** (placed at adoption, 2026-12-10):

| Issue | Covers |
|---|---|
| #3531 | The commissioning matrix and its gate |
| #3532 | The deploy and rollback route (D7) |
| #3533 | The Studio worker following a deploy |
| #3534 | Held-out custody (D8) |
| #3535 | R1: the reviewing identity's held-out play |
| #3536 | Evidence readable without a shell (rows 6, 23) |
| #3537 | The rules in the repository |
| #3538 | Review identities and `main`'s protection (gate item 3) |
| #3539 | The ladder |
| #3540 | The exercises |
| #3541 | Counted isolation (row 22) |
| #3542 | The executor's size ratchet (D6) |
| #3543 | The 3.0 context |
| #3544 | The handover record |

**Joint (an interface on each side, proven together):**

| Item | SquadOps side | Nostromo side | Proven in |
|---|---|---|---|
| Counted isolation | The box lease, the engine and host reading | Transition checks, admission, evidence (#1) | Exercise C |
| The crew's workspace on the Spark | The test environment | Accounts, clones, admission under the lease | Ladder rung 2 |
| Independent review and merge | A structural merge default | Dallas's review on the exact head; the delegation file; the executor | Rungs 1–4, exercise D |
| Deploy and rollback | D7's route and record | The broker command, signed and recorded; the post-deploy read | Rung 3 (a lane, as planned assistance); rung 4, D and the final demonstration (the crew's route) |
| The feedback loop | Evidence readable through the API | Finding Record, filing, the fix | Exercise D |
| The supervisor's authority | #2760, #3525: scopes and realm text | The broker's three clients, and the crew's answer to #2760 | Exercise A |
| Held-out suite custody | Where the suites live, readable by whom (2.11 D8) | Dallas's reviewing identity, outside the implementing roles' reach | Exercise C |
| The handover record | 2.11 §12 | This plan's graduation rows (§6) | Graduation |

---

## 6. The crew's graduation rows

**These rows sit in the 2.11 handover record (its §12), beside its scorecard (its §10).** They don't
repeat the scorecard. Each row either adds evidence only this repository can give, or names the
scorecard lines it is read with.
- The owner reads both together and decides graduation once.
- **Quantitative bounds are set at 2.11's gap-assessment gate**, from baseline measurements (2.11
  §1, D4). A value proposed here is a recommendation, not a measurement.
- **Acts from outside the crew are reported in 2.11 §9's four classes, never merged:**
  - planned assistance;
  - unplanned intervention;
  - owner authorization;
  - emergency recovery.

  A Claude Code session working in this repository is a lane in that count.

| Row | Required | Read from | Scorecard lines it joins |
|---|---|---|---|
| **G1** The 2.11 claim | Exercises A–D and the final demonstration passed | The 2.11 records | All of 2.11 §10 |
| **G2** No silent failure, and no lane on the crew's side | Zero SILENT_FAIL. Zero unplanned interventions on the crew's side: restarting a role, editing a prompt or a manifest, running a crew command, or relaying for the crew, by any lane in either repository. A specialist consult the crew or owner asked for is reported as planned assistance or owner authorization, never as the crew's own act. | The exercise records; the crew's journal; `releases.jsonl` | Unplanned interventions; silent failures; routine operations needing a lane |
| **G3** Durable state and restart | Every engineering item of the ladder, B and D has a tracking issue matching the squad-ops record. A role restart and one Spark reboot are recovered from the record alone. | Tracking issues; the restart drill; B's interruption | Context recovered after a restart; recovery shown |
| **G4** Counted isolation | #1's acceptance evidence, with paired allowed and refused cases on the Spark, before C | #1; C's pre-registration | A counted Campaign's resources isolated |
| **G5** Mother's reliability | Turns measured across B. Handoffs and lost turns inside the bound set at 2.11's assessment gate (proposed: at most one summarizing handoff per thread, and no owner message unanswered). The Buzz runtime carries the replay fix. | Mother's harness log | Supervision latency |
| **G6** Review bound and structural | Every crew merge had a non-author approving review on the merged commit, enforced by `main` and not by a prompt. Dallas caught at least one planted defect (Operating Model §43.1 #8). The WP-7 §14.10 attribution and credential-removal probes recorded. | GitHub's records; the challenge record | Each merged change's review bound to the exact commit |
| **G7** Budgets | Each commissioning month inside the ceiling, read from the providers' records by the owner. No role paused mid-exercise without a recorded disposition. A forecast for the 3.0 workload at current prices. | Provider consoles; the monthly reading | The crew's spending; cost per accepted outcome |
| **G8** Release preparation | The crew prepared a 2.11.x release candidate with its evidence (§2.12) | The candidate's pull request and record | A release candidate prepared by the crew |
| **G9** Planning | The crew wrote its half of the matrix (§2.13), live readings included, and one 2.11.x patch plan the owner adopted. Every deferral in it is an issue. | The matrix; the adopted plan | Routine operations needing a lane (rows 15, 16) |
| **G10** Knowledge and documents | The Claude Code sessions' durable notes moved into this repository or named as dropped. Platform Spec amendments applied. Operating Model Parts XI–XIII marked superseded. README and canvases current. | This repository | The handover record's private-notes line (2.11 §12) |
| **G11** Open items | Every Nostromo issue closed, or carried with its owner named. #1, #3, #16, #56 and B0 closed. | GitHub | — |
| **G12** The owner's decision | Graduation. The 3.0 line handed over. Nostromo `v1.0.0` tagged. The merge and deploy delegation's bounds set. | The handover record | The graduation decision |

**A row not met** is fixed, with a new recorded attempt, or brought to the owner, the same rule as
2.11 §1:
- "Accepted, with an issue" is not a disposition for a routine operation.
- Nothing is relaxed between attempts.
- There is no further lane-led minor (2.11 D1). A remediation is a 2.11.x patch here too.

---

## 7. The order, coordinated with the 2.11 plan

Each Nostromo step is placed against the 2.11 step (its §14) that needs it. **A 2.11 step does not
start until the Nostromo work in its row is done.** The stage column follows 2.11 §0. Each matrix
row moves to the crew when it passes independent commissioning, not at graduation.

| # | 2.11 step | Nostromo work before or with it | Who builds it | Stage |
|---|---|---|---|---|
| N0 | Before adoption | **B0:** the Buzz rebuild at an idle moment, canary first (`build-buzz.sh`, `rollout.sh`). The README's test command fixed, and the stale crew-check copy retired. Nostromo `main` protected (an owner setting). | Claude Code | Foundation |
| N1 | 1. The gap assessment and its gate | **The crew's half of the matrix** (§2.13): live readings under each identity, with Ash reading, Ripley writing and Dallas challenging. The crew answers squad-ops #2760. #3's probe at the next idle switch. Crew-side cost of commissioning, for the gate's item 6 (§2.10). | **The crew**, with Claude Code checking | Guided |
| N2 | 2. The repair fixes and P0 | Durable work state (`crewctl work`, the two-lane `lifecycle.yaml`, D-N2's identity). The three contract templates. One price table, and the monthly reading. | Claude Code | Foundation |
| N3 | 3. The groundwork | The crew's workspace, with test admission under the lease (#1's admission half). Implementing roles unable to read held-out material (2.11 §5). The merge default made structural: the setting is SquadOps's, decided at the gate's item 3. | Claude Code builds the guard; a SquadOps lane changes the `main` setting | Foundation |
| N4 | 4. Rungs 1–3, then exercise A | The engineering loop: Ripley files, Parker implements on a card, Dallas reviews the commit, the owner merges, and a lane deploys rung 3 as planned assistance. #56 measured after B0. The broker re-read against the 2.11 API and #3525's scopes. The `unmerged_work` stand-in replaced. `docs/ops/standing-delegation.md` drafted. | **The crew** does the rungs and runs A | Guided, then independent for A's rows |
| N5 | 5. Cut 2.11.0 | Nothing new. The crew-side lines of the floor (rows A needs) are read in the cut record. | — | — |
| N6 | 6. Deploy and rollback; B's prerequisites | The broker's deploy command and its fourth client on 2.11 §6's route, with the crew showing a failed deploy, a rollback and a recovery. #16's three items. The restart drill, the Spark reboot and the state backup. The budget threshold in force. Dallas's identity for R1's plays and D8's custody. | Claude Code builds; the crew demonstrates | Foundation, then guided |
| N7 | 7. Exercise B | Nothing built during the window. | The crew | Independent |
| N8 | 8. Exercise C | #1 complete and commissioned (G4) before C's pre-registration | Claude Code builds; the crew runs C | Independent |
| N9 | 9. Rung 4, then exercise D | Both deployed through the crew's own route. The reviewer challenge (G6). The merge executor designed, not built. The delegation draft final, with its evidence. | The crew; Claude Code designs the executor | Independent |
| N10 | 10. The final demonstration | Nothing built. A 2.11.x release candidate prepared by the crew (G8), and a 2.11.x patch plan (G9), beside steps 6–10. Ash reads 2.11 §11's pillar documents as they land. | The crew | Independent |
| N11 | 11. The handover record and graduation | Knowledge transfer and document reconciliation (G10); open items disposed (G11); the crew's rows (§6). Then the owner's decision and `v1.0.0`. | Claude Code (its last act); the owner | — |
| N12 | 12. The 3.0 plan | §8.1 | The crew | 3.x |

**Why Claude Code builds the guards and the crew builds the rest.** The crew should not write its
own guardrails:
- the interlock;
- the held-out boundary on the crew's side;
- the work-state writer;
- the broker's deploy command;
- the merge executor.

2.11 D3 already rules that a lane works here by pull request, reviewed by the crew's own reviewer
(Dallas). The crew's identities, credentials, budgets, conversations and authority stay out of a
lane's reach. Everything that is the crew's *work* is the crew's, from N1 onward, which is how G2
can be read at all. From N7 onward a Claude Code session builds nothing during a window.

**The critical path** runs B0 → durable state and the structural merge default → rungs 1–3 → A →
2.11 §6's route → B → #1 → C → rung 4 → D → the final demonstration → graduation. The deploy route
(SquadOps's, ruled by the owner at 2.11's assessment gate) and R1 are the steps most likely to set the date.

---

## 8. After graduation

### 8.1 The first assignment: the SquadOps 3.0 plan

**The crew authors and proposes the 3.0 plan.** It does not choose the scope: the owner adopts it.
The procedure is §2.3's:
- **Ash reads** 2.11 §11's pillar documents, the SIPs and ledger rows they name, the 3.0 backlog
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
- **Recorded in the item's tracking issue,** in 2.11 §9's classes: planned assistance or owner
  authorization when it was asked for, and never as the crew's own act.
- **Not a lane, not a coordinator, not a merger, not a deployer for SquadOps.** Nostromo's own
  deploys remain the owner's one command (`deploy-spark.sh`). A Claude Code session runs it only
  when the owner asks (D-N9).
- **It doesn't write the 3.0 plan.** It may review the plan when the owner or the crew asks (2.11
  §11).
- **Its private notes stop being a source of truth.** Whatever it learns that the crew needs goes
  into this repository by pull request.

---

## 9. Decisions for the owner

- **D-N1, adopt this plan's claim and scope, and put its graduation rows (§6) in the 2.11
  handover record** beside the scorecard. This is read with 2.11 D1 (three milestones) and D3 (one
  matrix). **Recommended.** Without it, Nostromo 1.0 and 2.11's graduation could each be declared on
  its own evidence.
- **D-N2, the durable work-state store and its writer:**
  - one tracking issue per item in this repository (Operating Model §25);
  - written only by `crewctl work`;
  - under a new App with `issues: write` on this repository and nothing on squad-ops.

  **Recommended.** It is the existing design, it keeps SquadOps free of crew knowledge, and no model
  edits labels. **Ruled beside 2.11 D10 and its gate's item 3** (the crew's identities and `main`'s
  protection), so the owner rules the identities together. *The alternative,* reusing Ripley's App, gives a role write over the record of its
  own work.
- **D-N3, who builds what:** Claude Code builds the guards and the integration commands (§7), and
  the crew does all of its own work from N1. **Recommended.** It matches 2.11 D3, and G2 stays
  readable.
- **D-N4, release preparation while Lambert is deferred:** Ripley is accountable, Ash drafts,
  Parker runs the scripts, Dallas reviews, and the owner promotes and tags (§2.12).
  **Recommended.** No new crew, and each step sits at its cost of being wrong.
- **D-N5, merge and deploy execution:**
  - the structural default before rung 1, ruled at 2.11's gate item 3 with D10;
  - the delegation draft written during the ladder, as the crew's draft of the authority matrix's
    merge and deploy rows;
  - the broker-pattern merge executor designed in this line, and built only if graduation grants a
    merge delegation;
  - the deploy command on its own fourth client (§2.7).

  **Recommended.** No model ever holds a merge-capable or deploy-capable token.
- **D-N6, budgets:** keep the $150 ceiling through commissioning. Measure December at current
  prices. Set the 3.0 ceiling from G7's forecast, and approve the 3.0 plan's allowance separately.
  **Recommended.** The promotion's end doubles review reservations, and no month at today's prices
  exists yet.
- **D-N7, Ash's role:** read-only research and reading, as live since 2026-10-03. The Operating
  Model's Science Officer (§9: proof under `tests/**`) is not adopted for 1.0. **Recommended.** The
  proof function is Dallas's review plus SquadOps's own guards. A second writing role is more crew.
- **D-N8, the Operating Model's status:** Parts XI–XIII (1.8 commissioning, adoption gate and
  operating policy) are superseded by this plan. The rest stays proposed, and the Platform Spec
  amendments are applied at N11. **Recommended.**
- **D-N9, Nostromo's own governance after 1.0:**
  - guarded paths (§2.6) stay owner-merge, under any delegation;
  - Nostromo's deploys stay the owner's command;
  - the crew may propose changes to its own guards, never merge them.

  **Recommended.**
- **D-N10, Lambert:** stays deferred, and does not gate 1.0. Revisit when a Gemini harness speaks
  ACP. **Superseded, if D-N12 is ruled:** §11 proposes her return on Claude Sonnet 5.5, funded by
  the Max plan's API credits.

---

## 10. What this plan leaves out, on purpose

Each item below is deferred: graduation needs none of them.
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

---

## 11. Proposal: the Claude Max API credits, and Lambert as release and engineering engineer

**Status: proposed for review, 2026-12-10. Nothing in this section is implemented.** No role,
credential, workspace, App, policy or manifest changes until the owner has reviewed it and ruled
D-N11 to D-N14 (§11.7).

### 11.1 What the credits are

Read 2026-12-10 from Anthropic's documentation ("API credits for Max, Ultra, and Team plans", and
the Help Center articles on API billing and on the Agent SDK with a Claude plan).

- **Amount and claim.**
  - The Max plan includes **$100 of Claude API credits each billing cycle**.
  - They are claimed on claude.ai (Settings > Billing) by **linking one Claude Console
    organization**, with an Admin or Billing role in it.
  - Each plan links to one organization, and each organization takes credits from one plan.
  - **The link can't be changed except through support.**
- **What they cover.**
  - Covered: the Claude API, Managed Agents, the Agent SDK and the Console playground.
  - Not covered: Claude Code, extra usage in the Claude apps, and any cloud platform.
  - The Help Center draws the line: "API credits cover `claude -p` and the Claude Agent SDK when
    you run them yourself with an API key. They don't cover interactive Claude Code sessions."
  - Usage under a plan sign-in draws from the plan's own limits, not from the credits.
- **How they are spent.**
  - Included credits are spent before purchased ones.
  - They expire at the end of each billing cycle, with no rollover.
  - They refresh on the plan's **billing date, not the calendar month**.
  - All covered use in the linked organization shares one balance. **A workspace spend limit caps
    a project.**
- **Limits.** Credit-paid usage counts toward the organization's monthly spend cap, which resets on
  the 1st.
- **When they run out.**
  - With no other credits, requests stop: "Your credit balance is too low to access the Anthropic
    API." Usage is never charged to the plan.
  - **Auto-reload refills only the purchased balance, and reloads at its threshold even while
    included credits remain.**

### 11.2 Whether the crew's Claude harness can use them

Read on the Spark, 2026-12-10:
- **Dallas's harness** is `@agentclientprotocol/claude-agent-acp` 0.81.2, on
  `@anthropic-ai/claude-agent-sdk` 0.3.280, which bundles Claude Code 2.1.280.
  - The SDK marks its traffic `CLAUDE_CODE_ENTRYPOINT=sdk-ts`.
  - Neither the adapter nor `launch-role.sh` overrides that.
- **`launch-role.sh` authenticates Dallas with `ANTHROPIC_API_KEY`,** his workspace key, and never
  with a plan sign-in. Agent SDK traffic on an API key is the case the Help Center says the credits
  cover.
- **The installed SDK knows `claude-sonnet-5-5`** as well as `claude-opus-5-5`.

**Not yet shown:** that Anthropic's billing classes this traffic as Agent SDK, not Claude Code.
- The documentation draws the line by entry point, and the adapter uses the SDK's. Only a live
  reading settles it (§11.5).
- **The trap:** in an organization holding purchased credits, a misclassified request still
  succeeds, charged to the purchased balance. So the proof is the promotional balance moving, not a
  request succeeding.

**A plan sign-in is not used, and must not be.** The Agent SDK's terms direct products to API keys.
A sign-in would draw from the owner's own Claude limits, and every role would share one identity.
**API keys keep the crew's design:** one Unix account, one key and one workspace per role.

### 11.3 The funding design

**Recommended: a Console organization dedicated to the crew, linked to the Max plan, with no
payment method and no purchased balance.**

**Why a dedicated organization:**
- The link is permanent.
- Every covered use in the linked organization shares one balance.
- The organization holding `nostromo-dallas` today has auto-reload on (WP-1: top up to $25 at $10)
  and a purchased balance. There, running out of credits is not the end of spending.
- In an organization with no payment method, exhaustion is structural: the balance is the limit.

**Its shape:**

| Setting | Value |
|---|---|
| Workspaces | `nostromo-dallas`, monthly spend limit $25. `nostromo-lambert`, $75. The default workspace holds no key. |
| Organization spend cap | $100 |
| Payment method | None |
| Purchased balance | None |
| Auto-reload | Off |
| Keys | One per workspace, kept in the role's own account (mode 0600), as today |

- **Dallas's key moves** into the new organization. His current workspace is disabled, not deleted,
  once §11.5 passes, so it stays as his fallback (§11.6).
- **Lambert's key doesn't exist** until D-N12 is ruled.
- **What is preserved:**
  - the independent identities (Unix account, Buzz key, GitHub App);
  - the credentials, one per role;
  - each workspace's spend limit;
  - the role boundaries;
  - the review requirements.

**Two timing gaps:**
1. **Calendar month versus billing cycle.**
   - Workspace limits reset on the 1st, and the credits refresh on the billing date. One cycle's
     $100 can be drawn across two calendar windows.
   - So Lambert, at her full $75 in each window, could spend the balance Dallas needs. The
     organization would then refuse Dallas until the refresh.
   - It fails closed (gates park and merges wait). But it makes review availability depend on
     Lambert's spending.
   - The options:
     - **(a)** if the billing date is near the 1st, the gap is small;
     - **(b)** a Lambert limit of $37.50 guarantees Dallas's $25 in any alignment;
     - **(c)** keep Lambert at $75, with a crew-side cycle guard: she takes no new item once the
       cycle's measured crew spend reaches $75.
   - **Recommended: read (a) first, then (c).** (c) needs the crew to measure its own Claude spend,
     which is already §2.10's gap ("Dallas's spend is not measured on our side").
2. **`budget-watch` resumes a credit-exhausted role on the 1st.**
   - It already recognizes both exhaustion messages, "credit balance is too low" and "reached your
     specified workspace API usage limits".
   - A workspace-limit refusal states its own reset.
   - Credit exhaustion should resume at the refresh date. That takes a refresh day on the budget
     profile, which is a small change.

### 11.4 Lambert as release and engineering engineer

**Recommended:** bring Lambert back on Claude Sonnet 5.5, through the Claude ACP harness Dallas
already uses, as **release engineer and bounded engineer**. She isn't a new member: she has been on
the roster, deferred, since 2026-10-03.

**Her work:**
- **Release engineering.** This fills §2.12, which is missing today.
  - She runs cut steps 1–4 and 7 on her branch: the maintainer scripts, the CHANGELOG, the release
    records and the package preview.
  - She never does step 5 (SIP promotion) or step 6 (the tag). The owner publishes.
  - Ripley stays accountable for the cut record's content.
  - She takes over "Parker runs the scripts" from D-N4.
- **Bounded engineering, on a Task Card, for the L+ work types** (`maintainer-work-archetypes.md`):
  - tests and guards;
  - CI and dependencies, including matrix row 25's weekly refresh pull request;
  - moving the engineering rules and runbooks into the repository (2.11 §5);
  - sweeps and extractions with a written map;
  - configuration and migrations that move no hash or compose file.
- **Frontier (F) work stays with Parker and Ripley:**
  - diagnosis across layers;
  - recovery paths;
  - new gates;
  - architecture;
  - plans.
- **She never:**
  - merges;
  - approves a review;
  - tags or promotes;
  - touches a guarded path;
  - reads held-out material.

| | Parker | Lambert | Brett |
|---|---|---|---|
| Model and funding | GPT-5.6 Sol, $70 metered | Claude Sonnet 5.5, $75 of plan credits | Local Qwen 27B, $0 |
| Work | Frontier diagnosis, primary implementation | Release engineering, L+ cards | Bounded cards, evidence |
| Concludes on own work | Yes, then reviewed | Yes, for an L+ card with Change Evidence, then reviewed | Never |

**Review independence.**
- **Dallas (Opus) stays the reviewing identity on every merge,** bound to the exact commit.
- Lambert and Dallas are the same model family. So for Lambert's code changes (anything beyond
  documents and release records), **Parker (Sol) also reads the change,** as he reads Brett's
  (Operating Model §19.1).
- The contrast of model families holds at the challenge step.

**Identity.**
- A `nostromo-lambert` GitHub App (contents and pull requests write, issues read) is installed on
  squad-ops.
- The existing `nostromo-lambert-branches` ruleset, whose only bypass today is an organization
  admin, gains the App as its actor.
- The operator branch policy (an administrator's variable) gains her role and its allowed paths.
- **Only after squad-ops `main` is structural (§2.6).** Today, one more App with `contents: write`
  is one more identity that could merge a green pull request.

**Harness.**
- `harness: claude-acp`, `provider: anthropic`, `model: claude-sonnet-5-5`.
- The launcher already exports `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` for Dallas.
- The model is verified from the API's own record, never from the flag. Dallas ran an older model
  for two weeks in October because of the flag.

**The "more crew" test.**
- **What it buys:**
  - release preparation exists at all;
  - L+ work moves off the most expensive metered role;
  - the crew can do 2.11's release candidate (G8) without a lane.
- **What it costs:** one more writing identity, bounded by its App, its ruleset, the branch policy
  and a structural `main`.
- **Why it isn't "a second writing role" in D-N7's sense:** it fills the slot Lambert already holds.

**Where it lands in §7:**
- The funding move is foundation work at N2.
- Lambert's return comes after N3, once `main` is structural.
- She can take ladder rungs 1 and 2 at N4, and the 2.11.x release candidate at N10.

### 11.5 Validation, before any role change

These are paired controls. The owner runs the Console steps.
1. **Set up.**
   - Read the Max plan's billing date.
   - Create the organization, and link it. **The link is irreversible.**
   - Create the workspaces and their limits.
   - Confirm there is no payment method, no purchased balance and no auto-reload.
   - Record the promotional balance.
2. **Allowed.** One Dallas turn through `claude-agent-acp` on the new organization's key. **The
   promotional balance falls** by about that turn's cost, and the Cost page shows the
   `nostromo-dallas` workspace. A successful request is not the evidence.
3. **Refused.** An interactive Claude Code session, on a scratch key in the same organization, is
   refused with "Credit balance too low · Add funds". That shows the line exists, and that the
   crew's traffic is on the covered side of it. The scratch key is revoked afterwards.
4. **The workspace limit.**
   - A scratch workspace with a $1 limit is driven past its limit, and is refused with "workspace
     API usage limits".
   - `budget-watch --classify` is run first on both documented messages, and the pause is shown.
5. **The model.** The API's record shows `claude-opus-5-5` for Dallas, and `claude-sonnet-5-5` for
   a Lambert probe key.
6. **Only then:** D-N12's changes, by pull request, reviewed by Dallas, merged by the owner.

### 11.6 Capacity, and the change in incremental spend

**The measured anchor is Ripley's review session of 2026-10-01:**
- 10.3M input tokens, 96% cached;
- about 41K characters of output.

The table assumes about 60K output tokens with thinking, and uncached input at the cache-write rate.
It uses today's list prices per million tokens:
- Sonnet 5.5: $2 input, $0.10 cached, $10 output;
- Opus 5.5: $4 input, $0.20 cached, $20 output;
- Sol: $5 input, $0.50 cached, $30 output.

| Model | One such session | At the role's monthly cap |
|---|---|---|
| Claude Sonnet 5.5 (Lambert, $75) | ~$2.60 | ~29 sessions |
| Claude Opus 5.5 (Dallas, $25) | ~$5.20 | ~5 full sessions. A bounded Campaign review (one call, ~50 KB) is ~$0.20, so ~120 of those. |
| GPT-5.6 Sol (Parker, $70) | ~$9.30 | ~7–8 sessions |

- **These are estimates from one measured profile, not measurements.** A Claude Code session
  caches differently from a Codex one.
- The first month is measured from the Console's Cost page and from each role's session logs.
  `token-report.sh` reads Codex sessions only today; reading Claude sessions is the same §2.10 gap.

| Monthly, USD | Today | Proposed |
|---|---:|---:|
| Parker (metered) | 70 | 70 |
| Ripley (metered) | 25 | 25 |
| Dallas | 25 metered | 0 incremental (plan credits) |
| Ash (ChatGPT Plus) | 20 | 20 |
| Lambert | 0 (deferred) | 0 incremental (plan credits) |
| **Incremental spend** | **140** | **115** |
| Frontier capacity, USD at API prices (Ash's subscription at its price) | ~140 | ~215 |

**What follows:**
- Incremental spend falls by $25 (18%).
- Frontier capacity at API prices rises by about half.
- Per dollar, Sonnet buys roughly three times what Sol does on this profile. That is the case for
  moving L+ work from Parker to Lambert.
- **Parker's cap stays** until a measured month shows Lambert's cards landing. Then the owner may
  lower it (D-N14).

**Risks and conditions:**
- **The credits exist only while the Max plan does.** A downgrade stops them. Dallas then falls back
  to his current, funded workspace, which is why it is kept disabled and not deleted.
- **They are use-it-or-lose-it.** Unspent credit expires at the end of each cycle.
- **Anthropic changed its subscription terms more than once in 2026.** It announced Agent SDK
  billing changes, then paused them on 2026-06-15. The monthly reading (§2.10) re-reads the credit
  page each cycle.
- **A dedicated organization means the owner's own API experiments can't use these credits.**

### 11.7 Decisions

- **D-N11, funding:** a dedicated, linked Console organization with no payment method, no purchased
  balance and no auto-reload. Workspace limits $25 (Dallas) and $75 (Lambert), an organization cap of
  $100, and option (c) of §11.3 once the billing date is read. **Recommended.** It is the only
  design where running out of credits is enforced structurally, not by a setting.
- **D-N12, Lambert's return:** as release engineer and bounded engineer, on Claude Sonnet 5.5, after
  §11.5 passes and squad-ops `main` is structural. **Recommended.** It replaces D-N10, and narrows
  D-N4 (Lambert runs the scripts; Ripley stays accountable).
- **D-N13, review of Lambert's work:** Dallas's review binds every merge. Parker also reads her code
  changes, for model-family contrast. **Recommended.**
- **D-N14, Parker's cap:** unchanged until one measured month. **Recommended.**
