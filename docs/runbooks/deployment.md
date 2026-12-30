# Deploying Nostromo to the Spark

**Merge a pull request to main, then run `infrastructure/spark/bin/deploy-spark.sh` from the Mac.**
That's all a routine change needs: no sudo, no copying, nothing pushed from a working tree. It works
for code, prompts, personas, the manifest, runbooks, and the campaign runtime alike.

## How it works

- **A release is one commit.** The supervisor account (`nostromo`) fetches GitHub `main`
  anonymously (the repository is public), and `git archive`s the commit, read-only, into
  `/opt/nostromo/releases/<sha>`. Then `/opt/nostromo/current` is repointed at it, atomically.
- **Everything reads through `current`:**
  - `/opt/nostromo/nostromo-src` is a link to it. That covers the harness launcher, prompts,
    personas, the manifest, crewctl and budget-watch.
  - `/usr/local/lib/nostromo`, `/usr/local/bin/campaignctl` and `/usr/local/share/nostromo` are
    root-owned directories of links into it. That covers the campaign code, its entry points, and the
    installed runbooks and review personas.
  - One commit is live for all of it, and `deploy-spark.sh status` says which.
- **Only merged work deploys.** A commit that isn't on GitHub `main` is refused. A pull request's
  review is the approval, and the deploy itself is mechanical.
  - `--allow-unmerged "<reason>"` deploys a commit that is on some GitHub branch, for a trial the
    owner has approved. `status` shows it as UNMERGED until it's merged.
  - Agents never use it on their own judgement.
- **Before anything points at a release, it is checked:**
  - every Python file compiles;
  - every shell script parses;
  - every campaign module imports, in a clean interpreter.
- **A deploy drains first.** It pauses the campaign timers and waits up to 120 s for any running
  worker (it never kills one), then switches and restarts the campaign broker, the campaign watcher and
  budget-watch. The work record (`nostromo-work`) is one of them where it is installed and running.
  - It checks they stay up and that the broker answers on its socket.
  - If they don't, it switches back to the previous release, restarts again, and says so.
  - Either way it restarts the timers it paused. Any timer that won't restart is named in the error
    and in the deploy record (`timers_not_restarted`). It is never reported as success.
- **No root.** Root never runs release code. The supervisor restarts exactly those units through
  `48-nostromo-release.rules`, a list of unit names. Every unit that runs release code runs as a crew
  or service account, never root (`tests/test_release_deploy.py` checks this).

## What a deploy does not do

- **It doesn't restart crew harnesses.** A restart cancels an in-flight turn. A harness keeps the
  persona it launched with, though base prompts and files read during a turn come from the new release
  at once. `status` lists the harnesses that started before the live release. Restart them with
  `rollout.sh` (canary first) when the crew is quiet.
- **It doesn't change infrastructure.** Unit files, polkit rules, sudoers, accounts, keys and the
  broker's config still need an authenticated, password-prompted install
  (`install-campaign-control.sh`, `install-units.sh`, `install-budget-watch.sh`,
  `install-spend-record.sh`, `install-work-record.sh`). A pull request that changes a unit file is merged and deployed as
  usual, and also needs that install to take effect. Say so in the pull request.

## Commands

```bash
infrastructure/spark/bin/deploy-spark.sh                  # deploy the head of GitHub main
infrastructure/spark/bin/deploy-spark.sh status           # live commit, main, units, stale harnesses
infrastructure/spark/bin/deploy-spark.sh rollback         # back to the previous release, if it's on main
infrastructure/spark/bin/deploy-spark.sh deploy <commit>  # an earlier commit on main
infrastructure/spark/bin/rollout.sh                       # then restart the crew, canary first
```

- On the Spark, the same commands are `python3 -I /opt/nostromo/current/infrastructure/spark/bin/nostromo-release.py …`,
  run as `nostromo`.
- Five releases are kept, plus the live one and the previous one.
- Each deploy is appended to `/opt/nostromo/state/releases.jsonl`.

`rollback` passes the same gate as a deploy, checked against main as it is now. If the previous
release was an unmerged trial, `rollback --allow-unmerged "<reason>"` needs the owner's approval
again. Without that, deploy the main commit you want instead.

## Root steps run from a fresh clone, never from `/opt/nostromo`

The supervisor owns `/opt/nostromo`, and AI sessions work as the supervisor. So a script there could
change between the owner reading it and root running it. Every root step reads its files from a
**root-owned clone of GitHub at the exact commit**. That covers the one-time adoption below and every
`install-*.sh`. Anyone can read the clone; only root can change it.

```bash
C=$(sudo mktemp -d /var/tmp/nostromo-root.XXXXXX) && sudo chmod 755 "$C"
sudo git -C "$C" init -q
sudo git -C "$C" fetch -q --depth 1 https://github.com/backspring-labs/nostromo.git COMMIT
sudo git -C "$C" checkout -q FETCH_HEAD
#   ... the step, reading only from "$C" (examples below) ...
sudo rm -rf "$C"
```

- **Use the full 40-character commit**, normally the head of main. Read the script in `"$C"`, then run
  it from there.
- **The installers default to the tree they run from.** Run from `"$C"`, they read `"$C"`.
- **Examples:**
  - `sudo bash "$C/infrastructure/spark/bin/install-units.sh" mother brett`
  - `sudo bash "$C/infrastructure/spark/bin/install-budget-watch.sh"`
  - `sudo bash "$C/infrastructure/spark/bin/install-spend-record.sh"`, after a deploy that has
    `spend-record`. It ends by printing what each metered role has spent this month, as
    `crewctl spend` does from then on
  - `sudo bash "$C/infrastructure/spark/bin/install-comms-watch.sh"`, then its Jetson half, which needs no
    clone there (`infrastructure/jetson/README.md`, "The Spark's read path")
  - the work record: see `work-record.md`
  - campaign control: see `campaign-control.md`

## First adoption (once)

1. Stage the release as the supervisor, from the Mac. Before adoption there is no `current` to run
   the tool from:

   ```bash
   ssh nostromo@spark 'python3 -I - stage' < infrastructure/spark/bin/nostromo-release.py
   ```

2. On the Spark, make the clone above at the same commit. Then run:

   ```bash
   sudo python3 -I "$C/infrastructure/spark/bin/install-release-deploy.py" COMMIT
   ```

The installer does these, in order:
- refuses unless the clone is root-owned, writable only by root, and at that commit;
- refuses unless the staged release is byte-identical to the clone;
- drains;
- switches the paths to links;
- installs the polkit rule and `nostromo@.service`;
- moves `nostromo-deploy`, its sudoers rule and its state to `/var/backups/nostromo-release-adopt-*`;
- starts and checks the daemons, and resumes the timers.

A failure at any step after the drain stops what may be running the new layout, puts every change
back in reverse order, and restarts the daemons and timers that were running. It then reads back
each unit's state. Anything not as it was, including a unit it could not stop, is listed under
"restoring it is INCOMPLETE", together with the backup directory to inspect.

## When `crewctl spend` says that a reading failed

It names the log and what is wrong with it. The last good figure stays, and nothing that the role has used
since is in it. The record reads on by itself once the log is readable, and catches up with all that came
meanwhile. Repair it within 30 days, because Claude Code deletes its logs after that.

For "line N is damaged", look at the line, and then take it out. That keeps the log as it was beside it, as
`….jsonl.damaged`, which nothing here reads:

```bash
ssh ROLE@spark "sed -n 'Np' LOG | cut -c1-300"
ssh ROLE@spark "sed -i.damaged 'Nd' LOG"
```

If the line held a model call, that call isn't counted anywhere. The provider's page has it.

## When Brett or Mother stops early

Their harness keeps no log of its own, so the journal has what the model said, the names of its tools, and each turn's
start and end. From the Mac, for the last hour of Brett's:

```bash
ssh brett@spark "journalctl -q -u nostromo@brett --since '1 hour ago' -o cat" | grep -v 'sent ping\|OK for event'
```

| What the end of the turn says | What it means |
|---|---|
| `hard timeout (1500s cap…` | Cut off at Brett's 25 minutes; Mother's cap is her own. The harness starts the message again by itself, and the new turn knows nothing of the first |
| `turn hit max_turn_requests` | It used up its 80 model rounds |
| `turn complete…: end_turn` | The model ended it. Read the last `acp::stream` text before it. `<tool_call` or `<function=` in it is a command that the engine couldn't read. No text at all points to a command written inside the reasoning, which isn't logged |

- **Brett keeps the task's steps in a to-do list,** and the harness objects when a turn is about to end with one still
  open. It objects three times at most, then lets the turn end. Without a list there is nothing to object to.
- **The first post in a turn ends the harness's other reminder,** the one for a turn that posts nothing. So a promise
  such as "then I push" isn't watched by anything but the list.
- Measured on 2026-12-30: `infrastructure/spark/evidence/brett-turn-ends-2026-12-30.md`.

## When a role was stopped by its turn's limit

Ripley, Dallas and Parker each have a limit on what one turn may cost: `max_turn_usd` in `crew/manifest.yaml`. Past it,
`turn-limit` stops the role. Its health alert in Buzz says why. So does `crewctl status`, for an account that may
read the journal. The turn's work is lost, and whoever asked for it isn't told in their thread.

- **Read what happened:** `crewctl logs ripley` has the amount. `token-report.sh ripley --turns`, from the Mac,
  shows the turn call by call. It gives each message a row, so a turn with five messages has five.
- **A turn isn't over while a helper agent that it started still works,** even if its answer is finished. A message
  that comes meanwhile joins it, and its cost counts on. Cancelling a turn of Ripley's leaves her helper working.
- **If a role is stopped although its turns were small,** a helper may never have finished: when the harness crashes
  while one works, that helper's log never says that it ended, and every later turn counts on from it.
  `token-report.sh ROLE --turns` then shows several small turns that add up to the amount. Starting the role again
  clears it. After a crash of the harness with a helper at work, restart the role before the next piece of work.
- **Bring the role back:** `crewctl start ripley`. The lost turn isn't taken up again, and neither is a message
  that was sent while the role was down. Ask again, in smaller parts if the work was too large for one turn.
- **If it says that the cost can't be read,** the words in brackets say why. For `PermissionError`, correct the
  folder's permissions first. A start gets past a damaged log, because only logs written since then are read. If
  it happens again at once, a new version of the harness writes its logs in another way: go back to the one before.
- **Before changing a harness's version** (`versions.lock`), try the limit with the new one. A harness that puts
  its logs somewhere else would have no limit, and nothing on the Spark would say so. A test fails until the
  version in it is changed too.
- **A reboot starts the role again,** as it does any enabled role.

## Stored state

Rollback is code-only. Campaign state, keys, budgets and provider reservations are never rewound. A
release must read the state its predecessor wrote. An incompatible migration needs attended
maintenance, not a routine deploy.

## History

From 2026-10-26 to 2026-10-27 the campaign code was deployed by a root helper, `nostromo-deploy`,
through a password-free sudo rule. Prompts were deployed separately, by `push-repo.sh` from
whatever branch the Mac had checked out. That allowed two different commits to be live at once. It
also allowed an unmerged branch to run the crew, and changes to the manifest or the helper itself
required the sudo setup to be run again. `install-release-deploy.py` moved the Spark to releases once,
and moved the helper, its sudoers rule and its state to `/var/backups/nostromo-release-adopt-*`.
