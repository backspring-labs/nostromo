# The crew's work record: `crewctl work`

Each item of engineering work that the crew does on SquadOps has one tracking issue in this repository. The
service `nostromo-work` writes it, and nothing else does (plan §2.1, D-N2). It checks who asks and whether the
move is allowed, writes to its journal, then to GitHub, and then marks the change done.

- **Who may do what** is in `crew/work.yaml`, and the moves are in `crew/lifecycle.yaml`. Both are the owner's.
- **An item needs a reservation in the budget ledger,** which runs in the same service (section 4). The ledger
  reads the spend record. While that isn't installed or isn't current, no item is opened and none moves on.

## 1. Create the App (the owner, about 10 minutes)

**Needed first:** an owner's sign-in to `backspring-labs`, in a browser on the Mac. The labels are GitHub's own,
as in [the runbook of the other App](claude-code-github-app.md).

1. Open <https://github.com/organizations/backspring-labs/settings/apps/new>.
2. Fill in these, and leave the rest as it is:

   | Field | Value |
   |---|---|
   | GitHub App name | `nostromo-work-record`. If it's taken, `backspring-nostromo-work-record` |
   | Homepage URL | `https://github.com/backspring-labs/nostromo` |
   | Webhook → **Active** | **untick it** |

3. Under **Repository permissions**, set **Issues** to **Read & write**. GitHub sets Metadata to Read-only by
   itself. Leave every other one, and all organization and account permissions, at **No access**.
4. Under **Where can this GitHub App be installed?**, choose **Only on this account**.
5. Click **Create GitHub App**. Write down the **App ID** that the next page shows.
6. In the left sidebar, open **Credentials**, then **Key pairs**, and click **New key**. The browser downloads a
   `.pem` file.
7. In the left sidebar, open **Install App**, and click **Install** next to `backspring-labs`. Choose **Only select
   repositories**, select `nostromo` and nothing else, and click **Install**. The address of the page that opens
   ends in a number: the installation ID.

Neither ID is a secret. The key is: never paste it anywhere.

## 2. Install the service (the owner, about 5 minutes)

**Needed first:** a deployed release that has `infrastructure/spark/bin/work-service`, and the spend record
([deployment.md](deployment.md#root-steps-run-from-a-fresh-clone-never-from-optnostromo),
`install-spend-record.sh`). `crewctl spend` shows a figure for each paid role once it runs.

1. **On the Mac,** send the key to your own account on the Spark:

   ```bash
   chmod 600 ~/Downloads/*nostromo-work-record.*.private-key.pem && scp -p ~/Downloads/*nostromo-work-record.*.private-key.pem spark:work-app.pem
   ```

2. **On the Spark, in your own account,** make the root-owned clone `"$C"` of
   [deployment.md](deployment.md#root-steps-run-from-a-fresh-clone-never-from-optnostromo). Then, with the two
   numbers from section 1:

   ```bash
   sudo bash "$C/infrastructure/spark/bin/install-work-record.sh" APP_ID INSTALLATION_ID ~/work-app.pem
   ```

   **Expect,** among systemd's own lines:

   ```
   admitted: ash, brett, dallas, lambert, mother, owner, parker, ripley
   right: nostromo-work-record[bot] can write issues in backspring-labs/nostromo, and nothing else
   nostromo-work: active
   nostromo-work-posts: every minute
   The key is in /etc/nostromo/work/app-....pem, and /home/.../work-app.pem is deleted. Delete the copy on the Mac as well.
   ```

   **If it says `WRONG:`,** the App can do more than this, or less, or reaches another repository. Correct it on
   GitHub, and run the same command again. **If it says `NOT CHECKED:`,** GitHub gave no usable answer. Run it
   again; with a 401, the key or the App ID is wrong.

   Either way nothing was changed. The new key and settings are put in use only once GitHub's answer is right, so
   what was installed before goes on, also after a restart or a deploy.
3. **On the Mac,** delete the download: `rm ~/Downloads/*nostromo-work-record.*.private-key.pem`

**To check it,** in your own account on the Spark: `crewctl work list`. **Expect** `no open items`. Without a new
login since you were added to the group `nostromo`, it says that the record isn't reachable.

**From then on,** a deploy restarts the service with the others and checks that it stays up. A change to its unit
file, or a new crew account, needs the installer again, without the three arguments.

## 3. Use it

```bash
crewctl work list                                        # open items; --holder parker, --state REVIEW
crewctl work show NW-3                                   # all of it, and which moves may follow
crewctl work move NW-3 --at FINDING:1 INVESTIGATING
crewctl work link NW-3 --at VERIFYING:6 evidence https://...
crewctl work --help                                      # the others
```

- **`--at` is the state and the revision that you last read.** If the item has moved since, the change is refused,
  so that nobody acts on an old picture. Read it again first.
- **The same command again is the same request.** After a lost answer, send it again: it is done once.
- **`NOT CONFIRMED` (exit code 75)** means that the change is in the journal and GitHub doesn't have it yet. The
  service completes it within a minute of GitHub's return. Nothing else about that item is taken until then.
- **Ripley or the owner opens an item from a file.** Every field is needed:

  ```json
  {
    "title": "Keep the lease alive through a slow gate",
    "lane": "b",
    "squadops_issue": 3541,
    "authorized_by": "N4",
    "accountable": "ripley",
    "holder": "parker",
    "objective": "A lease outlives a gate that takes ten minutes.",
    "scope": "The renewal of the lease.",
    "excluded": "The gate itself.",
    "acceptance": ["A gate of ten minutes keeps its lease."],
    "validation": ["The unit regression, and the wiring test."],
    "evidence_required": ["The log of the run."],
    "escalate_when": ["The lease would need another owner."],
    "reviewers": ["dallas"],
    "acceptor": "owner",
    "class": "planned",
    "reservation": "NB-1"
  }
  ```

  `lane` is `a` for design and architecture, and `b` for findings and defects. The repository is public, so
  nothing private goes into an item. One more field may be there: `"thread"`, the id of the message in
  `#squadops-dev` that the item came from (64 characters). The item is then followed in that thread.

### Follow it in Buzz

Each item has one thread in `#squadops-dev`. Within about a minute of each step, Mother's account posts there who did
what, the reason, and whose move is next. No model runs for it. It posts only what GitHub has confirmed.

- **You are mentioned** when an item begins to wait for you: to accept it, or to rule on an edit made by hand.
- **Nobody of the crew is ever mentioned,** because a mention starts a paid turn. A name or a key that a role wrote
  into a reason or a title is made harmless first.
- **A used-up amount** is posted once.
- **The record is the issue.** What happened while Buzz was away is posted when it is back. If that is too long for one
  message, the rest follows a minute later. If the program is cut off between posting and noting it, one post comes
  twice.

## 4. The budget ledger: `crewctl budget`

```bash
crewctl budget                       # each paid role's month, the open reservations, what is used of them
crewctl budget reserve --class planned --for "Keep the lease through a slow gate" parker=8 dallas=2
crewctl budget add NB-4 parker=3 --reason "..."
crewctl budget release NB-4 --reason "..."
```

- **Before an item is opened, Ripley or the owner reserves for it:** an amount for each paid role that works on it,
  the review by Dallas included. The answer names the reservation, and the item carries that name.
- **There is room only for what is left** after this month's spending, Campaigns' protected share, the recovery
  allowance, the open reservations, and one turn that goes to its limit. The figures are in `crew/budgets.yaml` and
  `crew/manifest.yaml`. They are the owner's. Campaigns stay within their share in turn: the broker sees to that.
- **Ripley and Parker share the Claude credits.** Their own amounts add up to more, so an amount for them also has to
  fit into what is left of the credits. While one's spending isn't known, nothing is admitted for the other either.
- **Each call counts at the company whose model it was,** also after its role has gone to another company within the
  month, or to a local model. A role's own budget is for its whole month, wherever it was spent. So `provider` in
  `crew/prices.yaml` has to be right, and a model stays in that table until the last month in which it was used is over.
- **At every step that spends, the ledger is asked again.** When an amount is used up, the item stops, and its holder
  asks Ripley or the owner, who can `add` to it. It can always be blocked or dropped.
- **An escalation waits for Ripley, so Ripley needs an amount too** before the item goes back to `INVESTIGATING`. It
  can be added then.
- **A role's turn counts against an item while the item's next step is that role's.** With two such items it counts
  in full against both, so it is best to hold one at a time.
- **Closing an item releases what is left of its reservation,** once GitHub has the change. Until a change is confirmed,
  the item holds what it held before as well.

**Once a month, the owner compares the bills (about 10 minutes).** From the first day of a month in UTC, look up the
past month's cost of each paid role on its provider's usage page. If a role was paid at two companies in that month,
add both up: after a switch, and for Ripley and Dallas when they checked Campaigns. Then, in your own account on the
Spark:

```bash
crewctl budget reconcile ripley 2026-12 --billed 21.40
```

**Expect** a line with both figures and the difference. Do the same for `parker` and `dallas`. A month stays due until
all three are done, also after the next one is. While any is due, nothing discretionary is admitted: no reservation, no
addition to one, and no new item. Planned work, defects, maintenance and items that were admitted before go on. If a
bill is much higher than the record, tell a session: calls are missing from the record, and the ledger then gives out
too much.

## 5. When something is wrong

| What you see | What it is, and what to do |
|---|---|
| `CHANGED OUTSIDE (...), waits for the owner` | Somebody edited, closed or relabelled the issue by hand. The record never writes over that. The owner runs `crewctl work show NW-3`: it says line by line what was changed, and ends with the command that puts the record back over exactly that edit. If the issue is edited again before that, the command is refused, and `show` has the new edit. If the edit was right, Ripley or the owner makes the same change with `amend` afterwards |
| `CHANGED OUTSIDE`, and the issue was deleted or moved to another repository | A deleted issue can't come back, so `restore` can't help. If it was transferred, transfer it back and restore it. Otherwise the item stays as it is, and the work goes on under a new one |
| `NOT CONFIRMED`, and `issue 212 was opened by the work record and changed before it was confirmed` | GitHub's answer to an opening was lost, and somebody edited the issue before the record found it again. It doesn't guess, because a second issue for the same item would be one too many. The owner undoes the edit on GitHub (the issue's edit history has the old text), or deletes the issue. The opening is then completed within a minute |
| `A LINE IS MISSING in the issue's history` | The change is made, and GitHub refused the comment that tells of it. It is tried again every ten minutes. If it stays, the service's journal has GitHub's reason, for example that the issue is locked |
| `what Dallas has spent isn't known` | The spend record is missing, older than 15 minutes, or couldn't read a log. `crewctl spend` says which, and [deployment.md](deployment.md) what to do. Nothing is admitted until it is current again |
| `Parker's $8.00 for this item are used up` | The holder asks Ripley or the owner in the item's thread. They add to it with a reason, or the item is blocked or dropped |
| `Dallas has no room for another turn this month` | The month's money outside the protected share is spent. The item waits for the next month (in UTC), or the owner changes the figures |
| `the work record isn't reachable` | `systemctl status nostromo-work` and `journalctl -u nostromo-work -n 50`. The journal names the place of an error, and never what was asked |
| `GitHub refused the writer's request (HTTP 403)` | The App was suspended, or lost its permission. Ask GitHub what it can do, as below |
| Nothing comes in Buzz, and `crewctl work show` has the step | `journalctl -u nostromo-work-posts -n 20`. It says what failed, with Buzz's own reason, and tries again every minute. The record doesn't depend on it |
| An item's thread isn't the one named in its `thread` | Three tries said that `#squadops-dev` has no such message, so the item got a thread of its own |
| `another work writer is running on this journal` | A second copy was started by hand. Only the service opens the journal |

**To ask GitHub again what the App can do,** run the installer again without its three arguments, from a new
root-owned clone. It asks before it changes anything, and prints `right:`, `WRONG:` or `NOT CHECKED:`. Only after
`right:` does it restart the service.

**If the journal is lost,** every item is still whole in its issue, in a hidden line. Reading them back in isn't
built, so stop the service and bring it to a session.

## 6. To stop it

- **At once:** `sudo systemctl disable --now nostromo-work`. Nothing else depends on it, and the issues stay. Only
  the owner can: the supervisor's account may restart the service for a deploy, and neither stop nor start it.
- **Only the posts in Buzz:** `sudo systemctl disable --now nostromo-work-posts.timer`. With `enable --now` they go on
  from where they stopped.
- **The App:** the organization's **Settings → Third-party Access → GitHub Apps → Configure**, then **Suspend**.
- **If the key is lost or leaks:** make a new one as in step 6 of section 1, run section 2 with it, then delete the
  old one on the page where you made it.

## 7. What has been tried

Sections 1 and 2 haven't been run against GitHub, because the App doesn't exist yet. The installer, the service
and `crewctl work` were run in a container on 2026-12-25 and 2026-12-26, with real accounts, systemd and polkit, and
a stand-in for GitHub. That included a replacement key that was refused, one that GitHub didn't answer for, one that
was cut off, and a service that didn't stay up: each time the installation before it stayed in use.

The ledger and `crewctl budget` were run there too, with the real spend record, its installer and its timers, on logs
made for the trial. Not tried: the monthly comparison with a real bill.

The posts were run there with the real timer and account, and a stand-in for the `buzz` command: Mother's key missing,
Buzz away, the record away, an item followed in a thread that exists, an edit by hand and a used-up amount. Not tried:
Buzz itself. What counts as a mention was read in the source of the build that runs here (`cc28660`).
