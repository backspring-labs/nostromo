# Where the implementing roles work

Our half of [squad-ops #3601](https://redirect.github.com/backspring-labs/squad-ops/issues/3601): the
host, the accounts, how each gets a clone it can test in, and when it has to wait. Plan §2.5, release
0.3, [#126](https://github.com/backspring-labs/nostromo/issues/126).

## The host and the accounts

**The Spark.** Each role works in its own clone of squad-ops, `~/src/squad-ops`, which no other role can
read.

| Account | User id | Pushes to |
|---|---|---|
| `parker` | 1006 | `nostromo/parker/*` |
| `brett` | 1007 | `nostromo/brett/*` |
| `ripley` | 1004 | `nostromo/ripley/*` |

None is in the `docker` group, has `sudo`, or can push to `main` (D-N15).

## What runs where

| Check | Where | By whom |
|---|---|---|
| The tests of what was touched | the clone | each role |
| The whole regression | the clone, through `run-heavy` | Parker and Ripley |
| The type ratchet, `python scripts/dev/mypy_ratchet.py` | the clone | each role |
| The integration suite | **SquadOps's CI, never in a clone** | read the pull request's `integration` job |

- **There is no test runner of our own** for the integration suite (the owner's ruling, 2026-12-25). It
  needs Docker, which is as good as root on the Spark, and four ports that the deploy uses.
- **A role may also run it inside a test copy** (the owner's ruling, 2026-12-29; D-N27). That is a throwaway SquadOps in a
  virtual machine on the Spark, with Docker and ports of its own. CI's result stays the one that counts. **The crew can't
  open one yet:** plan §9.8 says what comes first, and squad-ops's `docs/ops/engineering_sessions.md` how it is used.
- **Brett doesn't run the whole regression.** A turn of Brett's ends after 25 minutes, and the run takes at
  least 12 of them.

## Making a clone ready

As the role, and again whenever squad-ops changes its requirements:

```bash
/opt/nostromo/current/infrastructure/spark/bin/provision-clone.sh
```

It makes the clone if there is none, the virtual environment at CI's own versions, and Lune, which
squad-ops's Luau tests run under. An existing clone on a clean `main` is brought up to date first. Any
other checkout is somebody's work: it stays as it is, and the script says how many commits it lacks.

## The whole regression

```bash
cd ~/src/squad-ops && source .venv/bin/activate
/opt/nostromo/current/infrastructure/spark/bin/run-heavy ./scripts/dev/run_regression_tests.sh -n 3
```

**Never more workers than that.** They share the role's 4 GB with its own program. The script's default is
one for each of the Spark's 20 processors, about 11 GB, and the kernel ends it. That is so since the unit has
`MemorySwapMax=0`. Before, what didn't fit went to the host's swap, and that cost everybody the shared engine: see
the measurements below.

`run-heavy` does four things first:

1. **It asks whether a counted Campaign has the box** (`campaignctl heavy-work`). If one does, or if that
   can't be read, nothing starts, and it ends with 75. SquadOps keeps its engine for such a Campaign and
   says that this keeps no test run or build off the box. So that half is ours. A run that has already
   begun is never ended.
2. **It says which commit it tests,** and whether there are uncommitted changes.
3. **It says when the checkout lacks commits of `main`.** That doesn't stop it.
4. **It makes itself the first to go** if the memory runs out. The run then fails, and the role goes on.

A Campaign counts when its policy says `engine_reserved` and it isn't a draft, paused, escalated or
completed. That covers every Campaign SquadOps knows, not only the crew's.

**This is a rule, not a wall.** A role that starts the tests without `run-heavy` isn't stopped.

## What the accounts can and can't read

`infrastructure/spark/bin/verify-role-isolation.sh`, run from the Mac, asks from inside each account. It
includes the six things that SquadOps's runbook (`docs/ops/ENGINEERING_RUNBOOK.md` §5) wants refused:

- the deploy's home, with its `.env`, its secrets, the backups and the held-out files;
- the squad's build folders;
- Docker;
- the engine, the runtime and the workflow server, each without a sign-in.

Each engineering rung's record takes one line from its result.

| Date and time (ET) | Release commit | Result |
|---|---|---|
| 2026-12-26, 17:46 | `6b85fca` | All 105 checks passed, 15 in each of the seven accounts. `parker`, `brett` and `ripley` are in no group but their own and `nostromo` |

## Measured

| What | Where | Result |
|---|---|---|
| The regression, `-n 4`, at squad-ops `45b53d9a2` | the Spark, by the squad-ops session, 2026-12-26 | 24,851 passed, 14 skipped, 14 min 4 s. Memory peak 3.7 GB with the page cache, under a 4 GB limit |
| A process ended for memory, in a unit limited to 80 MB | the Spark, 2026-12-26 | With systemd's default the whole unit was stopped. With `OOMPolicy=continue` it went on |
| A role's command that outgrew the 4 GB, with no limit on swap | the Spark, 2026-12-27, 23:04 | It put 4.3 GB into the host's swap. SquadOps's watchdog reads the host's swap, and stopped TensorFold, which Mother and Brett think with |
| 200 MB in a unit limited to 80 MB, with `OOMPolicy=continue` | the Spark, 2026-12-27 | With no limit on swap it ran, 208 MB of it swapped. With `MemorySwapMax=0` it was ended, the unit's own program went on, and nothing was swapped |
| **The regression, `-n 3`,** at the same commit, from a fresh clone, through `run-heavy` | the Spark, otherwise idle, 2026-12-26, 20:16 | **24,851 passed, 14 skipped, 12 min 10 s.** The processes themselves held 2.8 GB at most. With the page cache the peak was 3.6 GB, and the 4 GB limit was never reached |
| The type ratchet, in the same clone | the Spark, 2026-12-26 | Passed: 306 errors, all in SquadOps's baseline. 6 s, 0.7 GB |

**How the two runs at 20:16 were made:** as `nostromo`, in a throwaway clone that `provision-clone.sh` made, in a
unit with a role's memory limit and `OOMPolicy=continue`. The broker's answer to `run-heavy` was a stand-in,
because the broker that ran there didn't know the question yet. **It had the wrong shape,** so Parker's first own
attempt, on 2026-12-27, was refused with 75 although the box was free. No role has made the run itself so far.
