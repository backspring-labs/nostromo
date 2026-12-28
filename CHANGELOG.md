# Changelog

Nostromo's releases, by [the release roadmap](docs/specs/nostromo-release-roadmap.md). A release is capability that
was shown, and its evidence is listed here. Merged or deployed work alone isn't one.

## 0.1.0 (not released yet)

**Governed crew foundation.** One row below is open, and it is the owner's to do. The owner tags `v0.1.0`
once it is closed.

- **Six roles of the crew run on the Spark,** and work with the owner in Buzz. Lambert, the seventh, waits for 0.3.
- **A role that goes deaf is noticed.** `comms-watch` compares what each role received with what the relay holds,
  without a model turn, and tells the owner in `#nostromo` (#80 to #82, #85, #86, #88, #89).
- **Who decides what is written down:** the Constitution 1.0, `GOVERNANCE.md` and `AGENTS.md` (#65, #66).
- **`main` is protected.** A change needs a pull request, a merge commit, and passing `tests` and `secrets` (#67, #92).
- **The crew oversees SquadOps's Campaigns** through a broker that holds the credentials: drafts from a
  plain-language goal, approval by the owner's reply, rulings with an independent challenge, and readable posts
  (#4 to #61).
- **The operative conflicts are settled.** The broker refuses a client that holds any role but its own
  (#94, #95, #98).
- **Merged to `main` as well, for later releases, and no part of this one's claim:** the work record (#141, #142),
  what each metered role costs and its limits (#113, #116 to #118), and the broker's preparation for exercise A
  (#101's and #103's pull requests, #105 to #112, and #114).

### Evidence

The rows are the roadmap's for 0.1. **Done** means that the record exists and was read, not that a graduation row
passed.

| What 0.1 asks for | Its record | State |
|---|---|---|
| The Buzz rebuild, the README's command, the stale copy removed (N0a) | [#63](https://github.com/backspring-labs/nostromo/pull/63), [source-baseline.md](docs/source-baseline.md) | Done, 2026-12-10 |
| B0, conditions 1 and 2: nothing lost or doubled when a connection drops | [2026-12-16](infrastructure/jetson/evidence/b0-rehearsal-2026-12-16.md), and [2026-12-20](infrastructure/jetson/evidence/b0-rehearsal-2026-12-20.md) on relay 0.3.0 | Done, on a rehearsal relay |
| B0, conditions 3 to 5: the health signal, detection, escalation | [The rehearsal](infrastructure/jetson/evidence/comms-watch-rehearsal-2026-12-21.md), and [the live acceptance](docs/specs/b0-health-signal.md) | Done, 2026-12-21. The message to the phone is exercise B's |
| CI for the suite | [#67](https://github.com/backspring-labs/nostromo/pull/67) | Done, 2026-12-16 |
| `main`'s protection, verified in the isolated repository | [#92](https://github.com/backspring-labs/nostromo/pull/92), and the live setting read back on 2026-12-26 at 5:51 pm ET: it matches the file | Done |
| `GOVERNANCE.md` and `AGENTS.md` | [#65](https://github.com/backspring-labs/nostromo/pull/65) | Done, 2026-12-15 |
| The Constitution 1.0 loaded by every active role | [#66](https://github.com/backspring-labs/nostromo/pull/66), and the launch logs, as [the status page](docs/specs/nostromo-1-0-status-2026-12-22.md) records | Done, 2026-12-16 |
| The operative conflicts resolved, and the answer to [squad-ops #2760](https://redirect.github.com/backspring-labs/squad-ops/issues/2760) | [#94](https://github.com/backspring-labs/nostromo/pull/94), [#95](https://github.com/backspring-labs/nostromo/pull/95), [#98](https://github.com/backspring-labs/nostromo/pull/98), [#99](https://github.com/backspring-labs/nostromo/pull/99) | **Open:** `operator` is still to be taken off the live `campaign-review` client |
| The crew's half of the matrix, with live readings (N1) | [n1-crew-matrix-2026-12-16.md](infrastructure/spark/evidence/n1-crew-matrix-2026-12-16.md) | Done, accepted on 2026-12-22 |
| The crew's baseline cost and throughput, for gate item 6 | The same file, "Follow-up, 2026-12-20" | Done, accepted on 2026-12-21 |
| #3: the crew's keys outlive a change of SquadOps's credentials | [Its closing comment](https://github.com/backspring-labs/nostromo/issues/3), with what it doesn't show | Done, closed on 2026-12-25 with the owner's approval |
| The owner's checks before linking the Claude credits | [What the owner read](docs/runbooks/claude-credits-checks.md), and what it changed (plan §9.5) | Done, 2026-12-27. The credits were linked already, to the organization that Dallas runs in |
| The gate: the owner's ruling on its six items | [The status page](docs/specs/nostromo-1-0-status-2026-12-22.md), and [squad-ops #3531](https://redirect.github.com/backspring-labs/squad-ops/issues/3531) | Done, 2026-12-21 and 2026-12-22 |
| The live test: all six roles answer the owner in Buzz | [live-tests.md](docs/runbooks/live-tests.md), test 1 | Done, 2026-12-26 at 2:22 pm ET, in two messages |
