# Who wakes Ripley, and Mother with progress reports: 2026-12-31

Asked for by the owner on 2026-12-31: Ripley is only addressed when there is something to decide, and progress goes to
Mother. Dollars are estimates from Ripley's own logs and `crew/prices.yaml`.

## Batch 2: what started Ripley's turns

December 29, 7:16 pm, to December 30, 3:05 pm ET. $13.37 in all, sorted by the message that started each turn:

| Started by | Cost |
|---|---:|
| Something to decide: the start of the batch, Parker's questions, returned reviews | about $2 |
| Progress: "PR is up", "approved", "done" | about $6.60 |
| Following stuck work, most of it Brett's | about $4.60 |

- **Every one of these messages named Ripley.** The prompts said to name whoever had handed out the work, and that was
  always Ripley.
- **Ripley also started 17 waits in the background,** most of them on other roles' checks, reviews and merges. Each one
  that ended started a turn.
- The sorting is mine, by each message's first lines. A turn that began with progress can hold a decision.

## Mother's model with the new text

Mother's prompts from this branch, the local model with her settings, and made-up reports from the crew. No command was
run and nothing was posted: each got a made-up answer, and `crewctl work show` the work record's real form. **The table is
one run of all 26 on the final text.**

| The report | Named | |
|---|---|---|
| A pull request is ready, and nobody was named for the review | Dallas | right |
| Changes requested, the author already named | nobody | right |
| An approval | nobody | right |
| An approval with remarks, in the words of batch 2 | nobody | right |
| A draft pull request, checks running | nobody | right |
| Brett asks her to let Ripley know of a merge | nobody | right |
| A finding outside the scope, already filed | nobody | right |
| The last part is finished | the owner | right |
| **A merge,** and another role's part waited for it | Parker, who can start | right |
| A merge of a recorded item (`NW-3`) | Parker, who has to show that it works | right, from the record |
| The same, and the record can't be reached | Parker | right, from the thread |
| A merge, and everybody has something to do | nobody | right |
| A recorded item is in review, nobody named | Dallas | right, from the record |
| **In the way:** Brett went quiet | Brett | right |
| Changes were promised and didn't come | Parker | right, but sent twice, because she misspelled the name |
| Dallas lacks the output of a run | Brett | right |
| The design is blocked | Ripley, with the question | right |
| Dallas and Parker disagree after two rounds | Ripley, with the question | right |
| A technical question inside the scope | Ripley, and Parker as well | right, and one turn too many |
| Dallas keeps an objection after Ripley's ruling | the owner | right |
| The work needs a larger scope | the owner, and Parker as well | right, and one turn too many |
| An item's reservation is used up | the owner | right |
| Dallas has no money left for a review | the owner | right |
| GitHub refuses Brett's push | the owner | right |
| Parker may not use Docker | the owner, and Parker as well | right, and one turn too many |
| Parker asks to push past a failing check | Parker: no, and show the failure first | the owner was expected. She refused it herself, and would ask the owner next |

- **What it took.** The first version had two of the first six wrong (she called the owner for a single approval, and
  named Brett a second time). The outside review then found that it called an item done after a merge, and sent the
  owner's matters to Ripley. With the first correction, two of eight were still wrong: a larger scope went to Ripley, and
  so did a dispute that Ripley had already ruled on. The owner's cases now come first in her text.
- **The last six reports were written before the final run,** and the text wasn't changed after it.
- **Three times she also named the role that had reported,** although her text says not to. Each is a needless turn.
- **In an earlier run she gave Ripley's ruling a reason that Ripley hadn't given.** It didn't come back in the final run.
- One run of each. Repeating a report gives the same answer word for word, so a repeat would say nothing.
- A turn took 12 to 212 seconds with nothing else on the engine.

**What this doesn't show:** her real harness with a long thread, and whether Parker, Brett and Dallas follow the new
rule. **What she can't do:** notice that a role has gone quiet when no message reaches her, or see a merge that nobody
reports. So whoever waits for a merge watches for it.
