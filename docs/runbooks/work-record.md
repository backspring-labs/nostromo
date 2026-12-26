# The crew's work record: `crewctl work`

Each item of engineering work that the crew does on SquadOps has one tracking issue in this repository. The
service `nostromo-work` writes it, and nothing else does (plan §2.1, D-N2). It checks who asks and whether the
move is allowed, writes to its journal, then to GitHub, and then marks the change done.

- **Who may do what** is in `crew/work.yaml`, and the moves are in `crew/lifecycle.yaml`. Both are the owner's.
- **Until the budget ledger exists (#115), it refuses to open any item.** Installing it before that proves the
  App and the account, and nothing more.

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

**Needed first:** a deployed release that has `infrastructure/spark/bin/work-service`.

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
   The key is in /etc/nostromo/work/github-app.pem, and /home/.../work-app.pem is deleted. Delete the copy on the Mac as well.
   ```

   **If it says `WRONG:`,** the App can do more than this, or less, or reaches another repository. Nothing was
   started. Correct it on GitHub, and run the same command again.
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
    "reservation": "the id of its reservation in the budget ledger"
  }
  ```

  `lane` is `a` for design and architecture, and `b` for findings and defects. The repository is public, so
  nothing private goes into an item.

## 4. When something is wrong

| What you see | What it is, and what to do |
|---|---|
| `CHANGED OUTSIDE, waits for the owner` | Somebody edited, closed or relabelled the issue by hand. The record never writes over that. Read the issue. Then the owner runs `crewctl work restore NW-3 --reason "..."`, which puts the record back. If the edit was right, Ripley or the owner makes the same change with `amend` afterwards |
| `CHANGED OUTSIDE`, and the issue was deleted or moved to another repository | A deleted issue can't come back, so `restore` can't help. If it was transferred, transfer it back and restore it. Otherwise the item stays as it is, and the work goes on under a new one |
| `the work record isn't reachable` | `systemctl status nostromo-work` and `journalctl -u nostromo-work -n 50`. The journal names the place of an error, and never what was asked |
| `GitHub refused the writer's request (HTTP 403)` | The App was suspended, or lost its permission. Ask GitHub what it can do, as below |
| `another work writer is running on this journal` | A second copy was started by hand. Only the service opens the journal |

**To ask GitHub again what the App can do,** run the installer again without its three arguments, from a new
root-owned clone. It asks before it changes anything, and prints `right:` or `WRONG:`. It restarts the service.

**If the journal is lost,** every item is still whole in its issue, in a hidden line. Reading them back in isn't
built, so stop the service and bring it to a session.

## 5. To stop it

- **At once:** `sudo systemctl disable --now nostromo-work`. Nothing else depends on it, and the issues stay.
- **The App:** the organization's **Settings → Third-party Access → GitHub Apps → Configure**, then **Suspend**.
- **If the key is lost or leaks:** make a new one as in step 6 of section 1, run section 2 with it, then delete the
  old one on the page where you made it.

## 6. What has been tried

Sections 1 and 2 haven't been run against GitHub, because the App doesn't exist yet. The installer, the service
and `crewctl work` were run in a container on 2026-12-25, with real accounts and a stand-in for GitHub.
