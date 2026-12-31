# What a batch costs, and Dallas on GPT-6.2 Sol: 2026-12-30 and 2026-12-31

For plan §9.6 (D-N25). Times are Eastern. Dollars are estimates from the roles' own logs and `crew/prices.yaml`; the
providers' pages are the bill.

## Batch 2, measured

Every paid call of the crew's from December 29, 7:16 pm, to the end of the batch on December 30.

| Role | Calls | Context written | Context read back | Output | Cost |
|---|---:|---:|---:|---:|---:|
| Ripley (Opus 5.6) | 194 | 1.81M | 8.18M | 134K | $13.37, credits |
| Parker (Sonnet 5.6) | 233 | 2.10M | 9.87M | 168K | $7.92, credits |
| Dallas (GPT-5.6 Sol) | 155 | 0.80M | 6.14M | 63K | $9.99, cash |

- **About two thirds of Ripley's and Parker's cost is context being written, and a fifth is output.** So the price of the
  context and how long it is kept matter more than how much a model thinks.
- **Context written again after a pause of more than five minutes:** Ripley $4.58 (34%, 19 pauses), Parker $3.30 (42%,
  25 pauses). With a cache of one hour, the same calls come to $11.96 and $6.03.

## The same tokens on other models

| | Ripley's | Parker's | Dallas's |
|---|---:|---:|---:|
| Opus 5.6 ($4/$20) | **$13.37** | $15.85 | $6.51 |
| Sonnet 5.6, GPT-6.2 Sol ($2/$10 each) | $6.69 | **$7.92** | $3.26 |
| GPT-6.3 Astra ($8/$40) | $26.75 | $31.70 | $13.02 |
| GPT-5.6 Sol ($5/$30) | $19.43 | $23.11 | **$9.99** |

Another model wouldn't use exactly these tokens. What each needs for a task, and what it achieves, from
[Artificial Analysis](https://artificialanalysis.ai/models/claude-opus-5-6), read on December 31 (general tasks, not ours):

| Model and effort | Index | Cost of a task | Terminal-Bench 4.1 |
|---|---:|---:|---:|
| Opus 5.6, medium (Ripley) | 58.9 | $1.62 | 66% |
| Opus 5.6, low | 58.7 | $1.44 | 65% |
| Sonnet 5.6, high | 54.2 | $1.42 | 57% |
| Sonnet 5.6, medium (Parker) | 49.1 | $0.74 | 52% |
| GPT-6.3 Astra, medium | 53.7 | $1.20 | 61% |
| GPT-6.2 Sol, medium (Dallas, new) | 47.9 | $0.47 | 54% |
| GPT-5.6 Sol, medium (Dallas, until now) | not given | not given | 15% |
| Haiku 5.5, medium | 22.1 | $0.46 | 15% |

- **If Parker's work has to get better,** Opus at low effort costs the same as Sonnet at high effort, and is ahead of it.
- **For code review,** CodeRabbit measured [GPT-6.2 Sol](https://coderabbit.ai/blog/gpt-6-2-sol-and-astra-review) at 73 to
  74% of the known bugs, and [GPT-6.3 Astra](https://coderabbit.ai/blog/gpt-6-3-astra-code-review) at 69%, on
  different sets of pull requests.

## Two past reviews, repeated on GPT-6.2 Sol

On December 31 at about 11:20 am, in Dallas's account, with Dallas's key, prompt, limits and the installed Codex 0.154.0.
Each run got the original request, a clone that ended at the reviewed commit, and the pull request's text, the issue and
the checks as they were then. GitHub and Buzz were stubs, and nothing was posted. The logs show no look at a later state.

| Review | GPT-5.6 Sol, then | GPT-6.2 Sol, now |
|---|---|---|
| squad-ops #3932 at `cddb1cbef8` | $0.75. One blocker: the test strips spaces from the agents' ids, the runtime doesn't | $0.22, 42 s. **The same blocker,** and how to prove it's gone |
| squad-ops #3927 at `af8de5747b`, with #3923 | $1.09. Two blockers: the 15-minute bound doesn't cover the start; a failed deploy record is written down as `restored` | $0.31, 51 s. **The first one, not the second.** Three more, below |

The three more, checked against the code of that commit:
- **`doctor` stops failing as soon as any Ollama container runs.** Right. GPT-5.6 Sol found it only on December 30, after the
  merge, and #3931 fixed it.
- **A watchdog that is itself stopped during a restoration leaves no record of it.** Right. The pull request's
  final text names it as a limitation.
- **The results of `docker kill` and `docker rm` aren't looked at,** so a kill that failed is written down as one. Right by
  reading the code, and still so on `next`.

**Read this with care.** It is one run of each. The original runs also read GitHub and posted, so they had more to do: at
equal tokens the new model costs a third, not the 29% above. It missed a real blocker, and it called more things blocking,
which can mean another round. Each run warned that Codex has no settings for this model and uses its fallback ones.

## The one-hour cache

Checked with a stand-in for Anthropic's server, without a paid call: with `CLAUDE_CODE_PROMPT_CACHE_TTL=1h`, the installed
Claude Code 2.1.355 asks for `ttl: 1h` on both models, and without it for five minutes. **Not checked:** the saving on the
crew's own keys. After the first turns, `ephemeral_1h_input_tokens` in the roles' logs shows it.
