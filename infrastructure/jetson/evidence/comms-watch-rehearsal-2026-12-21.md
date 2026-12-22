# comms-watch's seeded-failure rehearsal: 2026-12-21

B0 conditions 3–5, the design's build step 2 (`docs/specs/b0-health-signal.md` §4). comms-watch's
own code judges a real crew harness against a real relay, and each failure is seeded in turn:
- the harness is stuck, so not consuming;
- the harness is deaf, so not receiving;
- the harness is frozen, so unreachable.

Each must be detected within its bound, posted, read back, and recovered. **Nothing live was touched:**
no Jetson, crew unit, crew key or owner key.

- **The script:** `infrastructure/jetson/bin/rehearse-comms-watch.sh`, run as
  `caffeinate -s -i rehearse-comms-watch.sh --bin <copied binaries> --keep <dir>`.
- **comms-watch:** `infrastructure/spark/bin/comms-watch` as merged to `main` in #82, #85 and #86
  (`51c8688`). The run was made from this branch rebased onto that commit (`18293d6`), with
  `infrastructure/spark` identical to `main`'s. The rehearsal calls its pure core:
  - `tick_state()`, with state persisted between ticks by `load()` and `save()`;
  - `deliver()`, for the outbox.

  They're called through one adapter, `infrastructure/jetson/rehearsal/comms/judge.py`.
- **The relay query:** the real `infrastructure/jetson/bin/nostromo-relay-mentions` from the same head,
  one row per mention, run with `NOSTROMO_RELAY_PG_CONTAINER` pointed at the throwaway Postgres.
- **Times** are Eastern, from the Docker VM's clock (see "One clock").

## What ran

| Part | What |
|---|---|
| Relay | `ghcr.io/block/buzz@sha256:84f34c5b8011…` (`75d38b6c`, relay 0.3.0), fresh and closed; Postgres and Redis at their pins |
| Harness | `buzz-acp` and `buzz` at `cc28660c61`, copied from `nostromo@spark`, checksums matching its `buzz-build.sha256`. `RUST_LOG=warn,buzz_acp=debug`, `--idle-timeout 900`, `--max-turn-duration 1800`, `--multiple-event-handling queue`, answering the synthetic owner only. Not the container's first process (`--init`) |
| Agent | `rehearsal/b0/stub_agent.py`, which answers each prompt at once |
| Link | `rehearsal/b0/link_proxy.py` with `LINK_FILTER=1`. SIGTTIN deafens it: the relay's EVENT messages to the harness are swallowed; pings, pongs, AUTH, OK and EOSE pass. SIGTTOU restores hearing |
| Identities | relay, owner, agent and poster keys, generated for the run and deleted with it |
| Posting | comms-watch's outbox, delivered by `deliver()` through `buzz messages send` as the synthetic poster, mentioning the synthetic owner, then read back from the channel as the owner. **ntfy is not exercised:** a push would go only to a local file, and would fail the run; there were none |

**The rehearsal's bounds:** unreachable 45 s, not_receiving 20 s, not_consuming 30 s. The live
defaults are 180 s, 180 s and 900 s. The unreachable bound has to exceed the harness's 30 s ping
interval, or a healthy harness would read unreachable between pings. comms-watch's 30 s
`CLOCK_SLACK` and 600 s `CREDIT_LIFE` are unchanged.

**Each tick** reads the relay rows first, then the harness log, as the service does. Only the log lines
after the saved cursor are fed in.

## How a seed passes

Changed after the review of #83 at `244452b`, which found that a seed could pass when it shouldn't:
- **Only the stub is stopped.** The helper signals nothing unless it finds exactly one stub, by its
  arguments, and exactly one harness, and it checks that the harness wasn't stopped. The harness must
  then send at least one relay ping before the stub is continued.
- **Exactly one failure and one recovery.** Every post on every tick is kept in a ledger, with its phase.
  Any other post, in any phase, fails the run. Every event id must be distinct and read back as the
  owner. At the end, the poster's messages in the channel must be exactly the ledger's.
- **In time.** The deadline is checked before the state is accepted. Detection is timed from the seed,
  and recovery from removing the fault, both until the notification has been delivered, all on the
  Docker VM's clock.

## Results: the run of 19:07:38–19:11:06 ET

| Seed | Seeded | Detected and posted | After, of its limit | State and evidence | Recovered and posted | After, of its limit | Posts, each read back as the owner |
|---|---|---|---|---|---|---|---|
| baseline | 19:07:49 | — | — | `healthy` at every tick for 60 s; 0 mentions outstanding, 0 admissions unmatched, no work outstanding | — | — | none |
| degraded, healthy role | 19:08:50 | — | — | `degraded`: "the relay can't be read" for one tick; no incident opened; `healthy` on the next | — | — | none |
| not_consuming | 19:08:52 | 19:09:24 | 32.1 s of 50 s | "work outstanding since 19:08:52 with no progress since 19:08:52". States seen: `healthy`, `not_consuming` | 19:09:28 | 2.9 s of 120 s | one failure, one recovery |
| degraded, open incident | 19:09:26 | — | — | `degraded` for one tick, after the stub had answered; the `not_consuming` incident stayed open | — | — | none |
| not_receiving | 19:09:29 | 19:09:51 | 21.6 s of 35 s | "1 mention(s) held by the relay and not admitted; the oldest … received 19:09:29". States seen: `healthy`, `not_receiving` | 19:09:57 | 5.4 s of 120 s | one failure, one recovery |
| unreachable | 19:09:57 | 19:10:29 | 31.7 s of 60 s | "no relay ping for 45 s, since 19:09:43". States seen: `healthy`, `unreachable` | 19:10:30 | 0.8 s of 120 s | one failure, one recovery |
| not_receiving, within the slack | 19:10:36 | 19:10:58 | 21.7 s of 35 s | "1 mention(s) held by the relay and not admitted; the oldest … received 19:10:36". States seen: `healthy`, `not_receiving` | 19:11:04 | 5.4 s of 120 s | one failure, one recovery |

**While the stub was stopped,** 32.9 s, the harness kept running: it sent one relay ping, at 19:09:13. The helper
found one stub and one harness: `{"signal": "CONT", "stub": [22], "harness": [7]}`.

**At the end:** `healthy`, with 0 mentions outstanding, 0 admissions unmatched, 0 undelivered in the
outbox, and 0 pushes. Across 71 ticks there were 8 posts, 4 failures and 4 recoveries, with 8 distinct
event ids, and they were the poster's only messages in the channel. The clock skew, Mac minus Docker VM,
was 0 s at the start and 0 s at the end. The Mac's power log shows no sleep or wake during the run.

**The posts, as delivered** (`judge.log`):

> [comms-watch, automated] agent is not consuming messages: work outstanding since 2026-12-21
> 19:08:52 ET with no progress since 2026-12-21 19:08:52 ET. Since 2026-12-21 19:09:23 ET. systemd
> is not the signal; this is from its journal and the relay.
>
> [comms-watch, automated] agent has recovered (not_consuming since 2026-12-21 19:09:23 ET; healthy
> at 2026-12-21 19:09:27 ET).
>
> [comms-watch, automated] agent is not receiving events: 1 mention(s) held by the relay and not
> admitted; the oldest, in channel 160fe1ec-9386-499d-b404-eef4e129decf, received 2026-12-21
> 19:09:29 ET. Since 2026-12-21 19:09:50 ET. systemd is not the signal; this is from its journal and
> the relay.
>
> [comms-watch, automated] agent is unreachable: no relay ping for 45 s, since 2026-12-21 19:09:43
> ET. Since 2026-12-21 19:10:29 ET. systemd is not the signal; this is from its journal and the
> relay.

The other four are the recoveries from the last three seeds, and the second not_receiving failure.

## What each seed shows

- **The detection times are each bound, plus the time to cross it and to deliver the post.**
  - **not_consuming (32.1 s):** the 30 s bound runs from when work began, 19:08:52, when the harness
    claimed the agent for the mention. The stub, stopped, never answered.
  - **not_receiving (21.6 s and 21.7 s):** the 20 s bound runs from the relay's `received_at`.
  - **unreachable (31.7 s after the freeze):** the 45 s bound runs from the last ping, at 19:09:43, 14 s
    before the freeze.
- **Recovery came at the first tick after the cause was removed.**
  - **not_consuming:** the stub's `agent_returned` came after SIGCONT.
  - **not_receiving:** after hearing was restored and the link dropped, the harness reconnected and
    replayed the swallowed mention, then admitted and answered it.
  - **unreachable:** the first ping after `docker unpause`.
- **The deafened harness stayed connected.** The link swallowed exactly one event each time, the
  seeded mention, and passed everything else. The state never read `unreachable`. In the first
  deafening, 19:09:28–19:09:51, the harness's 19:09:43 ping went out as usual. The second,
  19:10:32–19:10:58, was shorter than the 30 s between pings, and none fell inside it.
- **Matching is per mention, not per time window,** as the review asked.
  - **Without spacing:** the first not_receiving seed came with no wait after the previous recovery.
  - **Inside the clock slack:** the last seed's mention came 5 s after an answered mention in the same
    channel, well inside the 30 s `CLOCK_SLACK`. That earlier admission was already matched to its
    own mention, so it didn't hide the deafened one: 1 outstanding, detected.
  - **Nothing left unmatched:** at the end, 0 admissions were unmatched.
- **An unreadable relay never yields a recovery.**
  - **During an open incident:** with the stub already answered, so everything else read healthy, the
    tick without the relay read `degraded`. The incident stayed open, and nothing was posted. The
    recovery came only on the next readable tick.
  - **On a healthy role:** the same tick read `degraded`, and posted nothing.

## One clock, and the runs that weren't of record

**One clock.** comms-watch compares log and relay timestamps against its own `now`. In production,
the journal and `now` share the Spark's clock. In the rehearsal, the relay's `received_at` and the
harness's log lines carry the Docker VM's clock. So each tick's `now`, and the seeded and detected
times above, are read from inside Docker. Earlier, the adapter used the Mac's clock, and that went
wrong:
- **The effect:** in run 3 (23:41 ET) the VM fell about 12 s behind the Mac within a minute. Every
  detection was shortened by the skew: 10 s for a 20 s bound, and "no ping for 57 s" after a real
  45 s.
- **The cause:** the Mac's power log shows clamshell sleep at 23:43:35.

**The host sleeping.** The Mac was lid-closed, running in brief "DarkWake" windows.
- **Run 4 (23:56 ET)** slept from 23:57:04 to 00:12:06, in the middle of its 60 s baseline. On waking,
  comms-watch rightly read the harness `unreachable` (no ping for 920 s) and posted it. But that run
  measured the Mac, not the seeds.
- **The changes:**
  - the run of record ran under `caffeinate -s -i`;
  - the script now stops any run with a gap over 30 s between ticks as invalid.

**Earlier runs, superseded:**
- **18:41:11–18:44:41 ET, on `fa3598b`,** before the review of #83. The script then could have passed
  a bad run: its stop signal also went to the harness, it checked only the first post of a tick, and it
  accepted a late state. Checked again by hand, that run was sound. The harness logged throughout,
  one relay ping included, because it was the container's first process, which Linux protects from a
  SIGSTOP sent inside. There were exactly 8 distinct posts, and every time was inside its limit;
- **18:25:50–18:29:20 ET, on `8053162`,** before #85 changed how the state is carried between ticks. It
  passed every check: not_consuming after 33 s, not_receiving after 22 s both times, and unreachable
  after 32 s;
- **the first run of record, 00:15:43–00:19:12 ET, on `9963dff`,** before #82's two re-reviews. It
  passed every check, with the same states in the same order. It detected not_consuming after 33 s,
  not_receiving after 23 s and 22 s, and unreachable after 28 s;
- not evidence: a shakedown at 23:02 ET on 2026-12-20 against #82's pre-review evaluator, of the mechanics only;
- not evidence: run 2 (23:33 ET), whose posting ticks were unreadable: comms-watch's own `posted:` log line reached
  the adapter's stdout ahead of its summary. That is fixed, and a test covers it;
- not evidence: run 3, the clock skew;
- not evidence: run 4, the sleep.

## Checked afterwards, at the live roles' limits

The rehearsal shortens comms-watch's bounds and lengthens the harness's own turn limits. So whether a
seed would also work on a live role was measured separately, on throwaway relays with scratch copies of
the script that ran one seed each. The copies aren't committed. They predate the review's fixes, so in
the first two the stop signal was also sent to the harness. It was the container's first process there
too, which Linux protects, and in the first it went on to restart the agent. Their logs weren't kept,
so that it kept running throughout the second wasn't checked.

| Seed | Limits | Result |
|---|---|---|
| The agent stopped, then a mention | bound 75 s, idle limit 40 s, turn limit 75 s, so the bound is above 60 s, as live | **Never detected, because the harness repaired it.** The mention opened a new session, and the harness gives that request a fixed 60 s. It then restarted the agent, requeued the message and answered it, 65 s after the mention |
| The same | bound 30 s, idle limit 20 s, turn limit 120 s | Detected after 33 s, against 32.1 s in the run of record: 30 s is inside the harness's 60 s |
| The harness's main process stopped (`SIGSTOP`), its limits as Brett's (600 s idle, 900 s turn) | **the live bounds: 180, 180 and 900 s** | **Detected as `unreachable` after 167 s** (18:50:41 to 18:53:28), "no relay ping for 180 s", posted and read back. It recovered 4 s after detection, once `SIGCONT` was sent, with its recovery post |

- **So the `not_consuming` seed proves the detection, not that a live role gets there this way.** At
  the live 900 s bound, a stopped agent is restarted first. An agent that freezes in the middle of a
  turn is a different case, and wasn't seeded.
- **A defect found while reading why (#87, which blocks activation).** The harness logs the end of a
  turn in several ways. comms-watch recognises only `agent_returned agent=N`, a turn that ended `ok`. After one that was cancelled,
  timed out or failed, it still counts the agent as busy. With no later successful turn, the role
  reads `not_consuming` after 15 min: a false alarm. The wordings are from the harness's source at
  `cc28660`, fed to comms-watch's own code. This run's turns all ended `ok`, so it couldn't show it.

## What this does not show

- **ntfy**, against ntfy.sh or at all. The outbox never needed a push, because Buzz took every post.
  `deliver()`'s ordering and push-once behaviour are unit-tested in #82.
- **Buzz refusing a post,** or its effect on the outbox's order.
- **The watch's own blindness incident** (`BLIND_BOUND`, 600 s). The relay was unreadable for one tick
  only.
- **An unreadable journal.** Only the relay read was made to fail.
- **A saved state that can't be read, parsed or saved.** Each tick loaded and saved a sound one. Those
  faults, and #84's correction, are unit-tested in #82 and #85, including with Buzz and ntfy down too.
- **The live bounds,** and the live roles' log volume.
- **More than one role,** or a restart of the harness: a new invocation, which resets the tracker.
- **A paused, disabled or unwatched role.** Those are unit-tested in #82.
- **A real model's turns.** Progress lines (`llm: call completed`, `idle clock reset`) never appeared,
  because the stub calls no model and no tool. So "progress keeps a long turn healthy" is unit-tested
  only.
- **Repeatability of the corrected script.** It ran once. The three runs before it also passed, under the
  looser checks: on `fa3598b`, `8053162` and `9963dff`.

## Reproduce

```bash
caffeinate -s -i infrastructure/jetson/bin/rehearse-comms-watch.sh --keep /tmp/cw-run
```

Needs Docker, and `ssh nostromo@spark` for the binaries, or `--bin DIR` with copies and the Spark's
`buzz-build.sha256`. It takes about 4 minutes. Exit 0 means every check above held.
