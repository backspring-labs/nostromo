# N1: the crew's half of the commissioning matrix, read live (2026-12-16)

Plan step N1 (`docs/specs/nostromo-1-0-commissioning-plan.md` §2.13, §7). The crew's own work,
recorded here by the owner's Claude Code session, because the crew doesn't write to this repository
(GOVERNANCE.md §1).

## Provenance

- **Where:** a thread in the relay's `#squadops-planning` channel, with root event `d1eef847…`.
  The owner's Claude Code session posted the brief from the owner's key at 20:15 ET, on the owner's
  word to start N1.
- **The brief's limits:**
  - reads only;
  - no Campaign drafted or created, no gate ruled, no lease taken;
  - nothing pushed or filed;
  - nothing written to Nostromo.
- **Who did what:**
  - Ripley wrote the matrix.
  - Ash read the squad-ops code at `e07f8251`, and answered issue #3's question.
  - Dallas challenged the draft (`3ca486ae`), with three blocking objections. Ripley accepted all three.
  - Mother tracked the thread.
- **The text below** is Ripley's final revision, event `d8245a5b7634731ba2e3d793c3225c2f8a1bd8f9e3e7302913d9045792f66bc3`.
  It was posted at 20:45 ET as 12,516 characters, and was read back from the relay by Ripley and by
  Mother. It is reproduced verbatim.
- **Crew release:** `fcd4d45`, Constitution 1.0, loaded by all six active roles at the 20:10 ET
  rollout.

## What the run itself showed

These findings are for the crew's knowledge (plan §2.11). None of them is a matrix row.

- **A lost artifact reported as done.** Ripley's first "final" revision was an edit (kind 40003).
  Its content on the relay was a single `-`, most likely `--content -` with nothing on stdin. The
  edit replaced the draft, so the thread showed no matrix at all. Ripley and Mother both reported N1
  complete. Neither read the result back. The owner's session caught it at 20:45 ET. Ripley
  reposted the revision as a new message, and both roles then read it back.
  - **The lesson:** done means the artifact was read back from where it lives, not that a command
    exited 0.
- **A time conversion error.** Mother converted 01:45:19 UTC to "21:45 ET". The correct time is
  20:45 ET, since EST is UTC−5.
- **Ash has no GitHub identity, by design.** Its `gh issue view` against Nostromo #3 failed. As
  instructed, Ash stopped there, and the owner's session posted the issue's text in the thread.
- **The token-report wrapper is broken.** It tries to SSH from the Spark back to itself, and fails
  host-key verification. Its price table was checked on 2026-10-30, and includes a promotion that
  ended on 2026-11-21. That bears on N2's single price table.
- **Elapsed time:** from the brief to the accepted draft took about six minutes, 20:15 to 20:21 ET.
  The repost took one more minute.

## The matrix, as Ripley posted it

N1 revised after Dallas’s challenge — crew live-verification column, read 2026-12-16 EST. Campaign reads were made by the broker for Unix caller Ripley through its `campaign-evidence` client (`campaign-triage`), not a per-role client. GitHub reads used Ripley’s App. Mother is the caller for create/start/pause/resume/abort/package-generation/lease actions; Ripley’s evidence reads do not certify Mother’s allowlist. “Not exercised” means the interface may exist but N1’s read-only boundary forbade the proof; I do not call that working live.

1. Discover Projects/baselines — PARTIAL (20:15). `campaignctl goals/source` read ShelfNote at aa7fe459 from the crew’s local registry. `squad-ops` not being in that app registry is expected—the framework is not Exercise B’s product—and this command is not the canonical Projects route. Gap: no crew client reads `GET /projects` or `/baseline`; B’s chosen product has not yet been checked through that route. Blocks: B only if that chosen product is not locally registered; N1 did not show the condition true.

2. Draft/validate a Campaign — NOT EXERCISED. N1 expressly forbids drafting. No live reading therefore establishes agreement between the crew’s non-storing check and SquadOps’s check. Gap: SquadOps still has no validate-without-create operation. Blocks: not intrinsically, but Exercise A must prove agreement.

3. Framework/agent revisions — PARTIAL (20:15). `campaignctl squadops-deploy {}` read Max, Nat, Neo, Eve, Bob, Data, Han and Joi at e07f82515, `all_match:true`. The command says it cannot see runtime-API-only changes; it did not return the deploy record or loaded-check count. Gap remains exactly there. Blocks: Graduation (§6).

4. Model/worker/environment availability — NOT VERIFIED through the crew interface. We did not substitute a deploy-supervisor or shell reading for the client that will use the row. The existing `probe-shared-inference.py` is owner-only post-cycle validation: beyond reading `/health/host`, it generates inference load and writes a result, so it was not run under N1’s identity/read-only limits. Ash found current-main worker list/show handlers guarded by `workers:read`, but broker exposure and the running deployment remain unread. Gap: a safe crew `/health/host` read plus models/workers and the worker-held place; a worker-status read would still not prove its off-box window. Blocks: C.

5. Create/launch — NOT EXERCISED. Both are Mother-only POST mutations forbidden by N1. Ripley’s evidence read at 20:15 found 16 historical Campaigns, but history is not a present-tense proof of Mother’s caller allowlist. Gap: live commissioned proof remains Exercise A; the stale realm description remains #3525. Blocks: A.

6. Monitor — WORKING for the served surfaces, PARTIAL overall (20:15–20:16). For Campaign cmp_f8eddb8f175f9225b01701ac, broker caller Ripley through `campaign-evidence` successfully read status, progress, control log, ledger, escalations, cycle, run, checkpoints, artifact list and complete artifact bytes/hash. `progress` explicitly says the current task is not exposed. Current-main `docs/ops/evidence_sources.md` confirms container, agent, runtime, worker and task logs are not served. Gap: live task state and those logs. Blocks: Graduation; C first.

7. Rule a proposal — NOT EXERCISED: a ruling is a mutation and N1 forbids a gate. Historical ledger/log records are not a current signed-write test. Gap found by this read: none beyond missing live commissioning proof. Blocks: no by the plan, but this row is not certified by N1.

8. Retries/repairs/recoverable failure — PARTIAL. The same progress/cycle/run reads exposed failed/cancelled states, repair cycles and reasons. The crew correctly only observes SquadOps’s rules. Worker/Studio startup, tool and crash evidence remains only in its log. Blocks: C.

9. Pause/resume/abort — NOT EXERCISED. These are Mother-only forbidden mutations. A historical abort read by Ripley at 20:16 does not prove Mother’s action allowlist or today’s identity restrictions, including refusal of a resume the crew does not own. Gap: commissioned action/refusal proof. Blocks: no by design, but not certified here.

10. Independent outcome evaluation — MISSING. No crew-side evaluator or read-only command exists; no held-out play was run. Gap remains #3535 and the MacBook lane. Blocks: C.

11. Closing report/contribution — PARTIAL (20:16). Broker caller Ripley through `campaign-evidence` read an existing package identity and digest. Mother’s package generation, review-push and contribution writes were not exercised; no crew contribution command was found. Gap: current closing write proof and the contribution path (#3137). Blocks: A for closing-report proof.

12. Recurring failure → issue — NOT CERTIFIED (20:16). Ripley’s GitHub App read issue #3531; the crew manifest grants Ripley’s App `issues:write`, but N1 forbids exercising it. Gap: no live durable-feedback write proof, and diagnosis still lacks row 6’s private evidence. Blocks: D.

13. Deploy/verify framework — MISSING. N1 forbids a deploy and the crew has no deploy interface to read. Gap: external deploy plus known-good rollback and verification, §6 whole. Blocks: yes.

14. Process/host/connection recovery — PARTIAL only for the crew itself (20:17). `crewctl status` showed the six active crew roles enabled with zero restarts, and systemd reported Ripley, the broker, watcher and campaign timers active; that is health, not a recovery exercise. Current-main `docs/ops/host_reboot.md` now documents a host reboot and its health reads, but expressly says mid-task recovery has not been read live and leaves worker recovery to #3533. Gap: no injected restart/reboot, SquadOps recovery, worker recovery or GPU-owner step was exercised. Blocks: Graduation for named owned recovery.

15. Create/prioritize engineering issues — NOT CERTIFIED (20:16). Ripley’s App read #3531 and the manifest grants `issues:write`, but creation/prioritization are forbidden N1 writes. Gap: durable crew engineering state and written `track:`/priority authority. Blocks: D.

16. SIP intake/amendment/ledger — NOT EXERCISED. These are repository/GitHub writes and owner acceptance; N1 supplied no safe read that establishes the maintainer flag holder or end-to-end path. Gap remains role/maintainer machinery, with acceptance reserved to the owner. Blocks: Rung 4.

17. Branch/PR/review/merge — REFUSED/PARTIAL (20:16). Ripley’s App has manifest grants for `contents:write` and `pull_requests:write`, and repository/issue reads worked, but GitHub returned 403 “Resource not accessible by integration” for branch protection. I stopped rather than try another identity or API path. No branch, PR, review or merge was created. Gap: owner-readable protection/settings evidence and enforced non-author review/merge separation. Blocks: Rung 1.

18. Deploy/rollback — MISSING, same live reading and gap as row 13. Blocks: Graduation.

19. Prepare/tag/package/publish — NOT EXERCISED (20:17 status only). No release operation was authorized, and `crewctl status` showed Lambert inactive/disabled. That is not itself a defect or the reason this row blocks. Gap: the box-only capture/package/scan/purge half still needs a lane, and the owner-authorized publication path is uncommissioned. Blocks: Graduation.

20. Worker/inference recovery — NOT VERIFIED. Crew systemd health does not establish SquadOps worker or engine recovery. Current-main now has `host_reboot.md`, but it delegates the remote worker to `STUDIO_WORKER_RUNBOOK.md`/#3533 and says the mid-task reboot path is unread live. Gap: external worker restart, engine recovery and live reboot exercise. Blocks: Graduation.

21. Credential expiry/reconciliation — PARTIAL, with code evidence only for issue #3. Current crew credentials successfully authenticated Buzz, campaign reads and GitHub reads during 20:15–20:16, but no expiry/renewal was induced. Current-main `credential_lifetimes.md` now names lifetimes, renewers and client-visible failures. Ash read current main e07f8251: `deploy_credentials.py ensure` merges only the `squadops` label and preserves independently named `nostromo-mother` and `nostromo-brett` labels; duplicate `squadops` labels fail before write. A live `ensure` probe writes and is outside N1. Gap: expired-token and reconciliation behavior has not been exercised, and the reviewing client’s excess `operator` role still needs least-privilege judgment. Blocks: Graduation, though #3’s overwrite question is answered by current code.

22. Budget/resource enforcement — PARTIAL. At 20:16 broker caller Ripley through `campaign-evidence` read the historical Campaign’s lease (squad holder; no operator/supervisor holds); at 20:17 the crew budget-watch service was enabled. Mother is the lease-action caller, and her allowlist was not exercised. No lease was acquired, no contention was created and no counted window was taken. A status read cannot prove isolation; the statement that SquadOps treats a busy engine as quiet is the plan’s SIP-0109 §24cu citation, not this reading. Gap: neither side enforces the counted window end to end. Blocks: C.

23. Campaign evidence access — PARTIAL (20:15–20:16). Broker caller Ripley through `campaign-evidence` read artifact enumeration and complete bytes with matching SHA-256, plus campaign/cycle/run records. It did not read container, agent, runtime, worker or task logs. Current-main `evidence_sources.md` now inventories sources and candidly marks the unserved ones; documentation closes the old “no document” statement, not the access gap. Blocks: Graduation; C first.

24. Durable crew-context recovery — PARTIAL. Campaign status/control log/package are live, and Buzz supplies durable coordination/memory, but no supervisor restart fixture was run. The crew still has no demonstrated durable engineering-work state. Gap: rebuild-from-API/store under interruption, never model memory. Blocks: Exercise B.

25. Dependency maintenance — NOT VERIFIED (20:16). Ripley’s App listed nine active workflows; none was named or pathed as dependency maintenance. No refresh branch, evaluator-lock update, advisory acceptance or named audit-reader evidence was observed, and no write was attempted. Gap remains #3526, evaluator lock and audit ownership. Blocks: Graduation.

Cost and throughput for gate item 6:

- Measurable now: campaign automation records across the 16 tracked Campaigns contain 39 bounded review jobs (Ripley 26, Dallas 13): 24 done, 12 submitted, 3 uncertain. Thirty-six retain observed usage: Ripley 233,391 input / 12,161 output / 3,581 reasoning tokens over 23 calls; Dallas 174,221 / 12,148 / 999 over 13. Retained conservative reservations total 17,585,974 microusd ($17.585974). This is reservation/accounting data, not a provider bill; ambiguous jobs are deliberately never refunded.
- Historical throughput visible now: 16/16 tracked Campaigns are closed (13 aborted, 2 exhausted, 1 failure); 30 cycles comprise 9 calibration, 17 increment and 4 repair; cycle statuses are 10 completed, 9 failed and 11 cancelled, with 21 accepted, 5 blocked_unverified and 4 rejected outcome verdicts. These old Campaigns are not a representative current cadence or proof of shipped engineering output.
- Ripley session telemetry can be parsed locally: at 20:17 EST it showed 24 calls, 1.169M input tokens (94% cached), 6K output, 2K reasoning, peak 69K context, estimate $0.90. The supported report wrapper failed because it attempted SSH from Spark back to Spark and hit host-key verification, and its price table says it was checked 2026-10-30 with promotion ending 2026-11-21. Therefore neither the wrapper nor its dollar estimate is trustworthy current actual cost.
- Not measurable today: provider-billed dollars reconciled to crew work; complete per-turn/per-agent cost including local TensorFold use; wall-clock active labor versus waiting; accepted increments or releases per unit cost; current representative campaign latency/throughput; and the opportunity cost/capacity impact of exclusive inference. Gate item 6 needs a defined observation window and bill/usage reconciliation before it can set a baseline.

No writes or operational mutations were made. Dallas’s three blocking objections are incorporated: row 1’s category error is removed, blocks now match the commissioning matrix, and GitHub App grants are taken from the manifest rather than misread from the repository response. His identity, row 3, row 4, row 22 and timing qualifications are also incorporated.

