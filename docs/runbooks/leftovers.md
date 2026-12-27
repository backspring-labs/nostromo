# Leftovers: what may go, what stays, and how to leave none

The owner asked on 2026-12-27 for a clean-up of each project that harms no work, and for changes that stop the
build-up. This is Nostromo's plan. **Everything below was only read and measured. Nothing is deleted until the owner
has approved it, step by step.** Merging this page approves the rules in it, and no deletion.

## What there is (read on 2026-12-27)

Sizes are what the files take. Some are hard links of each other, so what comes free is measured with `df`.

### On the Spark: about 14 GB could go

| What | Size | Used by | Proposal |
|---|---|---|---|
| Four SquadOps worktrees of September, their bare repository, and the supervisor's `uv` cache | 6.9 GB together, linked | nothing: each role has had its own clone since 2026-09-14. The four are clean, on a commit of `main` | remove |
| The supervisor's `npm` cache | 1.2 GB | nothing; it fills again by itself | remove |
| `buzz-src/target` | 2.7 GB | the next Buzz build, which takes longer without it | remove, unless a Buzz upgrade comes first |
| Two of three Rust toolchains (1.95.0, `stable`) | 1.8 GB | nothing: Buzz's source pins 1.98.1 | remove |
| `runtime/dl`: a downloaded Goose and its archive | 386 MB | nothing: the installed copy is in `runtime/bin` | remove |
| The older of two backups of Buzz's programs | about 65 MB | nothing: the newer one is the way back | remove |
| The copy of our source from before releases (2026-10-27) | 11 MB | nothing: it is clean, and all of its branches are in `main` | remove |
| ACP probes and an old copy of the installer in the supervisor's home | under 1 MB | nothing | remove |
| Root's clone in `/var/tmp` | 5 MB | nothing: the runbook's last line removes it | the owner, as root |
| Two SquadOps worktrees in the shared-inference folder | not read | nothing: a one-time job of 2026-10-24. Both commits are in SquadOps's `main` | remove with `git worktree remove`; the folder's state and probe files stay |

### On the owner's Mac: about 2 GB of ours

| What | Size | Used by | Proposal |
|---|---|---|---|
| About 40 worktrees whose pull request is merged | 300 MB | one has the Python environment that the tests run with; move that first | remove |
| Six containers of the sign-in rehearsals of 22 December, three networks, three images | 1.7 GB of memory, up to 1.7 GB of disk | nothing since | remove |
| Five networks of the rollback rehearsal of 20 December | none | nothing. Its script left them; fixed with this page | remove |
| Two of four Buzz relay images | about 0.7 GB | nothing: rehearsals need the running version and the one before | remove, after the two are named by digest |
| Ended sessions' scratch folders | 1.2 GB known to be ours | the containers above have one of them mounted, so they go first | remove |
| Backups of the old Buzz Desktop, four versions | 1.7 GB | the way back to the old app | the owner decides; the newest stays in any case |

### On GitHub

- **93 of the 96 branches are of merged pull requests,** each still on the commit that was merged. GitHub isn't set to
  delete them. One more is of a pull request that was closed (#52).
- **`nostromo-protection-lab` stays:** `verify-main-protection.py` proves the branch rules there. Its 13 test branches
  can go.

## What stays

- **Work that is nowhere else:**
  - one commit of 30 October on the branch `feat/dallas-suggests-bishop`, on the Mac only. It changes a persona, so
    whether it is wanted is the owner's decision;
  - one stash of 27 October, three lines of a runbook;
  - one unpushed commit in Ripley's clone, on `nostromo/ripley/campaign-review-plan`;
  - `stability.py`, a small benchmark of September in the owner's home on the Spark. The two programs beside it are in
    our history (`2965f8f`).

  Each stays until the owner has decided.
- **Root's backup of the move to releases** (2026-10-27), until somebody has read it. It holds the deployment helper,
  the sudoers rule, the configuration and the state from before, so it isn't like root's clone.
- **The way back:** the live release and the ones that the deploy keeps, the newer backup of Buzz's programs, the
  relay's backup sets, and the encrypted copies of the crew's keys. The deploy and the relay's backup keep their own
  number of copies already.
- **Records that an acceptance needs:** the spend records, the Campaigns' records, session logs that aren't copied yet,
  and the record of SquadOps's change-control demonstration, which 0.3 is checked against.
- **What wasn't read:** the roles' homes, which are closed to everyone else, and the relay's host. Neither is in this
  plan.

## How it is done, once approved

1. **Save first.** A bundle with every branch, the stash and each detached commit by name; uncommitted and untracked
   files beside it. Prove it by cloning from it. It stays on the machine, since it can hold private things.
2. **Read again just before.** The lists above are of one moment.
3. **One group at a time,** and none while a Campaign runs or a role is in a turn. After each group: `crewctl check`
   for all roles on the Spark, the tests on the Mac.
4. **Look at the ignored files of each worktree.** `git worktree remove` refuses one with changes, but it deletes what
   Git ignores without a word, a `.env` or a record included. Anything but caches and environments is saved first:

   ```bash
   git -C WORKTREE status --short --ignored
   ```

5. **By name.** `git worktree remove` without `--force`. Docker objects by their own names, never `prune`: SquadOps runs
   on both machines.
6. **A branch goes only if its tip is the commit that its merged pull request names,** on the Mac and on GitHub. A
   commit pushed after the merge is work. `git branch -d` isn't that check: it also deletes a branch that is only
   merged into its own copy on GitHub. On GitHub the deletion names the commit, so a branch that has moved stays:

   ```bash
   gh pr list --state merged --head BRANCH --json number,headRefOid
   git push --force-with-lease=BRANCH:COMMIT origin :BRANCH
   ```

7. **Measure the free space with `df` before and after each group.** Image sizes and linked folders don't add up.

## So that it doesn't build up again

- **After a merge, the session that merged removes the branch and its worktree,** with the checks of steps 4 to 6, on
  the Mac and on the Spark. The rule is in [AGENTS.md](../../AGENTS.md).
- **GitHub deletes a merged branch by itself** (`delete_branch_on_merge`). A pull request that was based on it moves to
  `main`. This is a setting, so it waits for the owner's word.
- **A rehearsal removes all that it made, also when it fails.** Each script in `infrastructure/jetson/bin` does so on
  exit. `rehearse-rollback.sh` did it in the wrong order and left a network each time; it has a test now. A container
  that is started by hand gets a name that says whose it is and for which run, and `--rm`. A clean-up removes its own
  run's things only.
- **A session's scratch goes in the session's own folder,** never beside the repositories or straight in `/tmp`. What
  has to outlive the session goes in a pull request, or in the owner's records.
- **No timer and no new program.** These commands show what is left. Look when a release is prepared:

  ```bash
  git fetch --prune && git worktree list
  git branch --merged origin/main
  docker ps -a --filter name=nst- --filter name=nostromo-
  docker network ls --filter name=nst- --filter name=nostromo-
  ```

- **The next Buzz build** removes the toolchain and the backup before the last one. That is a change to
  `build-buzz.sh`, and it comes with the upgrade that needs it.
