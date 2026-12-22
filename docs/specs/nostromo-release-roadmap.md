# Nostromo's release roadmap: 0.1 to 1.0

**Status: PROPOSED, 2026-12-20; conflict 6 rewritten 2026-12-22. For the owner's adoption, which comes
before any tag.** It comes from the owner's direction of 2026-12-20, and it amends one line of the
[1.0 commissioning plan](nostromo-1-0-commissioning-plan.md) §2.12 (conflict 1 below). Adopting it
is decision D-N20. Nothing here is tagged, and no release is declared complete, until its evidence
is read.

## What a release is here

- **A release is a name for evidence, not for a deploy.** Deploys stay per commit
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

| Release | Plan steps | Acceptance evidence (from the plan) | G-rows it advances | Prerequisites | Issues |
|---|---|---|---|---|---|
| **0.1 Governed crew foundation** | N0a, N0b, N1 and the gap-assessment gate | **N0a:** the Buzz rebuild, the README's command, the stale copy removed. **N0b:** B0's five conditions (§2.2), CI for the suite, `main`'s protection verified in the isolated test repository, `GOVERNANCE.md` and `AGENTS.md`, the Constitution 1.0 loaded by every active role (shown in the launch logs), and the operative conflicts resolved. **N1:** the crew's half of the matrix with live readings, the answer to squad-ops #2760, the crew's baseline cost and throughput for gate item 6, #3's probe, and the owner's pre-link checks. **The gate:** the owner's ruling on its six items. | G5 (B0), G9 (the crew's half), G10 (the Constitution), G11 (#3) | none | B0, #3; squad-ops #3531, #2760 |
| **0.2 Durable engineering organization** | N2 | `crewctl work` with D-N2's App: its authority checks and the seven negative tests (§2.1). The three contracts. The budget ledger with admission, reservation, failing closed and each turn's exposure bounded (§2.10). One price table, with Claude session reporting. Credit validation, then the old Dallas path disabled. | G3 (§2.1's done-when, in part), G7 (the ledger's measures begin) | 0.1; the owner's Console and App steps | #16 is not due until B |
| **0.3 Controlled engineering** | N3 (with N3L alongside, never as a condition) | §2.6's structural controls on both repositories, with negative tests and a production readback. The guard manifest and `CODEOWNERS`. The workspace with lease admission (#1's admission half). D-N15's execution boundary. Implementing roles kept away from held-out material. | G6 (the controls), G4 (admission half) | 0.2; the owner's settings; gate item 3's ruling; squad-ops #3538, #3601 (the place to work; #3537 closed as docs only) | #1 (admission half) |
| **0.4 Guided engineering and Exercise A** | N4, N5 | The engineering loop on real issues, rungs 1–3: Ripley files, Parker or Lambert implements on a card, Dallas reviews the commit, the owner merges, a lane deploys rung 3. Exercise A passed. #56's bounded measurement. The broker re-read against the 2.11 API. The delegation draft begun. The crew-side lines of 2.11.0's floor read. | G1 (A), G6 (a non-author approval on every crew merge so far), G5 (#56) | 0.3 | #56; squad-ops #3539, #3540 |
| **0.5 Operational independence and Exercise B** | N6, N7 | The broker's deploy command, with the crew's own failed deploy, rollback and recovery. #16. The restart drill, the reboot and the backup. Dallas's identity built for R1 and D8. Exercise B passed, with Mother measured and B0's signal live. | G1 (B), G3 (one Spark reboot recovered from the record), G5 (Mother inside the bound through B; every detection reached the owner), G12 (the deploy command) | 0.4; squad-ops #3532 (the route) | #16; squad-ops #3532, #3533, #3536 |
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

## Mechanics, at the first tag

1. **`CHANGELOG.md` starts at 0.1.** Each section is written from the merged pull requests, with an
   evidence index that links each acceptance row to its record.
2. **The version markers move with the tag, in the release pull request.** These are
   `pyproject.toml` `version` and `.plugin/plugin.json` `version`. A test checks that they equal the
   newest tag's version, once a tag exists. SquadOps's markers drifted (squad-ops #336, #789); this
   test stops that here.
3. **The owner creates the tag and the GitHub release** on the merged commit.

## Conflicts with the adopted plan

1. **§2.12 says "`v1.0.0` on the commit live at graduation, with a changelog from then."** Tags from
   0.1, and a changelog from 0.1, change that line. **Proposed amendment:** "Nostromo's own releases
   follow [the release roadmap](nostromo-release-roadmap.md): 0.1 to 0.9 name evidence read at each
   step, and `v1.0.0` is the commit live at graduation." Graduation's meaning is unchanged.
2. **The markers already read `0.1.0`,** set when the repository was scaffolded, not by any release.
   The roadmap doesn't treat that as 0.1. The markers are reset at the first release pull request,
   or left where they are and checked from then on. **Until the owner tags, `0.1.0` claims nothing.**
3. **N3L sits beside N3.** Lambert's activation is off the critical path, and "graduation must not
   depend on it" (plan §2, §2.14). No release lists it as acceptance. If she is active, her
   qualification is reported in the release notes.
4. **Exercise windows.** A tag never falls inside one (plan §7, from N7). The roadmap's 0.5 to 0.9
   are cut between attempts.
5. **The release names are labels, not claims.** For example, "Operational independence" at 0.5
   doesn't mean the crew is independent for every row. The stage of each matrix row stays the
   matrix's reading (2.11 §4; squad-ops #3531).

6. **Gate item 3 would change how 0.3 is met on squad-ops, and it touches the merge executor.** SquadOps's
   change-control design (revision 2, 2026-12-21) waits for the owner's ruling.
   - **What changes:** one required check, from an App of its own, reads who wrote and pushed a commit, which
     paths it touches, and who reviewed that exact commit. The plan's §2.6 asks for the same results from
     GitHub's own settings: a required approval, voided by a later push. Once the owner rules, §2.6's
     squad-ops column is amended to match, and 0.3 is accepted on §2.6 as it then stands.
   - **What has to be settled with it:** both plans set a bounded merge delegation at graduation (2.11's §5
     and D10; §2.6 and D-N5 here). Here it runs through the merge executor, built before graduation with its
     grant off. The design lets no App of the operator's merge into `main`, and doesn't mention the delegation.
   - **The roadmap chooses neither.**
   - **A stale reference, to correct in the plan:** D-N15 cites "squad-ops #3537/#3538's workspace", which is
     now squad-ops #3601.

None of these adds a graduation requirement. Conflict 1 needs the owner's ruling. Conflict 6 is the gate's.
Conflicts 2–5 are how the roadmap stays inside the plan.
