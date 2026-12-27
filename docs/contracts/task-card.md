# The Bounded Task Card

A piece of work that Brett can do without filling a gap in the design. Plan §2.5.

- **It is an issue in squad-ops, written by Parker** (or by Ripley, for a part of her own design). Its pull
  request closes it. Mother hands it to Brett with its link.
- **Nothing in it names this repository, its files or its rules,** as in the [Finding Record](finding-record.md).

> **No proof, no card.** If no test, guard or replay exists that fails when the work is wrong, the work isn't
> bounded. Parker does it, or first writes the proof.

## Template

```markdown
## Objective
<One sentence about the repository afterwards, which a reader can check against the diff.>

## Proof
<The test, guard, golden or replay that fails if the work is wrong, and the command that runs it.
Its output on today's main, with the commit: it has to fail there, or say what makes it fail.>

## Cause
<File and line, and how to reproduce it. For a finding: its issue, and what changed since.>

## Allowed
<The paths that may change.>

## Prohibited
<What may not change, by name: files, versions, pins and goldens, and defects next to this one.>

## Stop and hand back if
<By name. Always: the cause doesn't reproduce, the proof can't fail, the work needs another path.>

## Delivered means
<Where the result lives, and what is read back from there: the pull request at its commit, and any other
thing that somebody will rely on, by its address.>
```

**When the change adds, removes or re-weights a check, or changes what a record reads,** these are needed too:

```markdown
## Who reads it
| evaluator | the tree it sees | what it says when the file is missing |
|---|---|---|

## Removed
<What it produced, for whom, and what replaces it.>

## Control
<A stored failure that it must catch, and a stored success that it must pass.>
```

## Rules

- **Brett checks the cause and the proof on today's `main` before changing anything,** and hands the card back
  if either doesn't hold. Handing back is a good result.
- **Mother checks that each part is there,** and not whether it is right. A card without one goes back to Parker
  with its name.
- **"Delivered" is read back, not remembered.** The work is done when what the last part names was read from
  where it lives, after it was written there. A command that ended without an error is no proof: on 2026-12-16
  an edit replaced a whole document with a single `-`, and two roles reported it done.
