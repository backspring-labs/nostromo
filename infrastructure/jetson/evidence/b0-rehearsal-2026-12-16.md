# B0 rehearsal: dropped connection, replay and duplicates — 2026-12-16

The 1.0 Commissioning Plan's §2.2 sets five conditions for B0. This records the first two, measured
on the Mac with `infrastructure/jetson/bin/rehearse-b0.sh`, never against the live relay:

1. **Dropped connection.** A role's relay connection is dropped while events addressed to it are
   published. After the reconnect, every event sent during the disconnection is received.
2. **Duplicate protection.** A replayed event already processed does not start a second turn.

**Later:** [b0-rehearsal-2026-12-20.md](b0-rehearsal-2026-12-20.md) re-runs this on relay 0.3.0
under a stricter verdict. Under that verdict:
- a cancelled prompt for an already-processed event fails;
- condition 2 needs the link's record that the quiet reconnect replayed processed events.

The results below were judged by the earlier verdict.

Conditions 3 to 5 — the health signal, silent-failure detection and the escalation — are separate
work and are not covered here.

## What ran

| Part | What | Where it came from |
|---|---|---|
| Harness | `buzz-acp` and `buzz` at `cc28660c6117`, the crew's build | Copied from `nostromo@spark:/opt/nostromo/runtime/bin`; sha256 checked against the Spark's `buzz-build.sha256` (`buzz-acp` 791003031caa…, `buzz` c145160e5249…) |
| Relay | `ghcr.io/block/buzz@sha256:0e44ea5488b9…` (`fccc07ebe343`), the Jetson's pin | `buzz/upstream.lock`; closed mode as on the Jetson: auth token and relay membership required |
| Store | Postgres and Redis at the pins in `compose.nostromo.yml`, fresh and empty | No production data |
| Agent | `rehearsal/b0/stub_agent.py` in place of a model | Logs each prompt's framed `Event ID:` lines and each `session/cancel`, then ends the turn at once. Nothing is spent |
| Link | `rehearsal/b0/link_proxy.py`, a TCP proxy that is the harness's only route to the relay | Signals cut it (`drop`: reset every socket; `blackhole`: swallow bytes silently) and restore it, with the relay and the harness both up |
| Keys | Relay, owner and agent keys generated for the run by `buzz-admin generate-key` | Held in the run's temporary directory and deleted with it. No crew or owner key is used |

Harness flags are the launcher's for a metered role, less the persona and prompts a stub does not
read: one worker, `--session-policy thread`, `--max-turns-per-session 12`, `--respond-to allowlist`
with the synthetic owner, the default `--context-message-limit` of 12.

**Each run:** one baseline mention and its turn; the link cut; five events published to the agent
(three channel mentions, two replies in the baseline's thread); the link restored; then the link cut
and restored again with nothing new sent, and 20 s of quiet. `rehearsal/b0/verdict.py` judges the
stub's log.

## Results

Times are Eastern. All four combinations of cut and mid-turn handling were run once, then drop/steer
again at 20:41 with the final script fetching the binaries from the Spark itself: PASS and PASS,
with no steer this time. An earlier drop/steer run, before the stub logged cancels, is the one the
first note below describes.

| Cut | Handling | Cut → reconnected | Reconnected → last gap event delivered | Condition 1 | Condition 2 |
|---|---|---|---|---|---|
| drop | steer (Ripley, Parker, Dallas, Ash) | 20:33:29 → 20:33:36, 7 s (backoff, link refused until restored) | 2.9 s | **PASS** — 5 of 5, each once | **PASS** — no event in two completed turns; no turn after the quiet reconnect |
| drop | queue (Mother, Brett) | 20:34:45 → 20:34:51, 6 s | 2.9 s | **PASS** | **PASS** |
| blackhole | steer | 20:35:48 → 20:36:40, **52 s** (found by the harness's own ping: 30 s interval, 10 s pong timeout) | **32 s** (see below) | **PASS** | **PASS** |
| blackhole | queue | 20:38:03 → 20:38:55, **52 s** | **32 s** | **PASS** | **PASS** |

On the quiet reconnect of every run the harness replayed the channel and logged `dropping duplicate
event` once for each event it had already handled, and started no turn.

## What the runs show beyond pass and fail

- **Steer re-sends a cancelled turn's event.** In the drop/steer run the replay delivered the newest
  thread reply first. When the older reply in the same thread arrived 3 ms later, steer
  cancelled that turn (`session/cancel`, logged by the stub) and re-sent both events together. The
  first event therefore appears in two prompts, but in only one completed turn. This is steer's
  design, not a replay duplicate, and the verdict reports it under `steered` rather than failing
  condition 2. A first draft of the verdict counted prompts and failed on it; the cancel record is
  what tells the two apart.
- **Replay order is newest first,** as block/buzz #8653 describes. All five events still arrived.
- **A silent drop costs about a minute and a half,** in both blackhole runs alike. The harness
  needed 52 s to notice (its ping every 30 s, then a 10 s pong timeout). After the reconnect, the
  first replayed event waited 20 s for dispatch, behind a NIP-11 refresh that timed out
  (`failed to refresh relay NIP-11 identity`); that first turn then took 10 s to be recorded as
  finished, where every other turn took half a second. Both look like HTTP requests sent on pooled
  connections the blackhole had swallowed. The NIP-11 one is in the log; the 10 s one is inferred,
  not confirmed. Whether a real network loss leaves pooled connections in that state depends on the
  network: the rehearsal's blackhole keeps them dead. None of this touches conditions 1 and 2, but
  it bears on the bound condition 4 sets.

## What this does not show

- **A drop in the middle of a replay,** the case #8653 fixed. The replay completes within
  milliseconds of the resubscribe, so cutting inside it can't be timed from outside the harness.
  These runs show the ordinary case, not that one.
- **A relay restart (close 1012),** which #8653 also changed. Only the link was cut.
- **The live relay, a real model, or a real role.** The harness is the crew's binary; the relay
  is the Jetson's pinned image, fresh; the agent is a stub.
- **Repeatability.** Drop/steer ran three times. The first, before the stub logged cancels, can't be
  judged by the final verdict: without the cancel record its steered turn looks like a duplicate.
  The other two passed. The other combinations ran once.

## Rehearsal departures from the Jetson's configuration

- **No object storage.** The MinIO images pinned in `compose.nostromo.yml`
  (`quay.io/minio/minio@sha256:14cea493…`, `quay.io/minio/mc@sha256:a7fe349e…`) no longer pull:
  quay.io answers 401 for both the digests and their tags. The relay starts without them. Media
  isn't part of B0. **This also means a fresh install or a reinstall of the Jetson's stack could
  not pull them today**. The running Jetson presumably still has them in its image cache; that wasn't checked.
- **`BUZZ_GIT_CONFORMANCE_PROBE=false`.** The probe writes to object storage and the relay
  refuses to start when it fails. Git isn't part of B0.
- **Host `relay:3000`** instead of `nostromo.backspring.xyz`, over `ws://` on internal Docker
  networks only.

## Reproduce

```bash
infrastructure/jetson/bin/rehearse-b0.sh                                 # drop, steer
infrastructure/jetson/bin/rehearse-b0.sh --cut blackhole --handling queue --keep /tmp/b0-run
```

Needs Docker, and `ssh nostromo@spark` for the binaries (or `--bin DIR` holding copies with the
Spark's `buzz-build.sha256`). A run takes one to three minutes. Exit status 0 means both conditions
passed.
