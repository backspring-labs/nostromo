# Change Evidence

What a reviewer needs to check a change without doing the work again. Plan §2.5.

- **It is the body of the pull request in squad-ops,** in that repository's own form
  (`.github/PULL_REQUEST_TEMPLATE.md`). Its three headings stay as they are. If the form there changes, it wins.
- **Whoever made the change writes it:** Parker, Brett, Ripley or Lambert.
- **Nothing in it names this repository, its files or its rules,** as in the [Finding Record](finding-record.md).

## Template

```markdown
## What
<What is true of the repository now, in the card's or the finding's words. What was left as it is, where a
reader would expect otherwise.>

Not in this pull request: <each defect found on the way, with its issue number, or "nothing">.
Deploy: <the services to rebuild, and any pin, hash or frozen file that moves, or "nothing">.

## Closes
<Closes #N, or "Refs #N — remaining: …", or "No issue: …".>

## Evidence
At commit <full sha>:
- Proof: <the command, and its output with the change and without it>.
- Regression: <the line with the counts, from the whole run>. Type ratchet: <its line>.
- Integration: <read from the CI job on this commit, with its link>.
- Read back: <each thing that somebody will rely on, the address it was read from, and what was there>.
<And what squad-ops's form asks for this kind of change: the entry point, where a check is evaluated, what a
removed thing produced, the rationale.>
```

## Rules

- **Every result names the commit it was measured on.** After another commit it is measured again, or named as
  older.
- **A proof is shown failing without the change.** One that was only seen to pass proves nothing.
- **Three claims count as untrue until shown:** a regression count that isn't from the whole run, "checked in the
  container" when only an import was tried, and a wiring test that is handed its own input.
- **What wasn't tried is said.**
- **Done is read back, not remembered.** Before reporting it done, read the pull request from GitHub: the head
  commit is the one that was tested, the body is the one that was written, and the files are the ones that were
  meant. The same for anything else that somebody will rely on, wherever it lives.
- **Reviewer:** never the author. Dallas reviews every change, and Parker also reviews Brett's and Lambert's,
  against the card. The review names the commit.
