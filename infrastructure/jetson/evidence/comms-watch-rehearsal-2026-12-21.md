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
- **comms-watch:** `infrastructure/spark/bin/comms-watch` as merged to `main` in #82 and #85
  (`fa3598b`). The run was made from this branch rebased onto that commit (`e994676`), with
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

## Results: the run of 18:41:11–18:44:41 ET

| Seed | Seeded | Detected | After | State and evidence | Posted, read back as the owner | Recovered | Recovery post |
|---|---|---|---|---|---|---|---|
| baseline | 18:41:22 | — | — | `healthy` at every tick for 60 s. At the end, 0 mentions outstanding, 0 admissions unmatched, no work outstanding, 0 posts | — | — | — |
| degraded, healthy role | 18:42:23 | 18:42:23 | — | `degraded`: "the relay can't be read" (one tick with `relay=None`); no incident opened | nothing posted | `healthy` on the next tick | nothing posted |
| not_consuming | 18:42:24 | 18:42:57 | 33 s | "work outstanding since 18:42:24 with no progress since 18:42:24" | yes | 18:43:03 | yes |
| degraded, open incident | 18:43:02 | 18:43:02 | — | `degraded`, after the stub had answered: one tick with `relay=None`. The `not_consuming` incident stayed open | **no recovery posted** | — | — |
| not_receiving | 18:43:05 | 18:43:27 | 22 s | "1 mention(s) held by the relay and not admitted; the oldest … received 18:43:05". States seen: `healthy`, `not_receiving`; **never `unreachable`** | yes | 18:43:34 | yes |
| unreachable | 18:43:34 | 18:44:04 | 30 s | "no relay ping for 47 s, since 18:43:16" | yes | 18:44:06 | yes |
| not_receiving, within the slack | 18:44:11 | 18:44:33 | 22 s | 1 mention held, received 18:44:11, 5 s after an answered mention in the same channel | yes | 18:44:39 | yes |

**At the end:** `healthy`, with 0 mentions outstanding, 0 admissions unmatched, nothing undelivered in
the outbox, and 0 pushes. The clock skew, Mac minus Docker VM, was 0 s at the start and 0 s at the end.
The Mac's power log shows no sleep or wake between 18:41 and 18:45.

**The posts, as delivered** (`judge.log`):

> [comms-watch, automated] agent is not consuming messages: work outstanding since 2026-12-21
> 18:42:24 ET with no progress since 2026-12-21 18:42:24 ET. Since 2026-12-21 18:42:56 ET. systemd is
> not the signal; this is from its journal and the relay.
>
> [comms-watch, automated] agent has recovered (not_consuming since 2026-12-21 18:42:56 ET; healthy at
> 2026-12-21 18:43:03 ET).
>
> [comms-watch, automated] agent is not receiving events: 1 mention(s) held by the relay and not
> admitted; the oldest, in channel 47c52697-…, received 2026-12-21 18:43:05 ET. Since 2026-12-21
> 18:43:27 ET. …
>
> [comms-watch, automated] agent is unreachable: no relay ping for 47 s, since 2026-12-21 18:43:16 ET.
> Since 2026-12-21 18:44:04 ET. …

Each failure was posted once and each recovery once: 8 posts in all, 4 failures and 4 recoveries.
Every one was read back from the channel by event id, authored by the poster.

## What each seed shows

- **The detection times are each bound plus the time to cross it.**
  - **not_consuming (33 s):** the 30 s bound runs from when work began, 18:42:24, when the harness
    claimed the agent for the mention. The stub, stopped, never answered.
  - **not_receiving (22 s, both times):** the 20 s bound runs from the relay's `received_at`. The 2 s
    over it is the tick.
  - **unreachable (30 s after the freeze):** the 45 s bound runs from the last ping, at 18:43:16, 18 s
    before the freeze.
- **Recovery came at the first tick after the cause was removed.**
  - **not_consuming:** the stub's `agent_returned` came after SIGCONT.
  - **not_receiving:** after hearing was restored and the link dropped, the harness reconnected and
    replayed the swallowed mention, then admitted and answered it (3 s).
  - **unreachable:** the first ping after `docker unpause`.
- **The deafened harness stayed connected.** The link swallowed exactly one event each time, the
  seeded mention, and passed everything else. The state never read `unreachable`. In the first
  deafening the harness's 18:43:16 ping went out as usual. The second lasted 27 s, less than the 30 s
  between pings, and none fell inside it.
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
the script that ran one seed each. The copies aren't committed.

| Seed | Limits | Result |
|---|---|---|
| The agent stopped, then a mention | bound 75 s, idle limit 40 s, turn limit 75 s, so the bound is above 60 s, as live | **Never detected, because the harness repaired it.** The mention opened a new session, and the harness gives that request a fixed 60 s. It then restarted the agent, requeued the message and answered it, 65 s after the mention |
| The same | bound 30 s, idle limit 20 s, turn limit 120 s | Detected after 33 s, as in the run of record: 30 s is inside the harness's 60 s |
| The harness's main process stopped (`SIGSTOP`), its limits as Brett's (600 s idle, 900 s turn) | **the live bounds: 180, 180 and 900 s** | **Detected as `unreachable` after 167 s** (18:50:41 to 18:53:28), "no relay ping for 180 s", posted and read back. It recovered 4 s after detection, once `SIGCONT` was sent, with its recovery post |

- **So the `not_consuming` seed proves the detection, not that a live role gets there this way.** At
  the live 900 s bound, a stopped agent is restarted first. An agent that freezes in the middle of a
  turn is a different case, and wasn't seeded.
- **A defect found while reading why.** The harness logs the end of a turn in several ways. comms-watch
  recognises only `agent_returned agent=N`, a turn that ended `ok`. After one that was cancelled,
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
- **The stop seed matched 2 processes.** `signal_proc.py` found two command lines containing
  `stub_agent.py` in the harness container. Whether buzz-acp keeps two stub processes, or a wrapper
  carries the name, wasn't investigated. Detection and recovery weren't affected.
- **Repeatability, beyond three passing runs:** this one, and the superseded ones on `8053162` and
  `9963dff`. On the code now on `main` it ran once.

## Reproduce

```bash
caffeinate -s -i infrastructure/jetson/bin/rehearse-comms-watch.sh --keep /tmp/cw-run
```

Needs Docker, and `ssh nostromo@spark` for the binaries, or `--bin DIR` with copies and the Spark's
`buzz-build.sha256`. It takes about 4 minutes. Exit 0 means every check above held.
