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

## Where the time goes

Two more turns were cut off at 15 minutes on 2026-12-30, so three of the ten turns from the evening of the 29th to noon
of the 30th. The owner raised the limit to 25 minutes that day. Seconds, from the journal:

| Cut-off turn | Model answers | Summaries | Commands and the rest |
|---|---|---|---|
| 12-29, 7:17 pm | 579 | 174 (one) | 147 |
| 12-30, 9:27 am | 501 | 236 (two) | 163 |
| 12-30, 10:31 am | 355 | 63 (one) | 483 |
| **Together, of 2,701** | **1,435 (53%)** | **473 (18%)** | **793 (29%)** |

- **The model wrote at 41 to 43 tokens a second in these turns,** and at 37 to 48 in the other seven. So nothing else
  was slowing it down. 16 of the 133 answers had 1,000 tokens or more and took 683 s, almost half of the model's time.
  The log doesn't say how much of an answer is reasoning.
- **Brett begins a task with the last one's history.** The harness summarizes at about 47,000 tokens. The 9:27 turn
  began at 42,841, from four earlier turns, and spent its first 2 min 38 s almost wholly on a summary. The 10:31 turn
  began at 36,359. A new session begins at 11,167 to 15,187. Every other role had `session_policy: thread`, one session
  for each thread. Brett had none, so one session served the whole channel.
- **A test run was killed by the tool's own limit and started again.** The shell tool ends a command after 120 s unless
  `timeout_ms` says otherwise. In the 10:31 turn one folder's tests were cut off that way, then run again in one process:
  287 s, 1,537 passed. In the next turn the same tests took 67 s on 20 workers. Another command of
  that turn also ended at 120 s; which one isn't logged.
- **A cut costs more than its turn.** The harness starts the message again without the history. After the 10:31 turn the
  new one ran the same three folders again, 2 min 8 s of tests.
- **The prompt now asks for `timeout_ms` 300000 and `-n 3`,** squad-ops's own figure where memory is limited. How long that
  folder takes with three workers wasn't measured.

## The same day, 12:29 and 1:21 pm

| Began | Lasted | What happened |
|---|---|---|
| 12:29:32 pm | 9:33 | It began at 31,476 tokens, from the 10:46 turn in the same thread. A summary came at 12:33:45 and took 182 s. The next answer had 5,889 tokens and no tool call, and ended the turn. The last two steps were left, the pull request's description and the report |
| 1:21:17 pm | 0:30 | The same session. Three answers of 383, 586 and 244 tokens, none with a tool call. The harness's reply reminder came after the first and the second |

- **A session per thread isn't enough.** The steps of a task share a thread. The 10:31 and 12:29 turns both began with
  history of their own thread. So Brett's session now also ends after each turn (`max_turns_per_session: 1`). Every other
  role's ends after 6 to 12.
- **What that would have saved, estimated:** three of the five summaries since the evening of the 29th, if each turn had
  begun at 13,000 tokens and then grown as it did. The other two came in turns that filled the window by themselves.
- **Rehearsed on the Mac,** with the Spark's `buzz-acp`, a closed throwaway relay in Docker and a stand-in for the agent:
  three messages in one thread. With no limit all three went to one session, each with only the new message. With `1`
  each got a session of its own, and its prompt had the thread's earlier messages too.
- **An objection can get a session moving again, but isn't sure to.** The to-do list's objection comes by the same route
  as the reply reminder. At 2:12 pm the same session again gave two answers without a tool call. After the second
  reminder it did the work and pushed it. Why the model wrote no tool call isn't known: its text wasn't logged. From
  this change on it is.

## What an ended session leaves behind

`buzz-acp` forgets a session that has ended. `buzz-agent` keeps it, with its history and its `buzz-dev-mcp`, until the
worker itself ends (`lib.rs`, `session/new`; no method closes a session). The outside review of this change found it.
Live, Mother had 3 sessions from 2026-12-28 to 12-30 and 3 `buzz-dev-mcp`, 22 MB.

So Brett's worker now ends after ten idle minutes (`idle_pool_sleep_s: 600`), as those of three other roles do after two
hours. Measured in Docker on the Mac: the Spark's own `buzz-acp`, `buzz-agent` and `buzz-dev-mcp`, checked against its
build record, a throwaway relay, a scripted model with one shell command per turn, and Brett's session settings.

| One session per message | `buzz-agent` | `buzz-dev-mcp` | Memory of both |
|---|---|---|---|
| Without the idle limit, after 1, 5 and 10 messages | 1 | 1, 5, 10 | 15, 26, 41 MB |
| With 600 s, after 1, 5 and 10 messages | 1 | 1, 5, 10 | 16, 27, 41 MB |
| 560 s idle | 1 | 10 | 33 MB |
| 650 s idle | 0 | 0 | 0 |
| Second and third round: 10 messages, then 650 s idle | 1, then 0 | 10, then 0 | 41 MB, then 0 |
| One more message | 1 | 1 | 15 MB |

- **The bound is a stretch of work without a ten-minute pause,** not a number of sessions. On the Spark a `buzz-dev-mcp`
  has been seen at 7 to 16 MB. Fifty messages in one stretch would come to less than 1 GB of the role's 4 GB.
- **A job started with `setsid` outlives the worker.** One started with `nohup` alone already ends with its shell command.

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
