# Nostromo governance

This is the entry point for how the Nostromo crew is governed. It says who decides what, which
source governs each subject, and how sure we are that each rule actually holds. It summarizes and
points to sources; it doesn't repeat them, and it never overrides an adopted decision. Where this
file misstates a source, the source governs and this file is fixed.

Adopted with revision 4 of the [1.0 Commissioning Plan](docs/specs/nostromo-1-0-commissioning-plan.md)
(owner, 2026-12-15). It is completed at the plan's N11, as graduation row G10.

## 1. Mandate

- **The crew engineers and operates SquadOps.** It plans, builds, reviews, tests and prepares
  SquadOps releases, and runs and supervises SquadOps Campaigns, inside the owner's authority and
  budget. Its target is primary engineering leadership of SquadOps from 3.0.
- **SquadOps only, for 1.0.** Authority over SquadOps implies no authority over any other project.
  Extending the mandate to another project is the owner's decision, and needs its own explicit
  authorization.
- **Not Nostromo.** The crew reads Nostromo through the live release. No crew role, and no identity a
  model controls, can change this repository's content: no clone, no push, no approval, no workflow
  change. Nostromo changes are owner-directed, made by Claude Code or Codex sessions working under
  [AGENTS.md](AGENTS.md).
  - **The one exception is not a role.** `crewctl work`'s deterministic writer (plan §2.1, D-N2) holds
    a dedicated App with `issues: write` on this repository and nothing else. Its credential stays
    outside every model session. It performs only the writer's defined transitions, and it is never a
    general GitHub proxy.
  - **One accepted risk.** ChatGPT's GitHub connector (`chatgpt-codex-connector`) is installed on all of the
    organization's repositories, and may write contents and workflows. The owner decided on 2026-12-22 to keep that
    access. On `main` it is held to the ruleset in §3, which asks for passing checks and not for an approval.
- **Nostromo doesn't reimplement SquadOps.** A capability that belongs in SquadOps is proposed to
  SquadOps, through its own issues, pull requests and review. It isn't built here because that is
  more convenient. Work in SquadOps follows SquadOps's own rules, conventions and protections.

**Vocabulary.** The *owner* holds final authority. The *crew* is Nostromo's roster of seven roles.
The *squad* is SquadOps's agents. A *team* is Buzz's grouping. The three are never mixed.

## 2. Which source governs

**Authority is by subject, not by a single ranking.** Each source governs its own subject, within
the limits of the sources above it in this list.

1. **The owner's explicit decisions,** including adopted amendments, govern everything they address.
2. **[The Constitution](instructions.md)** governs the crew's values, fundamental limits and
   obligations to the owner. It overrides any persona or role prompt.
3. **This file** governs the decision-rights framework, escalation and the maturity of each rule,
   and says which source governs what. It summarizes adopted decisions and never overrides them.
4. **[The 1.0 Commissioning Plan](docs/specs/nostromo-1-0-commissioning-plan.md)** and its rulings
   (D-N1 to D-N19) govern commissioning: its scope, sequence and acceptance.
5. **[The Platform Spec](docs/specs/platform-spec.md), [the Operating
   Model](docs/specs/crew-operating-model.md) and [the Bootstrap Plan](docs/specs/bootstrap-plan.md)**
   govern architecture and system behavior in their domains, except where an adopted decision
   supersedes them. The plan's §4 records which of their provisions are adopted, superseded, deferred
   or proposed; a provision it doesn't adopt stays *proposed* and doesn't govern.
6. **`crew/` manifests, personas and prompts, and the [runbooks](docs/runbooks/),** work inside
   everything above. They grant no authority of their own.
7. **Records** (issues, pull requests, Buzz decisions, [deviations](docs/deviations.md), evidence)
   show what happened. A record never sets or overrides policy.

**While the Constitution is at version 0, D-N18 governs the mandate.** Its "target applications"
mission is superseded. Its 1.0 version, and that version being deployed to every active role, are
completion conditions of N0b (plan §7).

**When sources conflict and this list doesn't settle it, stop and escalate (§5).** The role that
found the conflict doesn't resolve it.

## 3. Decision rights

**Doing work and accepting it are different rights.** Being technically able to act is never
authority to act.

Each row is one control. Its maturity uses §6's levels and covers only what the evidence covers.
Where a row's maturity is below *enforced*, the plan step that raises it is named.

| Decision | Who, today | Control | Maturity | Evidence, limits, and what raises it |
|---|---|---|---|---|
| Propose engineering work | Any role, or the owner | Procedure | Adopted | Plan §2.3 |
| Prioritize it, and set its scope and acceptance criteria | Ripley, inside an adopted plan. The holder can't change them. | `crewctl work` (N2) | Documented | Plan §2.1. Raised at N2, with authority checks and negative tests. |
| Admit it against the budget | The budget ledger, after reserving its cost and its review | The ledger (N2) | Documented | Plan §2.10. Not built. |
| Implement it: who may push which branch | Ripley and Parker, each to their own namespace | Branch rulesets | Verified | DEV-006's paired probes. Brett's and Lambert's namespaces aren't probed here; Lambert's App comes with the second step of her activation. |
| Implement it: what a branch may change | Each role inside its path boundary | squad-ops's operator branch checks (#2975) | Enforced at merge, not at push | Their policy is a SquadOps admin variable. Not probed from this side. |
| Review it, independently, on the exact commit | Dallas, who isn't the author. Parker also reviews Lambert's code changes. | Convention | Adopted | Neither `next` nor `main` of squad-ops requires an approval yet. Raised at N3, when `next` requires Dallas's for each crew change (squad-ops #3538, plan §2.6). |
| Evaluate it against held-out scenarios | A deterministic custodian holds the scenarios; Dallas is the reviewing identity; no implementing role sees them | Custodian (designed) | Adopted | Plan §2.13 row 10; squad-ops #3534, #3535. Raised before exercise C. |
| Accept a deliverable | The owner, until graduation sets the delegation's bounds | Owner act | Adopted | Plan §8.2 |
| Merge to squad-ops `next` and `main` | The owner's account, which SquadOps's sessions use too until the handover. The owner approves each batch into `main`, and each crew change to a protected path. From graduation, the merge executor, into `next` alone, for the delegated classes. | Who can merge: branch protection. The owner's approval: convention | Adopted | Branch protection lets only the owner's account push or merge, administrators included, and no App. Read on GitHub on 2027-01-02, not probed. Raised at N3 (squad-ops #3538, plan §9.9); the executor at N9. |
| Merge to Nostromo `main` | The owner, or a session the owner approves for that merge | Owner approval in the conversation, and a ruleset | The ruleset: verified. The approval: adopted, **interim** | Ruleset 30457462, active since 2026-12-24, lets a change onto `main` only through a pull request, as a merge commit, with the `tests` and `secrets` checks passed. It refuses force-pushes and deletion, and nobody bypasses it. Proved in an isolated repository, and read back live on 2026-12-26 (`verify-main-protection.py`). **It requires no approval:** the sessions use the owner's login, and nobody can approve their own pull request (D-N17). That login can also change the ruleset. Raised when the sessions have their own App (#124). |
| Deploy SquadOps | The owner authorizes each revision. A lane requests it today; then Lambert, with Brett requesting its verification and Mother a rollback. | SquadOps's deploy service, and the broker's commands (#128) | Documented | Plan §2.7. Raised once the crew has shown a failed deploy, a rollback and a recovery. |
| Deploy Nostromo | The owner, or a session on the owner's request | Owner act | Adopted | Plan D-N9 |
| Rule a Campaign's plan and increment gates | Ripley rules; Dallas independently reviews Ripley's exact decision. The owner approves each Campaign's definition and budget, and any exceptional recovery, by signed Buzz reply. | The broker | Verified for role refusals | Live probes on 2026-10-24: Mother couldn't submit a gate; Ripley, Dallas and Brett couldn't issue Campaign operations; Ripley couldn't submit an unsigned gate decision (`infrastructure/spark/evidence/campaign-control-2026-10-24.md`). Caller spoofing and wrong-role writes are also covered by `tests/test_campaign_broker.py` and `tests/test_campaign_socket.py`. No crew client holds `campaigns:control`. |
| Prepare a SquadOps release | Ripley is accountable; Ash, then Lambert, drafts; Parker, then Lambert, does the mechanics; Dallas reviews | Procedure | Adopted | Plan §2.12, D-N4 |
| Promote a SIP; tag and publish a release | The owner | Owner act | Adopted | Plan §2.12; Operating Model §13.6 |
| Stop spending at exhaustion | Automatic | `budget-watch` | Enforced | `tests/test_budget_watch.py`. It pauses a role after the provider refuses; it doesn't prevent the spend before it. |
| Change allocations, providers or models | The owner | Owner act | Adopted | Plan §2.10; `crew/budgets.yaml` |
| Change a crew guardrail: manifest, budget, persona, prompt, launcher, rulesets | The owner. The crew can't. | Repository access | Adopted | The crew's Apps are installed on selected repositories. Which ones isn't yet read back (plan §2.6's production readback). |
| Amend governance | The owner | Owner act | Adopted | §7 |
| Grant an exception | The owner, recorded in `docs/deviations.md` or the item's record | Owner act | Adopted | §5 |

**Owner-reserved, unless explicitly delegated:**
- the items in [Operating Model §13](docs/specs/crew-operating-model.md#13-owner-reserved-authority):
  credentials, `sudo`, destructive host actions, pin moves, releases, measurement baselines, material
  architecture, budget changes, anything outward-facing, and merges to SquadOps `main`;
- strategic direction, and any extension of the mandate (§1);
- security and trust boundaries, and the independent-evaluation requirements;
- governance amendments, and changes to this authority model.

**No materiality thresholds are set yet.** Until the owner sets them, a role that is unsure whether
something is material treats it as material and escalates.

**Delegated, inside an admitted item:** implementation consistent with the approved design, defect
fixes, tests, documentation corrections, refactoring within the item's scope, backlog refinement,
and breaking an item into tasks. Each is done inside the item's scope and reservation.

## 4. Engineering work

Every item of engineering work carries the fields below. Once `crewctl work` is built (plan §2.1), it
checks that each field is present and that the caller has the authority behind it: who may admit,
assign or amend, and whether a reservation exists. Protected fields change only through it, with
the old values kept. The tracking issue is the contract; there is no separate task system.
- An id, who authorized it, and its holder and accountable owner.
- The SquadOps issue it serves, and a link to any Campaign.
- The objective, the scope and what is excluded.
- The acceptance criteria and the validation required. **The holder can't change these.**
- The evidence it must produce, and the reviewer and the acceptor.
- **Its work class,** and its reservation in the budget ledger.
- What would make it escalate.

**Work classes:**

| Class | Admitted |
|---|---|
| Planned engineering, from an adopted plan | In plan order |
| Defect fix | By severity; a regression comes first |
| Operational maintenance | When a runbook or a failing check calls for it |
| Technical debt | Discretionary |
| Research | Discretionary |
| Process proposal, to the owner | Discretionary |

**No class gets around admission.** Unknown or stale spending state admits no new metered work of
any class (plan §2.10). **Discretionary work comes last.** It is admitted only after the protected
review and ruling capacity and the planned work are reserved. Its monthly share is set at the
gap-assessment gate, from measured cost and throughput. The ledger reports spending by class.

**No work generates work by itself.** An item's holder doesn't admit new items. Anything found along
the way goes to Ripley's backlog, to be prioritized there.

**Learning is welcome, but it isn't self-modification.**
- A lesson about SquadOps goes to SquadOps, as the rule, test or runbook it corrects.
- A concern about the crew's own operation goes to the owner, in `#nostromo`.
- Other knowledge (research, failure patterns, review techniques) goes on the crew's knowledge canvas,
  with its author and evidence, marked as an observation (plan §2.11).
- No role edits its own prompts, persona, limits, budgets or manifest. Those are guardrails (D-N9).

## 5. Escalation

**Escalate to the owner, in `#nostromo`, when:**
- the work exceeds its authorized scope, or its acceptance criteria would need to change;
- a change conflicts with an adopted design, or with a ruling;
- spending would exceed a reservation or an allocation;
- a security or trust boundary may be affected;
- the integrity of an evaluation is at risk;
- Ripley and Dallas disagree, and the disagreement stays unresolved;
- governing documents conflict (§2);
- a risk can't be resolved inside delegated authority.

**An escalation states:**
- the decision needed;
- the evidence, linked, never paraphrased;
- the options and what each implies;
- a recommendation.

The work waits for the decision. It isn't worked around.

## 6. Maturity: how far a rule is actually held

| Level | Meaning |
|---|---|
| **Documented** | Written down in a governing document |
| **Adopted** | Approved by the owner |
| **Enforced** | A technical control or a required procedure makes it hold |
| **Verified** | Recorded evidence shows that it holds, including that a breach is refused |

**No rule is claimed above its evidence.** A document's existence is never evidence of compliance.
A partial verification, such as one role's probe, verifies only that part.

**A rule that the crew must follow isn't enforced until the crew has it.** Being adopted, merged into
this repository, deployed to the Spark, and loaded by every active role at its restart are four
different states. A role's launch log records the release commit and the constitution it loaded,
and that log is the evidence.
Where a rule the plan relies on is below *Enforced*, the plan names the work that raises it. Most of
§3's gaps close in N3 (structural controls) and N6 (the deploy route).

**Enforcement should be proportionate.** Prefer what already exists: GitHub's protections,
required checks, identity and permission controls, the broker, and `budget-watch`. Build a new
mechanism only when none of those can hold the rule.

## 7. Amending governance

- Only the owner amends governance: this file, the Constitution, the plan's rulings, and the crew's
  manifests and prompts.
- An amendment is made by pull request to this repository, approved by the owner. The pull request
  says which rule changes and why.
- A role that thinks a rule is wrong raises it with the owner, with §5's four parts. It keeps
  following the rule until the owner decides.
- An exception is a recorded owner decision, never a quiet amendment.
