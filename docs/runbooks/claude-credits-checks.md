# Checks before linking the Claude credits (D-N11)

The owner's Claude plan includes monthly credits for the Claude API. D-N11 would put them into a Console
organization made for the crew alone: $25 for Dallas, $75 for Lambert, and no way to be charged. These are
the owner's checks before that. **They only look. Don't click "Link organization" during any of them.**

Nothing has been linked, created or activated. Anthropic's terms were read again on 2026-12-22:
[the monthly credits](https://support.claude.com/en/articles/17154008),
[how API usage is paid for](https://support.claude.com/en/articles/8977456),
[spend limits](https://platform.claude.com/docs/en/api/rate-limits#spend-limits),
[workspace limits](https://platform.claude.com/docs/en/manage-claude/workspaces#workspace-limits) and
[the credit terms](https://www.anthropic.com/legal/credit-terms).

## Does the offer hold the owner's limits?

| The limit | Does it hold? |
|---|---|
| No cash charge | **Yes,** in an organization with no payment method, purchased credit, auto-reload or invoicing. When the credits run out, requests stop, and nothing is charged to the Claude plan |
| At most $100 a billing cycle | **Yes on Max,** which gives $100. **No on Ultra,** which gives $200. Moving from Max to Ultra adds credits at once |
| $25 for Dallas and $75 for Lambert, each billing cycle | **No, not by Anthropic's own limits.** A workspace's limit runs by calendar month, and the credits run by billing cycle |

**The third is a discrepancy, so the credits aren't ready to link.** Say the cycle starts on the 15th. Dallas could
spend $25 by the 31st and $25 more from the 1st, and both come out of the same $100. No cash is at risk, but
Lambert's share is. The budget ledger is what holds each role to its share of a cycle (plan §2.10), and it isn't
built yet (N2). If the cycle happens to start on the 1st, the two line up to within a day.

**Recommended:** do the checks now, and link only once the ledger works.

## The checks (about 10 minutes, in a browser)

| # | Open | Look for | Expect | If not |
|---|---|---|---|---|
| 1 | <https://claude.ai/settings/billing> | the plan's name, and that it's active | **Max**, for at least seven days | Ultra gives $200, so the design changes. Pro and Free aren't eligible. Stop, and say which |
| 2 | the same page | the next payment date | any day. Write down the day of the month: the credits come shortly after it, and expire at the end of the cycle | — |
| 3 | the same page, **API credits** | whether an organization is linked | a **Link organization** button, and no organization named. **Don't click it** | An organization is named: stop, and say which. There is no such section: say so |
| 4 | [the credits article](https://support.claude.com/en/articles/17154008), "How to claim your credit" | how permanent a link is | "You can't change the linked organization yourself". Only Anthropic's support can. One organization a plan, and one plan an organization | It says something else: stop |
| 5 | <https://platform.claude.com/spending/billing>, for each organization already there | its name, payment method, purchased credit and auto-reload | at least the one that pays for Dallas today | — |

**None of the organizations in check 5 may ever be the linked one.** Each can be charged, and a link can't be moved.
The crew's has to be a new one.

**Then report:** the plan's name, the day of the month, linked or not, and the names from check 5. No card number,
no key and no screenshot of either.

## What could still produce a charge

| It takes | How the design excludes it |
|---|---|
| A payment method, with credit bought or auto-reload on. Turning auto-reload on can charge at once | The new organization never gets a payment method |
| An invoicing arrangement with Anthropic's sales team. Usage beyond the credits is then billed | A new organization has none, and none is asked for |
| Linking an organization that already has either | The link goes only to the new one |

## Later, when the owner decides to link

Not authorized yet. In this order:

1. The ledger works, and holds each role to its share of a credit cycle (plan §2.10).
2. The owner creates the new organization at <https://platform.claude.com>, and adds no payment method.
3. Its Billing page shows no payment method and no credit, and the button reads **Set up auto-reload**, so it's off.
4. The owner links it on claude.ai. This is the step that can't be undone.
5. Its Billing page shows the credit, the amount and the expiry date.
6. **Before any key exists,** at <https://platform.claude.com/spending/spend-limits>: the organization's
   **Monthly spend limit** at $100. Under **Workspace limits**, `nostromo-dallas` at $25 and `nostromo-lambert` at $75.
7. The keys, and plan §2.14's validation. Lambert's activation stays a separate decision, off the critical path.
