# What makes a model's work cheaper

A running list, begun 2026-12-31. Add a lesson when a measurement supports it, with the date and where the figures are.
**Measured** is our own work. **Published** is somebody else's benchmark, on other tasks than ours. Dollars are estimates
from the roles' logs and `crew/prices.yaml`.

## What the money goes on

1. **The context costs more than the answer.** In batch 2, writing context was about two thirds of Ripley's and Parker's
   cost and half of Dallas's. Output, thinking included, was about a fifth. *Measured,
   [batch 2](../infrastructure/spark/evidence/cost-per-batch-2026-12-31.md).*
2. **Every call sends the whole session again.** So cost follows the number of calls times the size of the context. Fewer
   calls and smaller tool output save more than shorter answers. *Measured, 2026-10-01: one review by Ripley, 93 calls,
   10.3M tokens read, about $6.77.*
3. **Waiting costs money.** Each "is it done yet?" is a full call. Dallas spent about $1.66 of a $3.87 review asking whether
   a check had finished. End the turn, and come back when there is a result. *Measured, 2026-12-29, #171.*
4. **A pause can cost as much as work.** The provider keeps a session for five minutes by default, and after that the
   context is written again at full price: 34% of Ripley's cost and 42% of Parker's. Keeping it for an hour costs more to
   write, and pays from the first pause of more than five minutes. *Measured pauses. The saving, about $3.30 a batch, is
   an estimate until batch 3.*

## Choosing a model

5. **Compare the cost of a finished task, not of a token.** Haiku 5.5's tokens cost a twentieth of Sonnet 5.6's. Its tasks
   cost only about 40% less ($0.46 against $0.74), at less than half the score (22 against 49). *Published.*
6. **A stronger model at low effort can beat a weaker one at high effort, for the same money.** Opus 5.6 at low: score 59,
   $1.44 a task. Sonnet 5.6 at high: 54, $1.42. *Published. Not tried on our work.*
7. **Effort does something different to each model.** From medium to low, Opus 5.6 loses almost nothing (58.9 to 58.7) and
   saves 11%. GPT-6.2 Sol saves half, and drops from 48 to 36. *Published.*
8. **Newer can be cheaper and better.** GPT-6.2 Sol costs a third of GPT-5.6 Sol at the same tokens ($3.26 against $9.99
   for Dallas's part of batch 2). We switched to the older one on December 28 without checking. Look at the provider's
   current models before every switch, and about once a month. *Measured tokens, list prices.*
9. **The dearest model isn't always the better reviewer.** GPT-6.3 Astra would cost Dallas four times what GPT-6.2 Sol does, and
   found no more of the known bugs (69% against 73 to 74%, on different test sets). *Published.*

## Before and after a switch

10. **Repeat past work first.** Give the new model a real task whose right answer is known, as it stood then. Two reviews
    cost $0.53. *Measured, 2026-12-31.*
11. **Look at what it missed, not only at the verdict.** GPT-6.2 Sol gave the right verdict both times, but missed one of
    three known blockers. It also found a real fault that GPT-5.6 Sol only found after the merge. *One run each.*
12. **Count the extra rounds.** A cheap reviewer that sends more work back spends the author's money. *Not measured yet:
    watch how often Dallas returns Parker's work in batch 3.*

## Local models

13. **They cost time instead of money, and a long history slows them most.** Brett starts a summary at about 47,000 tokens,
    and one took three minutes. After it, the turn ended with steps undone. A fresh session for each step is the remedy we
    are trying. *Measured, 2026-12-30, #172. The remedy isn't live yet.*
14. **Paid models are for judgement:** design, dev lead and adversarial review. Reading, collecting and, in time, most of
    the development go to local models. *The owner's direction, 2026-12-31.*

## Never a saving

Skipping a review, dropping the evidence for a claim, or letting one more silent failure through.
[The rule](specs/crew-operating-model.md) is in §35.5 there.
