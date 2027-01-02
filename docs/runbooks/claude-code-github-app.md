# The GitHub App for Claude Code sessions (D-N17)

Claude Code sessions change this repository under the owner's own GitHub login. GitHub doesn't let an
author approve their own pull request, so today the owner can't approve one there. This App gives the
sessions a name of their own. The owner can then approve as somebody else, and `main`'s rules can require it.

- **It is only for the Claude Code sessions that change Nostromo.** No crew role, SquadOps lane or Nemo
  session uses it, and it shares no key with any of them.
- **The owner creates it and authorizes its key.** Both need an owner of the organization.
- **Human approval stays the owner's.** Creating the App changes none of `main`'s rules.

The labels are GitHub's own, from its documentation on 2026-12-22:
[registering an App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app),
[its keys](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps),
[installing it](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app).

## 1. Create it (the owner, about 10 minutes)

**Needed first:** nothing but an owner's sign-in to `backspring-labs`, in a browser on the Mac.

1. Open <https://github.com/organizations/backspring-labs/settings/apps/new>.
2. Fill in these, and leave the rest as it is:

   | Field | Value |
   |---|---|
   | GitHub App name | `nostromo-claude-code`. If it's taken, `backspring-nostromo-claude-code` |
   | Homepage URL | `https://github.com/backspring-labs/nostromo` |
   | Callback URL and Setup URL | empty |
   | Request user authorization (OAuth) during installation, and Enable Device Flow | not ticked |
   | Webhook → **Active** | **untick it** |

3. Under **Repository permissions**, set two. Leave every other one at **No access**, and set none under
   **Organization permissions** or **Account permissions**.

   | Permission | Level | For |
   |---|---|---|
   | **Contents** | **Read & write** | pushing branches |
   | **Pull requests** | **Read & write** | opening and updating pull requests, and commenting on them |
   | Metadata | Read-only | GitHub sets it by itself |

4. Under **Where can this GitHub App be installed?**, choose **Only on this account**.
5. Click **Create GitHub App**. Write down the **App ID** that the next page shows.
6. **Make its key.** In the left sidebar, open **Credentials**, then **Key pairs**, and click **New key**. The
   browser downloads a `.pem` file. Then, in a terminal on the Mac:

   ```bash
   d=~/.config/nostromo/secrets/claude-code; mkdir -p -m 700 $d && mv ~/Downloads/*nostromo-claude-code.*.private-key.pem $d/github-app.pem && chmod 600 $d/github-app.pem; ls -l $d
   ```

   **Expect** one line that starts with `-rw-------` and ends with `github-app.pem`.
7. **Install it.** In the left sidebar, open **Install App**, and click **Install** next to `backspring-labs`.
   Choose **Only select repositories**, select `nostromo` and nothing else, and click **Install**. The address
   of the page that opens ends in a number: the installation ID.

**Then tell the session** the App's name, its App ID and its installation ID. None of them is a secret. The key
is: never paste it anywhere.

## 2. What it isn't given

| Not given | Why |
|---|---|
| Administration, or a bypass of any ruleset | With either it could undo `main`'s rules |
| Workflows | It could edit the checks its own pull requests have to pass. A change under `.github/workflows/` goes through the owner's login |
| Issues | `crewctl work` is to be the only writer of tracking issues (plan §2.1). A session drafts an issue, and the owner decides to file it |
| Actions, Checks, Secrets, Environments and the rest | Nothing here needs them. CI's results are public |

## 3. Check it

**The owner's check.** It reads, with the owner's own login on the Mac:

```bash
gh api orgs/backspring-labs/installations --jq '.installations[] | select(.app_slug | endswith("nostromo-claude-code")) | .repository_selection, .permissions, .events'
```

**Expect** exactly these three lines. Anything more is a permission too many:

```
selected
{"contents":"write","metadata":"read","pull_requests":"write"}
[]
```

`selected` doesn't say which repositories. **On the installation's page, Repository access shows `nostromo` and
nothing else.** That page is the one step 7 ended on: the organization's **Settings → Third-party Access → GitHub
Apps → Configure**.

**The session's checks.** It uses the App's own token, which lasts an hour. Nothing here touches `main`.

| # | It tries to | Expect |
|---|---|---|
| 1 | list every repository the App is installed on, using a token requested without naming any repository. [A token that names some](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) shows only those | one: `backspring-labs/nostromo` |
| 2 | push a branch, and open a draft pull request from it | allowed, and the author is the App |
| 3 | approve that pull request as the App | refused: an author can't approve their own |
| 4 | push a branch that changes a file in `.github/workflows/` | refused: no Workflows permission |
| 5 | push to `squad-ops`, as a dry run | refused: not installed there |
| 6 | read the repository's secrets list, and `main`'s branch protection | refused: no Secrets, no Administration |

**Last, the owner opens that draft in the browser.** Under **Files changed**, the review menu offers
**Approve**, which GitHub doesn't offer on the owner's own pull requests. The session then closes the draft,
deletes the branch, and records what it saw.

None of section 3 has been run, because the App doesn't exist yet. The owner's command was run on
2026-12-22 against an App that does, to see that it answers in this form.

## 4. What changes then, and what doesn't

- **The sessions push and open pull requests as the App.** A small pull request records its IDs and says so in
  `AGENTS.md`.
- **The owner's approval in the conversation stays the interim control.** D-N17 never reports it as equal to an
  enforced one. It becomes enforced when `main`'s ruleset requires an approval from someone other than the
  last person to push. That is a later change, proved in the isolated repository first, and authorized by the
  owner separately.
- **Until that change, GitHub itself wouldn't stop the App from merging.** Contents covers merging a pull request.
  It covers creating a tag and a release too, and nothing in #92 limits those. A rule that keeps tags named
  `v*` to the owner is worth adding before 0.1.
- **The owner's login stays on the Mac.** A session runs under the owner's Mac account, so it can still reach
  that login. The App shows who wrote a change and lets GitHub ask for a second person. It isn't a wall
  against a session that uses the owner's login anyway. Taking that login out of reach is a step of its own.
  It has to wait for SquadOps's handover: its lanes use the same login until then, and get no identity of their own
  (the owner's ruling of 2027-01-02, D-N28 in the plan's §9.9).

## 5. To stop it

- **At once:** the organization's **Settings → Third-party Access → GitHub Apps → Configure**, then **Suspend**.
- **If the key is lost or leaks:** make a new one as in step 6, replace the file, then delete the old one on the
  same page.
