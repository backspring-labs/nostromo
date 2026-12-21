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
- **comms-watch:** `infrastructure/spark/bin/comms-watch` at `9963dff` (#82, after its review). The
  rehearsal calls its pure core:
  - `tick_state()`, with state persisted between ticks by `load()` and `save()`;
  - `deliver()`, for the outbox.

  They're called through one adapter, `infrastructure/jetson/rehearsal/comms/judge.py`.
- **Not re-run on `08d6756`.** #82's second review changed ntfy retries, the handling of reads that
  fail or time out, and missing systemd evidence. None of those paths is seeded here: the adapter
  always supplies the unit's start and invocation, and the journal it passes is read by the script.
  The detection, matching and incident code this run exercised is unchanged, and the adapter's own
  tests pass on the new head. A re-run on it has not been done.
- **The relay query:** the real `infrastructure/jetson/bin/nostromo-relay-mentions` from the same head,
  one row per mention, run with `NOSTROMO_RELAY_PG_CONTAINER` pointed at the throwaway Postgres.
- **Times** are Eastern, from the Docker VM's clock (see "One clock").

## What ran

| Part | What |
|---|---|
| Relay | `ghcr.io/block/buzz@sha256:84f34c5b8011…` (`75d38b6c`, relay 0.3.0), fresh and closed; Postgres and Redis at their pins |
| Harness | `buzz-acp` and `buzz` at `cc28660c61`, copied from `nostromo@spark`, checksums matching its `buzz-build.sha256`. `RUST_LOG=warn,buzz_acp=debug`, `--idle-timeout 900`, `--max-turn-duration 1800`, `--multiple-event-handling queue`, answering the synthetic owner only |
| Agent | `rehearsal/b0/stub_agent.py`, which answers each prompt at once |
| Link | `rehearsal/b0/link_proxy.py` with `LINK_FILTER=1`. SIGTTIN deafens it: the relay's EVENT messages to the harness are swallowed; pings, pongs, AUTH, OK and EOSE pass. SIGTTOU restores hearing |
| Identities | relay, owner, agent and poster keys, generated for the run and deleted with it |
| Posting | comms-watch's outbox, delivered by `deliver()` through `buzz messages send` as the synthetic poster, mentioning the synthetic owner, then read back from the channel as the owner. **ntfy is not exercised:** a push would go only to a local file, and none was needed |

**The rehearsal's bounds:** unreachable 45 s, not_receiving 20 s, not_consuming 30 s. The live
defaults are 180 s, 180 s and 900 s. The unreachable bound has to exceed the harness's 30 s ping
interval, or a healthy harness would read unreachable between pings. comms-watch's 30 s
`CLOCK_SLACK` and 600 s `CREDIT_LIFE` are unchanged.

**Each tick** reads the relay rows first, then the harness log, as the service does. Only the log lines
after the saved cursor are fed in.

## Results: the run of 00:15:43–00:19:12 ET

| Seed | Seeded | Detected | After | State and evidence | Posted, read back as the owner | Recovered | Recovery post |
|---|---|---|---|---|---|---|---|
| baseline | 00:15:54 | — | — | `healthy` at every tick for 60 s. At the end, 0 mentions outstanding, 0 admissions unmatched, no work outstanding, 0 posts | — | — | — |
| degraded, healthy role | 00:16:56 | 00:16:56 | — | `degraded`: "the relay can't be read" (one tick with `relay=None`); no incident opened | nothing posted | `healthy` on the next tick | nothing posted |
| not_consuming | 00:16:58 | 00:17:31 | 33 s | "work outstanding since 00:16:58 with no progress since 00:16:58" | yes | 00:17:36 | yes |
| degraded, open incident | 00:17:35 | 00:17:35 | — | `degraded`, after the stub had answered: one tick with `relay=None`. The `not_consuming` incident stayed open | **no recovery posted** | — | — |
| not_receiving | 00:17:38 | 00:18:01 | 23 s | "1 mention(s) held by the relay and not admitted; the oldest … received 00:17:38". States seen: `healthy`, `not_receiving`; **never `unreachable`** | yes | 00:18:07 | yes |
| unreachable | 00:18:07 | 00:18:35 | 28 s | "no relay ping for 45 s, since 00:17:49" | yes | 00:18:36 | yes |
| not_receiving, within the slack | 00:18:42 | 00:19:04 | 22 s | 1 mention held, received 00:18:42, 5 s after an answered mention in the same channel | yes | 00:19:11 | yes |

**At the end:** `healthy`, with 0 mentions outstanding, 0 admissions unmatched, nothing undelivered in
the outbox, and 0 pushes. The clock skew, Mac minus Docker VM, was 0 s at the start and 0 s at the end.
The Mac's power log shows no sleep or wake between 00:15 and 00:19.

**The posts, as delivered** (`judge.log`):

> [comms-watch, automated] agent is not consuming messages: work outstanding since 2026-12-21
> 00:16:58 ET with no progress since 2026-12-21 00:16:58 ET. Since 2026-12-21 00:17:30 ET. systemd is
> not the signal; this is from its journal and the relay.
>
> [comms-watch, automated] agent has recovered (not_consuming since 2026-12-21 00:17:30 ET; healthy at
> 2026-12-21 00:17:36 ET).
>
> [comms-watch, automated] agent is not receiving events: 1 mention(s) held by the relay and not
> admitted; the oldest, in channel 65eed138-…, received 2026-12-21 00:17:38 ET. Since 2026-12-21
> 00:18:00 ET. …
>
> [comms-watch, automated] agent is unreachable: no relay ping for 45 s, since 2026-12-21 00:17:49 ET.
> Since 2026-12-21 00:18:34 ET. …

Each failure was posted once and each recovery once: 8 posts in all, 4 failures and 4 recoveries.
Every one was read back from the channel by event id, authored by the poster.

## What each seed shows

- **The detection times are each bound plus the time to cross it.**
  - **not_consuming (33 s):** the 30 s bound runs from when work began, 00:16:58, when the harness
    claimed the agent for the mention. The stub, stopped, never answered.
  - **not_receiving (23 s, 22 s):** the 20 s bound runs from the relay's `received_at`. The 2–3 s
    over it is the 2 s tick.
  - **unreachable (28 s after the freeze):** the 45 s bound runs from the last ping, at 00:17:49, 18 s
    before the freeze.
- **Recovery came at the first tick after the cause was removed.**
  - **not_consuming:** the stub's `agent_returned` came after SIGCONT.
  - **not_receiving:** after hearing was restored and the link dropped, the harness reconnected and
    replayed the swallowed mention, then admitted and answered it (3 s).
  - **unreachable:** the first ping after `docker unpause`.
- **The deafened harness stayed connected.** The link swallowed exactly one event each time, the
  seeded mention, and passed everything else. Pings continued, and the state never read
  `unreachable`.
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

**Earlier runs, superseded and not evidence:**
- a shakedown at 23:02 ET against #82's pre-review evaluator, of the mechanics only;
- run 2 (23:33 ET), whose posting ticks were unreadable: comms-watch's own `posted:` log line reached
  the adapter's stdout ahead of its summary. That is fixed, and a test covers it;
- run 3, the clock skew;
- run 4, the sleep.

## What this does not show

- **ntfy**, against ntfy.sh or at all. The outbox never needed a push, because Buzz took every post.
  `deliver()`'s ordering and push-once behaviour are unit-tested in #82.
- **Buzz refusing a post,** or its effect on the outbox's order.
- **The watch's own blindness incident** (`BLIND_BOUND`, 600 s). The relay was unreadable for one tick
  only.
- **An unreadable journal.** Only the relay read was made to fail.
- **The live bounds,** and the live roles' log volume.
- **More than one role,** or a restart of the harness: a new invocation, which resets the tracker.
- **A paused, disabled or unwatched role.** Those are unit-tested in #82.
- **A real model's turns.** Progress lines (`llm: call completed`, `idle clock reset`) never appeared,
  because the stub calls no model and no tool. So "progress keeps a long turn healthy" is unit-tested
  only.
- **The stop seed matched 2 processes.** `signal_proc.py` found two command lines containing
  `stub_agent.py` in the harness container. Whether buzz-acp keeps two stub processes, or a wrapper
  carries the name, wasn't investigated. Detection and recovery weren't affected.
- **Repeatability.** The run of record ran once.

## Reproduce

```bash
caffeinate -s -i infrastructure/jetson/bin/rehearse-comms-watch.sh --keep /tmp/cw-run
```

Needs Docker, and `ssh nostromo@spark` for the binaries, or `--bin DIR` with copies and the Spark's
`buzz-build.sha256`. It takes about 4 minutes. Exit 0 means every check above held.
