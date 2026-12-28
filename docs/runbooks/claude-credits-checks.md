# The Claude credits that pay for Dallas (D-N11, D-N24)

The owner's Claude plan includes $100 of monthly credits for the Claude API. They are linked to the Console
organization that holds the workspace `nostromo-dallas`, so they pay for Dallas. The design is in
[the plan](../specs/nostromo-1-0-commissioning-plan.md), §2.14.

## What the owner read on 2026-12-27

This page listed five checks to make before linking anything. They found a link that was there already.

| Check | What it says |
|---|---|
| The plan | Max, which gives $100 a cycle |
| The next payment | the 1st of the month. The new credits come shortly after it, and what is left of the old ones expires |
| The link | made, to the organization that Dallas has run in since September. Only Anthropic's support can change it |
| That organization's billing | auto-reload off, and no credit bought |

## The limits, all in the Console

| Limit | Amount | Where |
|---|---:|---|
| The organization's monthly limit | $100 | <https://platform.claude.com/spending/spend-limits> |
| `nostromo-dallas` | $50 | the same page, **Workspace limits** |

`crew/budgets.yaml` has Dallas's $50 as well, for the budget ledger. **The Console's limit is the boundary on
money, and the two are changed together.**

- **Keep the organization's limit above the sum of the workspaces'.** `budget-watch` recognizes a workspace's
  refusal and pauses the role. It doesn't recognize the organization's own, and the role would try again and again.
- **Anyone with a key in this organization draws on the same $100.** Give another user a workspace with a limit
  first, so that it can't use up what Dallas needs.

## No cash charge, as long as

- **auto-reload stays off.** Turning it on can charge at once;
- **no credit is bought.** When the credits run out, requests stop, and nothing is charged to the Claude plan.

Unlike the new organization that D-N11 had asked for, nothing but these two settings keeps it so.

## Still to be read

After Dallas's next turn, on <https://platform.claude.com/spending/billing>: the credits' balance has fallen. On
the usage page the turn is under `nostromo-dallas`. An answer from Dallas alone doesn't show what paid for it.

## If Dallas is refused on the 1st

The old credits expire and the new ones come only after the payment. A refusal in between ("credit balance is too
low") makes `budget-watch` pause Dallas until the 1st of the **next** month. Once the Billing page shows the new
credits, as `nostromo` on the Spark:

```bash
rm /opt/nostromo/state/budget/dallas.json   # the pause's record; without this, a deploy or a reboot pauses Dallas again
crewctl start dallas
```

This is read from `budget-watch`'s code. It hasn't been needed yet.

Anthropic's terms: [the monthly credits](https://support.claude.com/en/articles/17154008),
[how API usage is paid for](https://support.claude.com/en/articles/8977456),
[spend limits](https://platform.claude.com/docs/en/api/rate-limits#spend-limits) and
[workspace limits](https://platform.claude.com/docs/en/manage-claude/workspaces#workspace-limits).
