# Working in this repository

This file is for the AI coding sessions that change Nostromo: Claude Code and Codex, working for
the owner. The Nostromo crew doesn't work here (see [GOVERNANCE.md](GOVERNANCE.md) §1). This file
grants no authority. Where it seems to, [GOVERNANCE.md](GOVERNANCE.md) governs.

## Read first

1. [README.md](README.md): what Nostromo is, and the vocabulary.
2. [GOVERNANCE.md](GOVERNANCE.md): who decides what.
3. [The 1.0 Commissioning Plan](docs/specs/nostromo-1-0-commissioning-plan.md): the current
   programme, and the step your task belongs to.
4. [docs/deviations.md](docs/deviations.md), before changing anything a deviation covers.
5. The runbook for the area you touch, in [docs/runbooks/](docs/runbooks/).

## Rules

**Authority.**
- **Merge only a pull request the owner has approved for merging,** in the current conversation.
  Use a merge commit, and run the tests on the exact head first.
- **Deploy only when the owner asks for that deploy,** from merged `main`, with
  `infrastructure/spark/bin/deploy-spark.sh`. Afterwards, confirm the services restarted onto the
  release.
- **The crew's guardrails are owner decisions** (GOVERNANCE.md §3). That covers the manifests,
  budgets, personas, prompts, the launcher, rulesets and the broker's policy. Change them only
  as directed.

**On the Spark.**
- Run operations as `nostromo@spark`. Read Campaigns as the owner's account only for reads, and
  never run owner `campaignctl`, `crewctl work` or `crewctl budget` commands unless asked.
- CPU- or GPU-heavy work, such as builds or local inference, waits until the crew and the squad
  are idle. Say so before starting it.
- A restart cancels a role's in-flight turn. Check the journal for activity first.

**Leave nothing behind.** What you made for a task goes when the task ends, unless it holds the only copy
of something: say then what it is and where. After a merge that is the branch and its worktree. After a
rehearsal it is its containers, networks and folders, even when it failed. Remove only what you can name,
never by a pattern or a `prune`. See [leftovers](docs/runbooks/leftovers.md).

**Across repositories.**
- SquadOps knows nothing of Nostromo. Put no Nostromo names, files or rules in squad-ops. In its
  issues, say "the operator" or "the operator's crew".
- Work in squad-ops follows squad-ops's own instructions, and its own review and merge rules.

**Secrets.** Never commit a secret, a token or a private key. `gitleaks` runs against
`.gitleaks.toml`. Secrets live under `~/.config/nostromo/secrets/`, with owner-only permissions.

**Communication.** Give times in Eastern time, never UTC. Keep *crew*, *squad* and *team* apart.

## Checks

```bash
uv run pytest
```

Run the suite before opening a pull request, and say the result. CI that runs it on every pull
request is plan step N0b. A change to behavior comes with a test that fails without it.

## Pull requests

Every pull request says:
- what it changes, and why: the plan step, issue or owner request it serves;
- what it deliberately leaves out;
- the tests it ran, and their result;
- any documentation it changes, or should have;
- anything left open: a decision, a limitation or an exception.

Measure a claim that can be cheaply tested; don't infer it from reading code. Say plainly what was
verified and what wasn't.
