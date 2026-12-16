# Nostromo governance

This is the entry point for how the Nostromo crew is governed. It says who decides what, what
governs a disagreement, and how sure we are that each rule actually holds. It summarizes and
points to sources; it doesn't repeat them. Where this file and a source disagree, the source governs
and this file is fixed.

Adopted with revision 4 of the [1.0 Commissioning Plan](docs/specs/nostromo-1-0-commissioning-plan.md)
(owner, 2026-12-15). It is completed at the plan's N11, as graduation row G10.

## 1. Mandate

- **The crew engineers and operates SquadOps.** It plans, builds, reviews, tests and prepares
  SquadOps releases, and runs and supervises SquadOps Campaigns, inside the owner's authority and
  budget. Its target is primary engineering leadership of SquadOps from 3.0.
- **SquadOps only, for 1.0.** Authority over SquadOps implies no authority over any other project.
  Extending the mandate to another project is the owner's decision, and needs its own explicit
  authorization.
- **Not Nostromo.** The crew reads Nostromo through the live release. It has no clone of this
  repository and no App on it. Nostromo changes are owner-directed, made by Claude Code or Codex
  sessions working under [AGENTS.md](AGENTS.md).
- **Nostromo doesn't reimplement SquadOps.** A capability that belongs in SquadOps is proposed to
  SquadOps, through its own issues, pull requests and review. It isn't built here because that is
  more convenient. Work in SquadOps follows SquadOps's own rules, conventions and protections.

**Vocabulary.** The *owner* holds final authority. The *crew* is Nostromo's roster of seven roles.
The *squad* is SquadOps's agents. A *team* is Buzz's grouping. The three are never mixed.

## 2. Documents, and which one wins

| Rank | Document | What it governs | Who amends it |
|---|---|---|---|
| 1 | The owner's explicit decision | Anything, case by case | The owner |
| 2 | [The Constitution](instructions.md) | The crew's values, fundamental limits and obligations to the owner. It overrides any persona or role prompt. | The owner |
| 3 | This file | Decision rights, escalation and the maturity of each rule | The owner |
| 4 | [The 1.0 Commissioning Plan](docs/specs/nostromo-1-0-commissioning-plan.md) | Commissioning, and the rulings D-N1 to D-N19 | The owner |
| 5 | [Platform Spec](docs/specs/platform-spec.md), [Operating Model](docs/specs/crew-operating-model.md), [Bootstrap Plan](docs/specs/bootstrap-plan.md) | System behavior and roles, **as reconciled by the plan's §4**. A provision the plan doesn't adopt stays *proposed* and doesn't govern. | The owner |
| 6 | `crew/` manifests, personas and prompts | Each role's configuration and instructions. They can't grant what ranks 1 to 5 withhold. | The owner, by pull request |
| 7 | [Runbooks](docs/runbooks/) | Repeatable procedures. A runbook grants no authority of its own. | The owner, by pull request |
| 8 | Records: issues, pull requests, Buzz decisions, [deviations](docs/deviations.md), evidence | What happened, and why. A record never sets or overrides policy. | Whoever made the record |

A conflict between documents that this table doesn't settle is escalated (§5), not resolved by the
role that found it.

## 3. Decision rights

**Doing work and accepting it are different rights.** Being technically able to act is never
authority to act.

The maturity column uses §6's four levels, and says how far each rule is actually held today.

| Decision | Who, today | Maturity | Source |
|---|---|---|---|
| Propose engineering work | Any role, or the owner | Adopted | Plan §2.3 |
| Prioritize it, and set its scope and acceptance criteria | Ripley, inside an adopted plan. The holder can't change them. | Documented | Plan §2.1, §2.3 |
| Admit it against the budget | The budget ledger, after reserving its cost and its review | Documented (the ledger isn't built) | Plan §2.10 |
| Implement it | Parker; Brett, for bounded work; Lambert, once activated | Verified for Ripley's and Parker's branch namespaces (paired probes) | DEV-006; plan §2.5 |
| Review it, independently, on the exact commit | Dallas, who isn't the author. Parker also reviews Lambert's code changes. | Adopted (squad-ops `main` requires no approval yet) | Plan §2.6; squad-ops #3538 |
| Evaluate it against held-out scenarios | A deterministic custodian holds the scenarios. Dallas is the reviewing identity. No implementing role sees them. | Adopted (designed, not built) | Plan §2.13 row 10; squad-ops #3534, #3535 |
| Accept a deliverable | The owner, until graduation sets the delegation's bounds | Adopted | Plan §8.2 |
| Merge to squad-ops `main` | The owner. From graduation, the merge executor, for the delegated classes. | Adopted (merging is by convention; three Apps hold `contents: write`) | Plan §2.6, D-N5; Operating Model §13.11 |
| Merge to Nostromo `main` | The owner, or a session the owner approves for that merge | Adopted (`main` is unprotected) | Plan D-N17 |
| Deploy SquadOps | A lane today. Then the crew, through the broker's deploy command. | Documented | Plan §2.7 |
| Deploy Nostromo | The owner, or a session on the owner's request | Adopted | Plan D-N9 |
| Rule a Campaign's plan and increment gates | Ripley rules; Dallas independently reviews Ripley's exact decision. The owner approves each Campaign's definition and budget, and any exceptional recovery, by signed Buzz reply. | Enforced: the broker requires signed evidence of each, and no crew client holds `campaigns:control` | [Campaign harness](docs/campaign-execution-harness.md) |
| Prepare a SquadOps release | Ripley is accountable; Ash drafts; Parker, then Lambert, does the mechanics; Dallas reviews | Adopted | Plan §2.12, D-N4 |
| Promote a SIP; tag and publish a release | The owner | Adopted | Plan §2.12; Operating Model §13.6 |
| Spend: allocations, reallocations, provider or model changes | The owner | Enforced at exhaustion (`budget-watch`); admission is documented | Plan §2.10; `crew/budgets.yaml` |
| Change a crew guardrail: manifest, budget, persona, prompt, launcher, rulesets | The owner. The crew can't. | Adopted: no crew App is meant to have access here, but that isn't yet read from the installations | Plan D-N9 |
| Amend governance | The owner | Adopted | This file, §7 |
| Grant an exception | The owner, recorded in `docs/deviations.md` or the item's record | Adopted | §5 |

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

Every item of engineering work carries the fields below. They are validated by `crewctl work` (plan
§2.1) once it is built. The tracking issue is the contract; there is no separate task system.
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

**Discretionary work comes last.** It is admitted only after the protected review and ruling
capacity and the planned work are reserved (plan §2.10). Its monthly share is set at the
gap-assessment gate, from measured cost and throughput. The ledger reports spending by class.

**No work generates work by itself.** An item's holder doesn't admit new items. Anything found along
the way goes to Ripley's backlog, to be prioritized there.

**Learning is welcome, but it isn't self-modification.**
- A lesson about SquadOps goes to SquadOps, as the rule, test or runbook it corrects.
- A concern about the crew's own operation goes to the owner, in `#nostromo`.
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
