# B0 rehearsal on relay 0.3.0, with replay evidence: 2026-12-20

This re-runs [the 2026-12-16 rehearsal](b0-rehearsal-2026-12-16.md) after PR #68's review of
2026-12-20, against the relay the Jetson now runs. Conditions 1 and 2 of the plan's §2.2 only.
Conditions 3 to 5 are separate work. Nothing live was touched: no Jetson, crew unit, crew key or owner
key.

**What changed since 2026-12-16:**

- **The relay:** `ghcr.io/block/buzz@sha256:84f34c5b8011…` (`75d38b6c2d5f`, relay 0.3.0), the pin in
  `buzz/upstream.lock` since the 2026-12-20 upgrade. It was `fccc07ebe343` (0.2.1).
- **A cancelled duplicate no longer escapes.** The old verdict counted only completed turns, so this
  sequence passed both conditions: A completes; gap event B completes; another prompt for B starts
  and is cancelled; C completes. Now any prompt for an already-processed event fails conditions 1 and 2,
  whether it completes or is cancelled. A steer re-dispatch still passes. In that case the cancelled
  prompt's events were never processed: they are re-sent with the newer event, and that prompt
  completes.
- **Condition 2 needs positive evidence that the replay happened.** Before, a quiet reconnect that
  re-authenticated and then started no turn passed, even if the replay subscription was broken.
  - **Why the evidence comes from the link:** the harness logs
    `dropping duplicate event for channel <id>` without naming the event
    (`crates/buzz-acp/src/relay.rs:2454` at `cc28660`). So the link now also records what it
    forwards: every Nostr `EVENT` the relay sends the harness, read from the WebSocket stream
    (`rehearsal/b0/wire_tap.py`).
  - **The rule:** condition 2 passes only if both hold after the quiet reconnect:
    - the link saw the relay re-send at least one event the agent had already processed;
    - the harness logged at least as many duplicate drops as the link saw such frames.

    Otherwise it is **INCONCLUSIVE**, and the script exits 2. A run that also fails a check is a
    FAIL, exit 1.
- **Regression tests** in `tests/test_b0_rehearsal.py` cover both. The reviewer's cancelled-duplicate
  sequence, and a quiet reconnect with no replay seen, both pass under the old verdict. They fail and
  are inconclusive, respectively, under the new one (checked side by side).

## What ran

The same setup as on 2026-12-16, apart from the relay:

- **Harness:** `buzz-acp` and `buzz` at `cc28660c61`, copied from `nostromo@spark`, with checksums
  matching the Spark's `buzz-build.sha256`.
- **Relay:** fresh and closed (auth token and membership required).
- **Agent:** the stub agent.
- **Keys:** generated for the run.
- **Each run:**
  1. one baseline mention;
  2. the link cut, and five events published: three in the channel, two in the baseline's thread;
  3. the link restored;
  4. the link cut and restored again, with nothing new sent;
  5. 20 s of quiet.

## Results

Times are Eastern, 2026-12-20. Each combination ran once, with the scripts and verdict in the same
commit as this file.

| Cut | Handling | Cut → reconnected | Reconnected → last gap event's turn | Condition 1 | Condition 2 | Replay seen on the quiet reconnect |
|---|---|---|---|---|---|---|
| drop | steer | 19:58:35 → 19:58:42, 7 s | 3.0 s | **PASS** | **PASS** | 5 processed events re-sent, 5 duplicate drops, no turn |
| drop | queue | 19:59:39 → 19:59:46, 7 s | 3.0 s | **PASS** | **PASS** | 5 re-sent, 5 dropped, no turn |
| blackhole | steer | 20:00:46 → 20:01:37, **51 s** | **32.6 s** | **PASS** | **PASS** | 5 re-sent, 5 dropped, no turn |
| blackhole | queue | 20:03:04 → 20:03:54, **50 s** | **32.5 s** | **PASS** | **PASS** | 5 re-sent, 5 dropped, no turn |

**In every run:**
- **Condition 1:** each of the five gap events was processed exactly once. None reached the agent
  while the link was down, and no prompt carried an already-processed event.
- **The first restore:**
  - the link saw all five gap events delivered;
  - the harness logged one duplicate drop, for the baseline re-sent alongside them.
- **The quiet reconnect:**
  - the relay re-sent the five gap events, each already processed;
  - the harness logged five duplicate drops;
  - no prompt followed.

  The baseline was not re-sent. It is older than the harness's resume point after the first restore.
- **No compression:** no connection negotiated `permessage-deflate`, so the link read the frames as
  sent.

**Drop/steer** steered once. The replay delivered a thread reply, and the older reply in the same thread
arrived just after. Steer cancelled the first turn and re-sent both events together. As on
2026-12-16, the cancelled event is reported under `steered`, not as a duplicate. It had not been
processed when it was re-sent.

**Compared with relay 0.2.1** (2026-12-16), the behavior is the same: the reconnect times, the 3 s
replay after a drop, and the silent-drop cost. That cost is about 50 s for the harness's ping to notice,
then about 32 s before the last gap event's turn. Relay 0.3.0 changes neither condition.

## What this does not show

The same limits as 2026-12-16:
- **Not covered:**
  - a drop in the middle of a replay;
  - a relay restart (close 1012);
  - the live relay, a real model or a real role.
- **Each combination ran once.**
- **The replay evidence is for the quiet reconnect,** as the review asked. On the first restore the
  gap events are new to the harness, so what happened there is shown by condition 1.

## Reproduce

```bash
infrastructure/jetson/bin/rehearse-b0.sh --cut drop --handling steer --keep /tmp/b0-run
```

Exit status: 0 both pass, 1 a condition failed, 2 condition 2 inconclusive. `--keep` also keeps
`wire.jsonl`, the link's record of what the relay sent.
