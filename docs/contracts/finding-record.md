# The Finding Record

A defect in SquadOps, written so that somebody else can read it again. Plan §2.4 and §2.5.

- **It is an issue in squad-ops.** The item's tracking issue here links to it, and stays the contract for
  the work.
- **Ripley files it,** under her own App, after Dallas has challenged it. Whoever saw the defect gives her
  what they saw. (The Operating Model's §17 has Mother file it. She can't write to squad-ops, and the plan
  replaces that.)
- **Nothing in it names this repository, its files or its rules.** SquadOps is a product of its own. Say
  "the operator" or "the operator's crew".
- **It has one of squad-ops's own labels** (`track:spark` or `track:macbook`, by the files the fix changes),
  and no label of ours.

## Template

```markdown
## What happened
<What was seen, with the Campaign, cycle and run ids, the commit that was deployed, and the time in ET.
The log line or record field quoted, never paraphrased.>

## Why
<The cause, read from the code: file and line for each step. If it isn't known, "Not known", and nothing
that sounds like a cause.>

## Reproduced
<The command, test or replay that fails on today's main, with the commit and its output.
Or "Not reproduced", and what was tried.>

## What it is not
<Each likely cause that was ruled out, with what rules it out.>

## What is needed
<The layer and the place, and the proof that will show it fixed. Not the code.>

## Done when
<What closes it, as checks that can fail.>

## Not in this
<Other defects found on the way, each with its own issue number.>
```

## Rules

- **Run the failing case on `main` before filing.** An open issue is no proof that the defect is still there.
- **Look for an existing issue first,** and add to that one.
- **The first two parts are never left out.** Without ids nobody can look again.
- **"Not known" is a good ending.** With what happened and what it isn't, it is worth more than a likely story.
- **What it cost is said as a number** when it cost something: hours, tokens or a lost increment.
- **Read the issue back** from GitHub after filing it, and give its link in the thread.
