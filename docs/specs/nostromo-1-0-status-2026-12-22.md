# Nostromo 1.0 commissioning: status on 2026-12-22

**A reading, not a decision.** It is assessed against the adopted
[1.0 commissioning plan](nostromo-1-0-commissioning-plan.md) (revision 4), squad-ops's 2.11 plan
(revision 8) and its commissioning matrix (revision 11, squad-ops `main` at `850db733f`). It comes
from the owner's direction of 2026-12-20. The live readings are numbered at the end. They were taken
read-only on 2026-12-22 between 15:19 and 15:25 ET, unless one says otherwise.

## In short

- **B0 is done.** Its five conditions were met by 2026-12-21, and the health signal (comms-watch) runs on
  the Spark.
- **Next is the rest of N0b:** protecting `main` (#92), and taking `operator` off the review client (#95,
  then the owner's live step).
- **The 2.11 gate is nearly ruled.** The owner approved five of its six items on 2026-12-21. Item 3 waits
  for one ruling: who may tag and publish SquadOps's releases.
- **Nothing in N2 or later has been built** on this side.

## What waits on the owner

| What | Ready when |
|---|---|
| Merging #95, #92, #69 and #70, which carries this page | Each has an outside review at its exact head |
| Taking `operator` off `campaign-review` in the live realm | #95 is merged, and no Campaign is running |
| Approving that #92's ruleset is applied to `main`, then read back | #92 is merged |
| Creating the separate GitHub identity for AI sessions (D-N17) | Now |
| Ruling on the [release roadmap](nostromo-release-roadmap.md) (D-N20) | #70 is reviewed |
| Ruling on gate item 3: who may tag and publish SquadOps's releases (squad-ops's `docs/plans/2-11-change-control-design.md` §2.7). The roadmap's conflict 6 raises a second point for it: that design leaves no place for the crew's merge executor (D-N5) | Now |
| The checks before linking the Claude credits (plan §2.14) | Now |
| Issue #3: closing it on the code evidence, or asking for the live probe | Now |

## How to read the states

Five states, each a separate claim:

| State | Meaning | What evidences it |
|---|---|---|
| **Designed** | Specified in an adopted document | The plan's section |
| **Implemented** | Built, in a pull request or on `main` | The PR or commit |
| **Deployed** | Running where it's used: the Spark, the relay, GitHub's settings | A live reading |
| **Independently verified** | Shown working by someone other than its builder: the crew's reviewing role, the SquadOps lane, or an outside reviewer | That party's record |
| **Accepted by the owner** | The owner's merge, ruling or recorded acceptance | The merge, or the ruling |

- **A Claude Code session's own check of its own build is not independent.** Where that is the only
  check, the state says no.
- **These are states of work.** GOVERNANCE.md §6's maturity levels (documented, adopted, enforced,
  verified) are states of rules. They sit side by side; neither replaces the other.

## The earliest incomplete prerequisite on the critical path

The critical path (plan §7): N0a → B0 → **structural governance** → rungs 1–3 → A → the deploy
route → B → #1 → C → rung 4 → D → the final demonstration → graduation.

**N0a and B0 are complete, so structural governance is next.**
- **On this repository** it starts with `main`'s protection. #92 holds the ruleset and the script that
  proves it. All 18 cases passed in an isolated public repository on 2026-12-21. `main` itself is still
  unprotected (reading 9).
- **On squad-ops** it is gate item 3, then N3.

**Two limits of B0 stay open:**
- **The automatic message to the owner's phone** hasn't been seen live. Exercise B exercises it (plan §7,
  N7).
- **Nothing reports the Spark itself going down** (#91).

## N0a to N12

| Step | Designed | Implemented | Deployed | Independently verified | Accepted | Evidence and what's left |
|---|---|---|---|---|---|---|
| **N0a** | yes | yes | yes | no | yes | The Buzz rebuild to cc28660, the README's command, the stale copy removed: PR #63, merged 2026-12-10. **Complete.** The rollout's checks were Claude's own. |
| **N0b**: B0 conditions 1–2 | yes | PR #68 | n/a (a rehearsal) | yes: the outside reviews of #68 | yes | Measured on 2026-12-16, and again on 2026-12-20 on relay 0.3.0 with evidence of the replay itself. **Complete.** Not covered: a drop in mid-replay, and a relay restart. |
| **N0b**: B0 conditions 3–5 | yes | PRs #82, #85, #86, #88 | yes (reading 3) | yes: the outside reviews of #82, #85, #88 and #89 | yes | Installed and accepted live on 2026-12-21. An idle role was frozen, and the owner saw both posts in `#nostromo`: unreachable, then recovered. **Complete,** with the two limits above. No outside review is on record for the final commits of #86, #83 (the rehearsal) and #80 (the design). |
| **N0b**: CI | yes | PRs #67, #90 | yes, on GitHub | the outside review of #90 | yes | Both jobs run on every PR, and #90 fixed a random failure. **They aren't required** until #92's ruleset is applied, so they don't hold yet. |
| **N0b**: `main`'s protection | yes | PR #92, in review | no (reading 9) | no | no | Proved in the isolated repository. Left: the review, the merge, the owner's approval to apply it, and the readback. `CODEOWNERS` comes with N3. |
| **N0b**: `GOVERNANCE.md`, `AGENTS.md` | yes | PR #65 | yes (in the release) | yes: the outside review of #65 | yes | **Complete** as documents. Their rules are at the maturity each row states. |
| **N0b**: Constitution 1.0 | yes | PR #66 | yes | no | yes | All six active roles' launch logs showed it on 2026-12-16, and again on the morning of 2026-12-20. **The done-when holds.** Claude read the logs; no one else did. The roles restarted that evening on releases that hold the same file (readings 2 and 4). Those logs weren't read for this page. |
| **N0b**: operative conflicts | yes | PR #94; PR #95, in review | not yet in the live realm | yes: the outside review of #94 | #94 | **Resolved:** the Constitution's version 0 mission. **Superseded by D-N12:** Lambert's persona and Mother's roster line, whose texts change at N3L. **Interim, and named so:** D-N17's control. **Open:** the review client's `operator` role, until the owner takes it off and fresh tokens show it gone. |
| **N1**: the crew's half, live | yes | yes, by the crew | — | yes: Dallas's challenge, accepted | no | Recorded in PR #69, in review. The SquadOps lane joined it to the matrix in revision 6 (2026-12-20). |
| **N1**: squad-ops #2760 | yes | answered | no | — | no | Closes on the owner's word, once fresh tokens show `operator` gone. |
| **N1**: cost and throughput for gate item 6 | yes | yes, by the crew | — | yes: Dallas's two blocking objections, withdrawn | yes: gate item 6, 2026-12-21 | 13 rulings, median 133 s, worst 44 min. A clean ruling costs $1.1264 reserved. **Exercise A: $2.82–$6.20 for the first attempt, $5.63–$12.39 with one rerun.** Reservations, not a bill. |
| **N1**: #3's probe | yes | code evidence | — | yes: the Spark lane confirmed it at `credentials.py:89` | no | The plan (§3) asks for the live probe through the running server before closing. It hasn't been run, because it writes. |
| **N1**: the owner's pre-link checks (§2.14) | yes | — | — | — | no | The owner's. Not recorded. |
| **N1**: the gate | yes (2.11 §14) | — | — | yes: two outside reviews of items 1–3 | five of six items | Items 1, 2, 4, 5 and 6 were approved on 2026-12-21. Item 3 waits for the ruling on release authority. |
| **N2** | yes (§2.1, §2.10) | no | no | no | no | No `crewctl work` and no writer App (reading 6). No ledger (reading 5). The token-report wrapper was fixed in #76 and #77. Its price table is stale: last checked on 2026-10-30, and one promotion ended on 2026-11-21. |
| **N3** | yes (§2.6) | no | no | no | no | squad-ops `main`: 5 required checks, 0 approvals, no code owners; namespace rulesets active (reading 10). Gate item 3's design would change how §2.6 is met there, and names no place for the merge executor (the roadmap's conflict 6). The workspace is squad-ops #3601, with no design yet. |
| **N3L** | yes (§2.14) | no | no | no | no | Lambert's unit is disabled (reading 2). Off the critical path. |
| **N4** | yes | no | no | no | no | The gate set exercise A's scope: one Campaign of one increment, on a played product. squad-ops #3539 and #3540 show no activity on it. #56 is unmeasured. |
| **N5** | yes (2.11 §14) | — | — | — | — | Waits on A. The lanes cut it. |
| **N6** | yes | no | no | no | no | The deploy route's and the worker's designs were approved on 2026-12-21 (squad-ops #3532, #3533), and aren't built. The Spark last booted on 2026-12-06 (reading 1), and there has been no drill. The relay's newest backups were taken by hand on 2026-12-20; none is scheduled. #16 is open. |
| **N7–N10** | yes | — | — | — | — | Not started. The gate put exercise B on a web product. SquadOps merged its held-out evaluation work on 2026-12-22 (squad-ops #3646, #3647, #3648). No custodian account exists on this side (reading 7). #1 is open. |
| **N11** | yes | — | — | — | — | Not started. |
| **N12** | yes (§8.1) | — | — | — | — | The graduated crew's own assignment. No Claude Code session writes it. |

## G1 to G13

None is met. A row is read once, at N11. This table shows how far its evidence has come.

| Row | Evidence so far | What it still needs |
|---|---|---|
| G1 The 2.11 claim | none | A, B, C, D and the final demonstration |
| G2 No silent failure, no lane | B0's detection is live. **One unplanned intervention is on record:** in N1 the crew reported done on an artifact that hadn't landed, and the owner's session caught it (PR #69's evidence file). N1 is a guided step, not an exercise attempt. It is still reported, not hidden. | Zero in the exercises |
| G3 Durable state and restart | none | §2.1's done-when; one reboot recovered |
| G4 Counted isolation | none; #1 is open | #1 in full before C |
| G5 Communication and Mother | B0's five conditions met | Mother's bound through B; every detection reaching the owner |
| G6 Structural governance | squad-ops: required checks, and namespace rulesets (verified for Ripley and Parker only, DEV-006). Nostromo: a ruleset proved in an isolated repository, not applied (#92) | Non-author review, merge restriction and code owners on both repositories, with negative tests and a readback; a planted defect caught; WP-7's probes |
| G7 Economics | Provider-side caps; budget-watch at exhaustion (reading 3) | The ledger, admission, the monthly reconciliation, the measures, a 3.0 forecast |
| G8 Release preparation | none | A 2.11.x candidate prepared by the crew |
| G9 Planning | The crew's half joined the matrix, and the owner approved gate item 6 on its figures | Merging PR #69; an adopted 2.11.x patch plan |
| G10 Knowledge and governance | The Constitution at 1.0, loaded by every active role; `GOVERNANCE.md` exists | GOVERNANCE complete at evidenced maturity; the lessons path; the Platform Spec amended |
| G11 Open items | #1, #3, #16, #43, #56 and #91 open | Closed, or carried with an owner (#43 already carried) |
| G12 Delegation mechanics | none | The executor and the deploy command, built and tested, grant disabled |
| G13 The owner's decision | — | Last |

## The direction's priorities, by state

| Priority | Where it stands | Next act, and whose |
|---|---|---|
| B0 communication reliability | **Done,** 2026-12-21 | Exercise B exercises the automatic phone message. #91 is its own item |
| Constitution deployment and verification | Deployed, and loaded by every active role (shown in the launch logs) | Independent verification: Dallas or the owner reads the launch logs |
| Durable engineering state | Designed | N2: `crewctl work` and its App, after the gate |
| Structural governance | Proved for this repository but not applied; partly enforced on squad-ops | The owner: #92, then applying it. N3 follows gate item 3 |
| Economic admission and cost measurement | Caps and budget-watch only. The crew's figures for A are approved | N2's ledger and its price table |
| Independent engineering workspaces | Account isolation only | N3, with squad-ops #3601 and D-N15's runner |
| Spark isolation | Not enforced (#1) | #1's admission half at N3, in full before C |
| Restart recovery | Crew uptime only; relay backups by hand | A scheduled relay backup and a restore drill, at N6 or sooner |
| Independent review and evaluation | The review path is armed (reading 3), and was unused from 10-01 to 12-20, when its journal was last read. No custodian | R1's custodian on this side. Gate item 2 is approved |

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
| 7 | Building guards: B0 (done), then the writer, the ledger, the executor and the deploy command | D-N3: the crew doesn't write its own guardrails | — | **yes, until graduation** |
| 8 | SquadOps deploys, logs, worker recovery and merges | Matrix rows 3, 6, 13, 17, 18 and 20 need a lane today | squad-ops #3532, #3533, #3536, #3538; N6, N9 | no |
| 9 | Relay backups | Taken by hand, at upgrades. None is scheduled | A backup timer and a restore drill, at N6 or sooner | no |

## Found while reading, outside the steps

- **The relay's backups are by hand.** The two newest are from 2026-12-20, taken for the upgrade to 0.3.0
  (`infrastructure/jetson/evidence/relay-upgrade-2026-12-20.md`). The one before them was 78 days old.
- **The squad-ops rulesets are named `nostromo-<role>-branches`** (reading 10). That's a Nostromo name in
  squad-ops's settings, the known bleed. SquadOps's change-control design keeps them until its own check is
  required.
- **A relay 403 at the end of every turn is known and harmless.** The relay refuses each turn's usage
  report, because no owner is registered for the crew's agents (PR #75). comms-watch counts it apart from
  a refused reply.
- **squad-ops #3626 changes the operator's ruling load.** A plan whose every proposal failed now waits for
  a supervisor at the plan gate. That belongs in A's scope, not in a client change.
- **The role clones can fall behind main.** Ash's was at `12cc508e` against origin's `e07f8251` on
  2026-12-16. Their freshness should be a workspace check at N3.

## Live readings

| # | What | How | Result |
|---|---|---|---|
| 1 | The Spark | `who -b`; `systemctl --failed` | Last booted 2026-12-06 10:54 ET. No failed units |
| 2 | The crew's roles | `systemctl show nostromo@<role>` | Six active, with 0 restarts since 2026-12-20: Ash, Ripley, Dallas and Parker started at 21:36–21:38 ET on `57a42d3`, Mother and Brett at 22:53 ET on `5b6b1a3`. Lambert is disabled |
| 3 | The services | `systemctl list-units 'nostromo*'`; `systemctl show` | comms-watch active since 2026-12-21 21:52 ET, with 0 restarts. budget-watch, the broker and the campaign watcher active since 21:30 ET that day. The five campaign timers are waiting |
| 4 | The release | `deploy-spark.sh status`; `releases.jsonl` on the Spark; `git` | `55379c0` is live. `main` is four merges ahead (#89, #90, #93, #94). `instructions.md` is the same 14,636 bytes in `fcd4d45`, `57a42d3`, `5b6b1a3`, `55379c0` and `main` |
| 5 | A budget ledger | `ls /opt/nostromo/state/budget` | Empty |
| 6 | Engineering work state | `git grep "crewctl work"` in the code | None |
| 7 | A held-out custodian | `getent passwd` on the Spark | None |
| 8 | The relay | NIP-11, and `nostr.json?name=<role>`, over HTTPS | Version 0.3.0. All seven roles' name handles are served, and match the manifest |
| 9 | Nostromo's `main` | GitHub's API, under the owner's account | "Branch not protected", no rulesets, no `CODEOWNERS`. No tags or releases |
| 10 | squad-ops's `main` | The same | Five required checks, admins held to them, 0 approvals, no code-owner review, no push restrictions. Seven `nostromo-<role>-branches` rulesets, active |
| 11 | Campaigns | `campaignctl tracked`, a read, at 14:31 ET | All 16 the broker tracks are `completed` |

**Not read for this page:** the roles' journals, comms-watch's own state, the Jetson, and the live
Keycloak realm.
