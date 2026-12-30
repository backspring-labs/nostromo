# Why Brett's turns end early, 2026-12-30

Read from Brett's journal and the relay's access log. Harness: `buzz-acp`, `buzz-agent` and `buzz-dev-mcp` at
`cc28660c61`. Model: `qwen3.8-27b-tf-nvfp4`. Times are Eastern.

## The three turns of 2026-12-29

All three were for one piece of work in squad-ops. Both commits existed at 7:28 pm. They were pushed the next morning.

| Began | Lasted | Ended | Last post in the turn |
|---|---|---|---|
| 7:17:58 pm | 15:00 | `hard timeout (900s cap…)`. From 7:28:50 to 7:31:44 the harness had the model summarize its history (47,682 tokens to 11,186), and the next call took 65 s | 8 s before the end: "running the final proof …, then push and open the PR" |
| 7:33:03 pm | 4:36 | `stop=EndTurn`: 271 tokens, no tool call. This was the harness's own retry of the first message, in a new session | the pickup message |
| 11:02:19 pm | 2:19 | `stop=EndTurn`: 351 tokens, no tool call, in the middle of the proof | the pickup message: "…, then push and PR into `next`" |

## Why nothing objected

- **The reply reminder** (`BUZZ_AGENT_REQUIRE_REPLY`) objects only if the turn has had no `buzz messages send` at all
  (`agent.rs`, `buzz_reply_call_seen`). `base-brett.md` asks for a pickup post first, so it was silent from then on.
- **The to-do list** in `buzz-dev-mcp` can object to a turn that ends with a step open (its `_Stop` hook). `buzz-agent`
  asks only the servers named in `MCP_HOOK_SERVERS`, which the launcher didn't set. Buzz Desktop sets it for this harness.

## What isn't known

What the model wrote in its last answer in the second and third turn: nothing kept it. So it may have decided to stop, or
it may have written a command that the engine couldn't read. The engine turns such a command into text, ends the
answer with `stop` and logs nothing. The to-do list objects in both cases.

## The rehearsal

On the Spark, with the installed programs, a scripted stand-in for the model on the loopback, a throwaway key and no
relay. `buzz-acp run --task -` started `buzz-agent` and `buzz-dev-mcp` with the launcher's own values. The second and
third rows drove `buzz-agent` directly.

| The script | Settings before | With this change |
|---|---|---|
| A pickup post, work, then text only, with two steps open | ended, the push never ran | one objection, then the push ran and the list was closed |
| The same without the pickup post | two reply reminders, went on | – |
| The model stops every time it is asked | – | three objections, then the turn ends |
| Blocked: posts it and empties the list | ended | ended, no objection |
| The history is summarized half-way | the list is gone | the list is given to the model again |

- **The log:** the model's text and its tools' names were in it, the command's text wasn't. The second line of a text of
  three lines arrived as `sent ping to relay`, with nothing in front.
- **The watch's guard,** against 14 days of the journals of six roles: 178,487 lines that the watch looks for, none
  passed over.
- **Not shown:** that Brett's real model writes the list and heeds the objection. `buzz-acp run` also doesn't log a turn's
  start and end (`pool::prompt`), so those two lines are read from the source only.
