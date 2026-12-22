# Relay upgrade to 0.3.0 on the Jetson, 2026-12-20

- **The owner's approval:** "merge 72 and run the relay upgrade", given in the owner's own session.
  It followed the owner's re-review approving PR #72 at `cfb1e6b`, and their direction to run the
  documented `upgrade.sh` procedure from merged `main`.
- **Run by:** the owner's Claude Code session, from the Mac.
- **The procedure:** the live-day checklist in [../README.md](../README.md), "The live day: relay
  0.3.0".
- **The rehearsals behind it:**
  [relay-upgrade-rehearsal-2026-12-20.md](relay-upgrade-rehearsal-2026-12-20.md).
- **Times** are Eastern.

**Result:** `fccc07eb` (relay 0.2.1, MinIO) became `75d38b6c` (relay 0.3.0, Silo) at 12:22 ET.
- Every probe passes.
- Every crew role reconnected without restarting and answered through the new relay.
- All existing media reads.
- The per-turn 403 is unchanged.
- **The rollback point** is set `20261220T172022Z`, kept at `~/.nostromo/backups/jetson/` and on the
  Jetson.

## 1. Prerequisites (12:19–12:20)

| Check | Reading |
|---|---|
| The pin is merged | PR #72 merged at `ab93517`, at its approved head `cfb1e6b`. `uv run pytest`: 546 passed. Run from a checkout of `ab93517` with `infrastructure/jetson` clean. |
| The crew is idle | 0 admitted events, turns or steers in any role journal in the hour to 12:19:58. The last was Ripley at 10:46. |
| No Campaign active | All 16 tracked Campaigns are `completed`, read through the broker as the owner's account. |
| No counted window | `crewctl mode`: `development (local roles: mother, brett)` |
| Each role's process, before | mother 3102021, ash 3103925, ripley 3107250, dallas 3109460, parker 3111851, brett 3113730, all with 0 restarts. Lambert is inactive. |
| NIP-11, before | `version` `0.2.1`; `read_state_snapshot.community_id` `856f479e-1f59-4720-8768-1d44f7085f53` |
| The per-turn 403, before | One `POST /events returned non-retriable HTTP 403` per completed turn. Since the 2026-12-16 rollout: mother 4, ash 1, ripley 4, dallas 4, parker 0, brett 0. Parker and Brett had had no turns. |

## 2. `upgrade.sh` (12:20:19–12:22:57, exit 0)

1. **Object storage changes, MinIO to Silo.** It stopped only `minio` for an offline backup.
2. **Backup on the Jetson:** set `20261220T172022Z`. It was copied off-host, the checksums verify, and
   it was taken from `fccc07eb`.
3. **`rehearse-upgrade.sh`:** restored at schema 53 (events 3137, channels 16, members 8, audit
   97186). The new image migrated it to schema 86 in 0.4 s. The old relay refuses the result
   ("migration 54 was previously applied but is missing"), as recorded.
4. **`rehearse-object-store.sh`:** Silo was healthy after 1.4 s on the restored volume. Upstream's
   `minio-init` ran against the existing data, and every object was listed and read back through
   S3.
5. **`rehearse-rollback.sh`** (12:21:18–12:21:54):
   - the relay `fccc07eb` on Silo, on the set's data, was healthy after 17.1 s;
   - the A3 git object-store conformance probe passed;
   - 24 of 24 objects were read through `GET /media`.
6. **`install.sh`,** with `NOSTROMO_RELAY_UPGRADE=1`:
   - it fetched `compose.yml` at `75d38b6c` and checked its sha256;
   - it synced the files, pulled the pinned images and rebuilt Caddy;
   - it started the stack: relay `@sha256:84f34c5b8011`, and `pgsty/silo:RELEASE.2026-09-16T00-00-00Z`
     on the existing `buzz-prod_buzz-minio-data` volume.
7. **`probe.sh`: every check passes.**
   - Liveness and readiness.
   - Containers and NVMe volumes.
   - Migrations; secrets mode 600.
   - Relay and pairing on the pinned `@sha256:84f34c5b8011`.
   - The Cloudflare token, and 443 bound to the tailnet address only, with Funnel off.
   - The Let's Encrypt certificate, to Feb 11 2027.
   - NIP-11 from the Mac and from the Spark; the `wss` upgrade 101.
   - Plaintext refused on the tailnet, and plaintext and https refused on the LAN.

## 3. After the install

| Check (README step) | Reading |
|---|---|
| 4. NIP-11 names the same community | `version` `0.3.0`; `read_state_snapshot.community_id` `856f479e-1f59-4720-8768-1d44f7085f53`, **unchanged**. The only new field is `requires_nip_fi: false`. `nostromo.backspring.xyz` answers. |
| 5. Every role reconnects, without restarting | Each journal shows "relay closed the connection for restart", then "connection refused" retries while the relay came up, then "resubscribing to N channel(s) after reconnect", between 17:22:41 and 17:22:46 UTC (12:22 ET). All within the harness's 5 attempts. `crewctl --json status`: the same six pids, still 0 restarts. |
| 5. Every role authenticates and answers | An owner message in `#nostromo` at 12:23:42 asked each role for one line. Ripley, Parker and Dallas replied at 12:23:45, Ash at 12:23:49, Brett at 12:23:53, Mother at 12:23:55. So each received, ran a turn and published through 0.3.0. Mother and Brett log at info, which doesn't record NIP-42; their answers are the evidence. |
| 6. Media still reads | All 24 media objects with a sidecar in set `20261220T172022Z` were downloaded at 12:24 ET with `buzz media get`, as the owner's identity, from the live relay. Each blob hashes to its name, and each thumbnail is non-empty. The one orphan blob and its thumbnail have no sidecar, are refused by design, and weren't requested. |
| 5. Buzz Desktop reconnects | **Not checked.** Neither Desktop app was running. The Buzz Desktop 1.0.21 install is the next, separately approved step, and it checks this. |

## 4. The per-turn 403: unchanged

- **On 0.3.0,** every role logged exactly one `POST /events returned non-retriable HTTP 403` for its
  reconnection turn: mother, ash, ripley, dallas, parker and brett, 1 each. That includes Parker and
  Brett, whose zero before only meant they had had no turns. The upgrade did not fix it.
- **What 0.3.0 adds is a record on the relay's side.** Its access log has each refusal, for example at
  17:23:46Z:
  - `route` `/events`, `http_method` `POST`, `method` `nip98`;
  - `pubkey_verified` `true`, community `856f479e…`;
  - `status` `403`, `accepted` `false`, 8 ms.

  The sender is authenticated, and the event itself is refused. The log names neither the event's
  kind nor a reason.
- **B0's health signal** (condition 3) can now read refusals from the relay, not only from the
  harness. It still has to tell this refusal from a refused reply. Every reply in §3 landed, so the
  refused event is not the message.

## 5. Not shown

- **Desktop's reconnection**, above.
- **The rollback on the Jetson itself.** It is rehearsed three times on the Mac, the last on this
  upgrade's own set.
- **Whether the relay's old MinIO images still exist in the Jetson's Docker cache.** It wasn't read
  after the install. The rollback doesn't use them.
