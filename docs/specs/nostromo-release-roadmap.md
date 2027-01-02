# Nostromo's release roadmap: 0.1 to 1.0

**Status: adopted by the merge of PR #70, and a proposal until then (decision D-N20).** It comes from
the owner's direction of 2026-12-20. On 2026-12-22 the owner supported it in principle, and asked for
it back for final adoption, corrected and reviewed again. It amends one line of the
[1.0 commissioning plan](nostromo-1-0-commissioning-plan.md), §2.12, in the same pull request
(conflict 1 below). Adopting it tags nothing and declares no release.

## What a release is here

- **A release is demonstrated capability,** shown against its acceptance criteria below. Merged work
  alone never makes one.
- **It names evidence, not a deploy.** Deploys stay per commit
  (`/opt/nostromo/releases/<sha>`, `RELEASE.json`, `releases.jsonl`; `docs/runbooks/deployment.md`),
  and a deploy needs no version. A tag marks the merged commit on which a release's acceptance
  evidence was read.
- **A release adds no requirement.** Each one is accepted on work packages, done-when conditions and
  graduation rows the adopted plan already holds. Where this document lists acceptance evidence, it
  cites the plan's own words, and the plan governs if the two ever differ (GOVERNANCE.md §2).
- **A release doesn't pass a graduation row.** A graduation row is read once, in the handover record,
  at N11 (plan §6). A release can show only that the row's evidence is part-way there. The status
  assessment
  ([nostromo-1-0-status-2026-12-22.md](nostromo-1-0-status-2026-12-22.md)) uses the same
  vocabulary.
- **Who does what.**
  - **The owner tags.** The owner keeps tagging and releasing (D-N4 for SquadOps; for Nostromo, the
    owner's merge under D-N17's interim).
  - **A Claude Code session prepares each release when asked:** the changelog section, the evidence
    index and the version markers. The crew doesn't write to Nostromo (GOVERNANCE.md §1), so this
    stays specialist work after 1.0 too. That's by design, not a dependence to remove.
  - **Dallas may review the release pull request,** advisory, as for any lane pull request
    (D-N17).
- **No tag in an exercise window.** From N7, nothing is built in an exercise window (plan §7). A
  release is cut between windows, on the commit the next attempt's configuration record names
  (plan §6).

## The releases

Each release closes when **every** row of its acceptance column has evidence that has been read,
and the owner adopts it. Stages and classes of act are 2.11's. G-rows are the plan's §6; N-steps
are its §7.

**Releases 0.1 to 0.5 also have live tests that the owner watches in Buzz** (the owner's request of
2026-12-26): [live-tests.md](../runbooks/live-tests.md).

| Release | Plan steps | Acceptance evidence (from the plan) | G-rows it advances | Prerequisites | Issues |
|---|---|---|---|---|---|
| **0.1 Governed crew foundation** | N0a, N0b, N1 and the gap-assessment gate | **N0a:** the Buzz rebuild, the README's command, the stale copy removed. **N0b:** B0's five conditions (§2.2), CI for the suite, `main`'s protection verified in the isolated test repository, `GOVERNANCE.md` and `AGENTS.md`, the Constitution 1.0 loaded by every active role (shown in the launch logs), and the operative conflicts resolved. **N1:** the crew's half of the matrix with live readings, the answer to squad-ops #2760, the crew's baseline cost and throughput for gate item 6, #3's probe, and the owner's pre-link checks. **The gate:** the owner's ruling on its six items. | G5 (B0), G9 (the crew's half), G10 (the Constitution), G11 (#3) | none | B0, #3; squad-ops #3531, #2760 |
| **0.2 Durable engineering organization** | N2 | `crewctl work` with D-N2's App: its authority checks and the seven negative tests (§2.1). The three contracts. The budget ledger with admission, reservation, failing closed and each turn's exposure bounded (§2.10). One price table, with Claude session reporting. The Claude credits aren't a condition (D-N22). | G3 (§2.1's done-when, in part), G7 (the ledger's measures begin) | 0.1; the owner's App step | #16 is not due until B |
| **0.3 Controlled engineering** | N3 (with N3L alongside, never as a condition) | §2.6's structural controls on both repositories, with negative tests and a production readback. The guard manifest and `CODEOWNERS`. The workspace with lease admission (#1's admission half). D-N15's execution boundary. Implementing roles kept away from held-out material. | G6 (the controls), G4 (admission half) | 0.2; the owner's settings; the sessions' own GitHub App (D-N17, D-N22); §2.6 as amended for squad-ops (D-N23, conflict 6); squad-ops #3538, #3601 (the place to work; #3537 closed as docs only) | #1 (admission half) |
| **0.4 Guided engineering and Exercise A** | N4, N5 | The engineering loop on real issues, rungs 1–3: Ripley files, Parker implements, or Brett on a card, Dallas reviews the commit, the owner merges, a lane deploys rung 3. Exercise A passed. #56's bounded measurement. The broker re-read against the 2.11 API. The delegation draft begun. The crew-side lines of 2.11.0's floor read. | G1 (A), G6 (a non-author approval on every crew merge so far), G5 (#56) | 0.3 | #56; squad-ops #3539, #3540 |
| **0.5 Operational independence and Exercise B** | N6, N7 | The broker's deploy command, with the crew's own failed deploy, rollback and recovery. #16. The restart drill, the reboot and the backup. Dallas's identity built for R1 and D8. Exercise B passed, with Mother measured and B0's signal live. | G1 (B), G3 (one Spark reboot recovered from the record), G5 (Mother inside the bound through B; every detection reached the owner), G12 (the deploy command) | 0.4; squad-ops #3532 (the route) | #16; squad-ops #3532, #3536 |
| **0.6 Independent evaluation and Exercise C** | N8 | #1 complete before C's pre-registration. Held-out custody and Dallas's play under the gate's design. Exercise C passed. | G1 (C), G4 (#1 in full) | 0.5; squad-ops #3541, #3534, #3535 | #1 |
| **0.7 Independent framework improvement and Exercise D** | N9 | Rung 4 and Exercise D, both deployed by the crew's route. The reviewer challenge. The merge executor built and tested, its grant disabled. The delegation draft final. | G1 (D), G6 (Dallas caught a planted defect), G12 (the executor) | 0.6 | squad-ops #3538 |
| *(0.8 unused)* | — | The plan has no step between N9 and N10. Numbering stays as directed rather than inventing one. | — | — | — |
| **0.9 Graduation candidate** | N10 | The final demonstration passed on the configuration proposed for handover, with nothing built. A 2.11.x release candidate prepared by the crew (G8). An adopted 2.11.x patch plan (G9). Ash reads the 3.0 context as it lands. **The 0.9 tag is that configuration's name** in the attempt record. | G1 (the final demonstration), G8, G9 | 0.7 | squad-ops #3543 |
| **1.0 Owner-approved graduation** | N11 | The handover record. Knowledge transferred. `GOVERNANCE.md` complete (G10). Open items closed or carried with an owner (G11). Each month inside the ceiling, read from the provider records (G7). Zero SILENT_FAIL and zero unplanned interventions on the crew's side (G2). **The owner's decision (G13), then `v1.0.0`.** | G1–G13, read together, once | 0.9 | squad-ops #3544; every open Nostromo issue (G11) |

**After 1.0:** N12, the crew's proposal of the SquadOps 3.0 plan, is the graduated crew's first
assignment (plan §8.1). It belongs to no Nostromo release, and no Claude Code session writes it.

## Versioning after 1.0

Versioning follows authority, because authority is what Nostromo governs:
- **Major:** a change to who may do what: the Constitution's authority, GOVERNANCE.md's decision
  rights, or the crew's mandate.
- **Minor:** a new role, guard or capability, or a Constitution change that doesn't move authority.
- **Patch:** fixes and documentation.

The Constitution keeps its own version (1.0, adopted 2026-12-15), and every Constitution change ships
in at least a minor Nostromo release.

## Mechanics, from the first release

1. **`CHANGELOG.md` starts at 0.1.** Each section is written from the merged pull requests, with an
   evidence index that links each acceptance row to its record.
2. **The release pull request raises the version, before its tag exists.** It adds the version's
   section to the changelog, and sets both version markers to it: `pyproject.toml` `version` and
   `.plugin/plugin.json` `version`.
3. **The owner creates the tag and the GitHub release** on the merged commit. Tags read `v0.1.0`,
   `v0.2.0` and so on.
4. **Two checks, because a release is first pending and then complete.** They come with the first
   release pull request.

   | Check | Runs | Passes when |
   |---|---|---|
   | **Pending** | On every pull request, and on `main` | Both markers agree. They equal the newest tag, or they are above it and the changelog has their section. With no tag yet, the first release's rule below |
   | **Completed** | On the tag, once the owner has pushed it | Both markers equal the tag, the changelog has its section and evidence index, and the commit is on `main` |

   - **The first release needs no earlier tag.** While no release tag exists, both markers read
     `0.1.0`, and the changelog has that section with its evidence index. The first release's pull
     request adds them, and the owner then creates `v0.1.0` on the merged commit.
   - **The first check never waits for a tag.** So it holds up neither the release pull request nor what is
     merged before the owner tags.
   - **The second check can't stop a tag that already exists.** It reports a wrong one, and the owner
     decides.
   - **What they are for:** SquadOps's markers drifted (squad-ops #336, #789).

## Conflicts with the adopted plan

1. **§2.12 said "`v1.0.0` on the commit live at graduation, with a changelog from then." Resolved by
   amending it.** PR #70 changes that line of the plan to: "**Nostromo's own releases (D-N20)** follow
   [the release roadmap](nostromo-release-roadmap.md), with version tags and a changelog from 0.1.
   0.1 to 0.9 each name capability shown against acceptance evidence this plan already asks for.
   `v1.0.0` is kept for the commit live at graduation." No earlier release weakens a graduation row,
   or stands in for one.
2. **The markers already read `0.1.0`. Resolved: that isn't a release.** They were set when the
   repository was scaffolded, and existing markers establish no historical release (the owner,
   2026-12-22). 0.1 exists once the owner tags `v0.1.0`.
3. **N3L sits beside N3.** Lambert's activation is off the critical path, and "graduation must not
   depend on it" (plan §2, §2.14). **She is a prerequisite of no release.** If she is active, her
   qualification is reported in the release notes.
4. **Exercise windows.** A tag never falls inside one (plan §7, from N7). The roadmap's 0.5 to 0.9
   are cut between attempts.
5. **The release names are labels, not claims.** For example, "Operational independence" at 0.5
   doesn't mean the crew is independent for every row. The stage of each matrix row stays the
   matrix's reading (2.11 §4; squad-ops #3531).
6. **Gate item 3 changes how 0.3 is met on squad-ops, and gives the merge executor a place. The owner
   approved its design on 2026-12-22.** That is SquadOps's `docs/plans/2-11-change-control-design.md`, at
   revision 3 (squad-ops #3664). It was tried on scratch repositories from 2026-12-24 to 27 and held
   (squad-ops #3538). None of it is in force, and each step that sets something up still waits for the owner's
   explicit word.
   - **Release authority:** official releases come from a public repository of their own, which only the
     owner can write to.
     - The owner alone creates, moves or deletes a release tag, starts a publication and completes it. That
       holds after graduation too.
     - Once a release is published, nobody can replace its files or move its tag there, the owner included.
       So they are checked first.
     - The crew may prepare a release, assemble its evidence, validate its artifacts and recommend
       publication. That is the owner's direction of the same day. The design doesn't repeat it.
     - An unofficial release page could still appear in the development repository. The owner accepts that
       risk, provided the official place is unmistakable, and an unauthorized publication is independently
       detected and reported. The design looks for one at each pull request event there, once a day and at
       each publication, and opens an issue for the owner.
   - **The merge executor,** approved as a design only: built and independently tested before graduation, and
     off. D-N5's conditions and 2.11's D10 hold, and the owner sets the delegation's bounds at graduation.
     - It is a small program with an identity of its own, in a repository only the owner can write to. No
       model runs in it.
     - No crew identity that writes or reviews a change can merge one, before the handover or after it.
     - It merges only the exact commit the crew's reviewing identity approved, with every required check
       green, no protected path touched, and a kind of change the owner named as routine.
     - It stays off through commissioning and exercise D. The owner's grant turns it on, at graduation. The
       executor reads the grant at each merge, and the owner ends it by taking it out.
     - Each merge leaves a record.
     - Protected paths, security, governance, privileged operations and every publication stay the owner's,
       with the grant or without it.
     - The lanes' temporary merges end at the handover, and never pass to the crew.
   - **Review, merge, deployment and publication stay four separate authorizations.**
   - **Settled by D-N23: the plan's §2.6, for squad-ops.** The plan's §9.4 says how each difference is
     settled, and why G6 is no weaker. 0.3 is accepted on §2.6 as amended. These differed, as read on
     2026-12-22:

     | | The plan | SquadOps's approved design |
     |---|---|---|
     | Who approves a change to `main` | Always somebody other than its author (§2.6) | One required check decides. The owner's own changes need nobody else. Nor do a lane's on an unprotected path, until the handover (the owner's ruling of 2026-12-21) |
     | Who merges | The owner and, once granted, the executor (§2.6) | The lanes too, until the handover |
     | While a release is open | The executor doesn't merge (§2.6, §2.12) | Not named |
     | Material architecture | Stays the owner's (§0, as in 2.11's D10) | Not named among what stays the owner's |
     | Where the executor is, and who builds it | On the broker's pattern (§2.6), and built by Nostromo (§5) | In SquadOps's owner-only repository. **Settled on 2026-12-25 (D-N22): SquadOps builds it,** and Nostromo checks it |
     | What its record holds | Also the merge commit, and later the deployed revision (§2.6) | Neither is named |
     | The operator-branch check | A control that §2.6 counts on | Removed, once the new check is required |
     | When a writing identity is added | Not before the controls are verified on both repositories (§2.6) | The lanes get theirs before `main` is restricted (its §4) |

     - **One more, from 2.11's plan (§5):** a rollback that restores a backup needs the owner's approval each
       time. §2.6 said that a rollback to the known-good revision needs none, and now says the same as 2.11's.
     - **A stale reference, corrected:** D-N15 cited "squad-ops #3537/#3538's workspace", which is squad-ops
       #3601. No separate runner is built there (D-N22).

   - **Revised on 2027-01-02: revision 4 (squad-ops #3961), followed by D-N28.** The owner approves each batch into
     `main` and each crew change to a protected path. The check runs in squad-ops, without an App or a repository of its own,
     and the lanes get no identities of their own before the handover. Where the executor is kept is open. The plan's §9.9
     has the details, and where this text or its table differs, that section holds.

Nothing here adds a graduation requirement or weakens one. Conflicts 1 and 2 are resolved here, and 3 to 5
are how the roadmap stays inside the plan. Conflict 6 is settled by the plan's amendments (D-N23, D-N28).
