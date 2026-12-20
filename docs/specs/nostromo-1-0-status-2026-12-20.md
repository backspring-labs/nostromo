# Nostromo 1.0 commissioning: status on 2026-12-20

**A reading, not a decision.** It is assessed against the adopted
[1.0 commissioning plan](nostromo-1-0-commissioning-plan.md) (revision 4), squad-ops's 2.11 plan
(revision 8) and its commissioning matrix (revision 5, squad-ops `main` at `6311a772`). It comes
from the owner's direction of 2026-12-20. Live readings were taken between 10:26 and 10:40 ET today,
read-only. Where a claim rests on a reading, the reading is named.

## How to read the states

Five states, each a separate claim:

| State | Meaning | What evidences it |
|---|---|---|
| **Designed** | Specified in an adopted document | The plan's section |
| **Implemented** | Built, in a pull request or on `main` | The PR or commit |
| **Deployed** | Running where it's used: the Spark, the relay, GitHub's settings | A live reading |
| **Independently verified** | Shown working by someone other than its builder: the crew's reviewing role, the SquadOps lane, or an outside reviewer | That party's record |
| **Accepted by the owner** | The owner's merge, ruling or recorded acceptance | The merge, or the ruling |

- **A Claude Code session's own check of its own build is not independent.** Most of what Claude
  built here is verified only that way, and is marked so.
- **These are states of work.** GOVERNANCE.md §6's maturity levels (documented, adopted, enforced,
  verified) are states of rules. They sit side by side; neither replaces the other.

## The earliest incomplete prerequisite on the critical path

The critical path (plan §7): N0a → **B0** → structural governance → rungs 1–3 → A → the deploy
route → B → #1 → C → rung 4 → D → the final demonstration → graduation.

**B0 is the earliest incomplete prerequisite.**
- **Conditions 1 and 2** (dropped connection, duplicate protection) are implemented and measured on
  the rehearsal relay: PR #68, passing in all four of its configurations. PR #68 isn't merged, and
  nobody but its builder has verified it.
- **Conditions 3 to 5** (the health signal, silent-failure detection, escalation) are designed only.
  No unit or service exists (live reading 6).

**In parallel, and gating the steps after N1:** 2.11 step 1's gate hasn't been brought to the
owner.
- **SquadOps's side** still owes gate item 1's worker-lifecycle design (squad-ops #3533) and
  matrix revision 6.
- **The operator's side has delivered its half,** including gate item 6's figures (squad-ops #3531,
  two comments). What remains on that side is the owner's: merging PR #69, and removing `operator`
  from the review client (#2760).
- **Nothing in N2 or later starts its 2.11 step before the gate.**

## N0a to N12

| Step | Designed | Implemented | Deployed | Independently verified | Accepted | Evidence and what's left |
|---|---|---|---|---|---|---|
| **N0a** | yes | yes | yes | no | yes | The Buzz rebuild to cc28660, the README's command, the stale copy removed: PR #63, merged 2026-12-10. Crew harnesses on cc28660 with 0 restarts since 12-16. **Complete.** The rollout's checks were Claude's own. |
| **N0b**: B0 conditions 1–2 | yes | PR #68 | n/a (a rehearsal) | no | no | Measured 2026-12-16 at 20:41 ET. Not covered: a drop in mid-replay, and a relay restart. Awaits the owner's merge. |
| **N0b**: B0 conditions 3–5 | yes | no | no | no | no | **Next to build.** PR #68 measured about 90 s to recover from a silent drop, which bears on condition 4's bound. |
| **N0b**: CI | yes | PR #67 | yes, on GitHub | no | yes | Both jobs pass on every PR. **The checks aren't required yet** (the owner's setting), so they don't hold. |
| **N0b**: `main`'s protection | yes | no | no | no | no | Live reading 18: "Branch not protected", no rulesets, no CODEOWNERS. Needs the isolated test repository, then the owner's settings. |
| **N0b**: `GOVERNANCE.md`, `AGENTS.md` | yes | PR #65 | yes (in the release) | yes: the outside review of #65 | yes | **Complete** as documents. Their rules are at the maturity each row states. |
| **N0b**: Constitution 1.0 | yes | PR #66 | yes | no | yes | All six active roles' launch logs show `fcd4d457` and 14,636 bytes, at the 12-16 rollout and again on 12-20 (live reading 3). **The done-when holds.** Claude read the logs; no one else did. |
| **N0b**: operative conflicts | yes | partly | — | no | no | **Resolved:** the Constitution's version 0 mission. **Open:** the review client's `operator` role (the owner, in the realm; squad-ops #2760); D-N17's interim (the owner hasn't created the identity); Lambert's persona and Mother's roster line (inactive until N3L, but not yet marked superseded). |
| **N1**: the crew's half, live | yes | yes, by the crew | — | yes: Dallas's challenge, accepted | no | Relay event `d8245a5b`. Recorded in PR #69 (not merged). Posted to squad-ops #3531 on 2026-12-20 by role and interface. The Spark lane is folding it into matrix revision 6, and has corrected row 3 (the deploy record isn't served yet; squad-ops #3532). Row 4 is reconciled. |
| **N1**: #2760 | yes | answered | — | — | no | Closes when the owner removes `operator` from `campaign-review`. |
| **N1**: cost and throughput for gate item 6 | yes | yes, by the crew | — | yes: Dallas's two blocking objections, withdrawn at 10:34 ET | no | Ruling latency: 13 rulings, median 133 s, worst 44 min. A clean ruling costs $1.1264 reserved. **A: $2.82–$6.20 clean for the first attempt, $5.63–$12.39 with one rerun**, on matrix §7.4's 2–5 rulings and 0.7/1.7 h. Recorded in PR #69 and posted to squad-ops #3531. Reservations, not a bill. |
| **N1**: #3's probe | yes | code evidence | — | yes: the Spark lane confirmed it at `credentials.py:89` | no | The plan (§3) asks for the live reconciliation probe through the running server before closing. It hasn't been run, because it writes. |
| **N1**: the owner's pre-link checks (§2.14) | yes | — | — | — | no | The owner's. Not recorded. |
| **N1**: the gate | yes (2.11 §14) | — | — | — | no | Not scheduled. |
| **N2** | yes (§2.1, §2.10) | no | no | no | no | Live reading 17: no `crewctl work`, no writer App. Live reading 9: no ledger; `/opt/nostromo/state/budget/` is empty. The token-report wrapper still fails (reading 10). |
| **N3** | yes (§2.6) | no | no | no | no | squad-ops `main`: 5 required checks, 0 approvals, no code owners; namespace rulesets active. Gate item 3 may change §2.6 (the fork model; see the roadmap). The workspace is squad-ops #3601, with no design yet. |
| **N3L** | yes (§2.14) | no | no | no | no | Lambert's unit is disabled. Off the critical path. |
| **N4** | yes | no | no | no | no | squad-ops #3539 and #3540 show no activity on A. #56 is unmeasured. |
| **N5** | yes (2.11 §14) | — | — | — | — | Waits on A. The lanes cut it. |
| **N6** | yes | no | no | no | no | squad-ops #3532 and #3533 are designs only. Spark booted 12-06, Jetson 11-21, and no drill. The **Jetson's newest relay backup is 78 days old, with no schedule** (reading 15). #16 is open. |
| **N7–N10** | yes | — | — | — | — | Not started. No held-out custodian account exists (reading 22). #1 is open. |
| **N11** | yes | — | — | — | — | Not started. |
| **N12** | yes (§8.1) | — | — | — | — | The graduated crew's own assignment. No Claude Code session writes it. |

## G1 to G13

None is met. A row is read once, at N11. This table shows how far its evidence has come.

| Row | Evidence so far | What it still needs |
|---|---|---|
| G1 The 2.11 claim | none | A, B, C, D and the final demonstration |
| G2 No silent failure, no lane | **One unplanned intervention, already on record.** In N1 the crew reported done on an artifact that hadn't landed, and the owner's session caught it (PR #69's evidence file). N1 is a guided step, not an exercise, so it isn't an exercise attempt. It is still reported, not hidden. | B0's detection; zero in the exercises |
| G3 Durable state and restart | none | §2.1's done-when; one reboot recovered |
| G4 Counted isolation | none; #1 is open | #1 in full before C |
| G5 Communication and Mother | B0 conditions 1–2 measured (PR #68) | Conditions 3–5; Mother's bound through B; every detection reaching the owner |
| G6 Structural governance | squad-ops: required checks, and namespace rulesets (verified for Ripley and Parker only, DEV-006) | Non-author review, merge restriction and code owners on both repositories, with negative tests and a readback; a planted defect caught; WP-7's probes |
| G7 Economics | Provider-side caps; budget-watch at exhaustion (reading 8) | The ledger, admission, the monthly reconciliation, the measures, a 3.0 forecast |
| G8 Release preparation | none | A 2.11.x candidate prepared by the crew |
| G9 Planning | The crew's half with live readings (PR #69, squad-ops #3531) | The owner's merge; an adopted 2.11.x patch plan |
| G10 Knowledge and governance | The Constitution at 1.0, loaded by every active role; `GOVERNANCE.md` exists | GOVERNANCE complete at evidenced maturity; the lessons path; the Platform Spec amended. The README is current except that **NIP-05 handles look unserved** (`nostr.json` returns no names), which contradicts it. |
| G11 Open items | #1, #3, #16, #43, #56 open | Closed, or carried with an owner (#43 already carried) |
| G12 Delegation mechanics | none | The executor and the deploy command, built and tested, grant disabled |
| G13 The owner's decision | — | Last |

## The direction's priorities, by state

| Priority | Where it stands | Next act, and whose |
|---|---|---|
| B0 communication reliability | Conditions 1–2 implemented and measured; 3–5 designed | The owner merges #68; Claude builds 3–5 |
| Constitution deployment and verification | Deployed, and loaded by every active role (shown in the launch logs) | Independent verification: Dallas or the owner reads the launch logs |
| Durable engineering state | Designed | N2: `crewctl work` and its App, after the gate |
| Structural governance | Partly enforced on squad-ops; none on Nostromo | Nostromo `main`'s protection (N0b), then N3 after gate item 3 |
| Economic admission and cost measurement | Caps and budget-watch only | The crew's item 6 figures now; the N2 ledger; the token-report fix |
| Independent engineering workspaces | Account isolation only | N3, with squad-ops #3601 and D-N15's runner |
| Spark isolation | Not enforced (#1) | #1's admission half at N3, in full before C |
| Restart recovery | Crew uptime only; relay backup stale | A scheduled relay backup and a restore drill (N6). **The stale backup is a risk now, not at N6.** |
| Independent review and evaluation | The review path is armed but unused since 10-01; no custodian | R1's custodian, after gate item 2 |

## Mandatory Claude intervention, tracked

These are the acts a Claude Code session must do today for commissioning to move. "By design"
means the plan keeps it with a specialist, and it isn't counted against G2.

| # | Intervention | Why it's needed now | What removes it | By design? |
|---|---|---|---|---|
| 1 | Briefing the crew on each step, from the owner's key | No work item names a holder; Mother doesn't route engineering | N2's `crewctl work`; N4's loop | no |
| 2 | Catching a "done" on an artifact never read back (N1) | The crew reported completion on an edit that had written `-` | A crew lesson (read back before done) and the knowledge canvas (§2.11); counted under G2 if it recurs in an exercise | no |
| 3 | Recording crew results in Nostromo | The crew doesn't write to Nostromo (GOVERNANCE §1) | — | **yes** |
| 4 | Posting the operator's half to squad-ops #3531 (done 2026-12-20, twice) | The crew has issue write by its App grant, but write proof isn't commissioned (rows 12, 15) | N4: the crew posts its own SquadOps records | no |
| 5 | Coordinating with SquadOps's lanes (2.11 §8) | The crew holds no lane channel | Graduation: lanes become specialists, and the crew coordinates by issue and PR | no |
| 6 | Nostromo deploys and rollouts | D-N9: Nostromo's deploys stay owner-authorized | — | **yes** |
| 7 | Building guards (B0, the writer, the ledger, the executor, the deploy command) | D-N3: the crew doesn't write its own guardrails | — | **yes, until graduation** |
| 8 | SquadOps deploys, logs, worker recovery and merges | Matrix rows 3, 6, 13, 17, 18 and 20 need a lane today | squad-ops #3532, #3533, #3536, #3538; N6, N9 | no |
| 9 | Relay backups | None is scheduled | A backup timer and a restore drill, at N6 or sooner | no |

## Found while reading, outside the steps

- **The Jetson's newest relay backup is from 2026-10-03,** and nothing schedules one.
- **NIP-05 handles:** the README says the relay serves them, but `/.well-known/nostr.json` returns
  no names.
- **MinIO:** the pinned images no longer download from quay.io. The Jetson has them cached and the
  running stack is fine, but a reinstall would fail (PR #68's finding; live reading 16).
- **The squad-ops rulesets are named `nostromo-<role>-branches`.** That's a Nostromo name in
  squad-ops's settings, the known bleed. Rename them at N3, when the rulesets are reworked anyway.
- **A relay 403 at the end of every turn.** Every active role's journal shows one `POST /events
  returned non-retriable HTTP 403 Forbidden` as each turn ends: 4 for Dallas, 4 for Mother, 3 for
  Ripley and 1 for Ash since 2026-12-16. That includes turns whose replies landed, so it's a harness
  event the relay refuses, not a message. It is harmless today. B0's health signal (condition 3)
  must tell it apart from a refused reply, or it will page on every turn.
- **squad-ops #3626 changes the operator's ruling load.** A plan whose every proposal failed now
  waits for a supervisor at the plan gate. The gate route's request is unchanged, and its response
  only gained an always-empty field (the Spark lane's reading). That belongs in A's scope, not in a
  client change.
- **The role clones are behind main.** Ash's clone was at `12cc508e` against origin's `e07f8251`.
  Ash read through `origin/main`, so the readings stand, but the clones' freshness should be a
  workspace check at N3.
