# Relay upgrade to 0.3.0: the rehearsal, 2026-12-20

Prepared on the owner's word ("yes, start on steps 1 and 2"). **Nothing on the Jetson changed**
except one new backup set. The relay, its containers and the crew are untouched. **The live upgrade
awaits the owner.** All times are ET.

## The pin

| | Today (on nano) | Proposed |
|---|---|---|
| Relay commit | `fccc07eb` (2026-09-29) | `75d38b6c2d5f357348288ded8c15aba15f765ea5` (2026-11-11), tag `relay-v0.3.0` |
| Image index | `sha256:0e44ea5488b9…` | `sha256:84f34c5b801192665b1a05939518d746f25184babf4d6e927d0de7e12e9c5674`, tag `0.3.0` |
| arm64 child | `sha256:3942a3005e1d…` | `sha256:1d2ecf5ffeec4f82b5e494a405b768d36c102917fd8e3d6218e611c7e08a6c07` |
| Compose bundle sha256 | `c654d9d3…` | `6583285471eabd23a4667cdee4d916c8aaf64ee7880d75045730abf06d04b142` |
| Object storage server | `quay.io/minio/minio:RELEASE.2025-09-07T16-13-09Z@sha256:14cea493…` | `pgsty/silo:RELEASE.2026-09-16T00-00-00Z@sha256:635197cb…` |
| Object storage client | `quay.io/minio/mc:RELEASE.2025-08-13T08-35-41Z@sha256:a7fe349e…` | `pgsty/mc:RELEASE.2026-09-16T00-00-00Z@sha256:cfc83108…` |
| Schema | 53 | 86 (migrations 0054–0086, one-way) |

- **How it was resolved:** `resolve-pin.sh 0.3.0 --expect 75d38b6c2`. The image's OCI revision label
  names the tag's commit. The tag is 660 commits after `fccc07eb`, and it contains the crew's harness
  build `cc28660c`.
- **What upstream's Compose bundle changed:** only the two object-storage images
  (block/buzz #8023). Service names, the volume, `MINIO_*` settings and the health endpoints are
  unchanged. Upstream's `.env.example` changed only in its description of `BUZZ_ADMIN_AUTH=disabled`.
  Our `buzz.env` doesn't set that.

## 1. A fresh backup

- **Set:** `20261220T161309Z`, taken at 11:13 ET by the Jetson's own `backup.sh`. That script runs
  `pg_dump` through `exec` and tars the volumes read-only. It stops nothing and needs no sudo.
- **Copy:** off-host to `~/.nostromo/backups/jetson/20261220T161309Z/`. SHA256SUMS verify, and it
  was taken from `fccc07eb`. It holds:
  - `postgres.dump`, 10.9 MB;
  - `minio.tgz`, 2.7 MB;
  - `redis.tgz`, 0.7 MB;
  - `git.tgz`, empty;
  - the config.
- **Its predecessor** was `20261003T124800Z`, 78 days older. `backup.sh` keeps the newest seven sets,
  so it pruned the oldest, `20260914T015506Z`.
- **Not consistent for object storage.** This set's object volume was tarred live. The live day's
  `upgrade.sh` takes an offline copy of that volume (§5).

## 2. The database migration (`rehearse-upgrade.sh`, 11:15 ET)

```
== backup 20261220T161309Z: old fccc07ebe3 -> new 75d38b6c2d
   restored: schema 53, events=3137 channels=16 members=8 audit=97186
   ok: the old relay accepts the restored copy, so this set is a working rollback point
   Database migrations complete.
   schema now 86, took 8.7s including container start
   ok: events=3137 channels=16 members=8 audit=97186 unchanged
   audit_log by hash_version: v1=12611 v2=84575
   no — error: migration error: migration 54 was previously applied but is missing in the resolved migrations
   rollback therefore means: old pin + restore 20261220T161309Z. Anything written after the upgrade is lost.
== rehearsal passed
```

## 3. Object storage, MinIO to Silo (`rehearse-object-store.sh`, 11:16 and 11:17 ET)

Silo is the maintained MinIO fork that upstream bundles from 0.3.0. By its migration guide, it
reuses a MinIO data volume in place, with the same object layout, `.minio.sys`, `MINIO_*` settings,
port and paths. The new script measured that on our own data:

```
== backup 20261220T161309Z: server pgsty/silo:RELEASE.2026-09-16T00-00-00Z, client pgsty/mc:RELEASE.2026-09-16T00-00-00Z, bucket buzz-media
   140 objects; buckets: buzz-media
   format: xl-single 3 SIPMOD+PARITY
   healthy after 1.4s
   Bucket created successfully `local/buzz-media`.        (upstream's init, --ignore-existing)
   Access permission for `local/buzz-media` is set to `private`
   listed 140 objects
   ok: the listing matches the archive's inventory
   ok: read back 140 of 140 objects whole
   anonymous access on buzz-media: Access permission for `local/buzz-media` is `private`
== object-store rehearsal passed
```

- **The inventory is independent of Silo.** It comes from the archive itself: every `xl.meta`
  outside `.minio.sys`.
- **What it doesn't show:** that the old MinIO image could start again on a volume Silo has run on.
  Silo's guide warns that it can update `.minio.sys`. The rollback doesn't need it, because it keeps
  Silo (§6).

## 4. B0 against 0.3.0 (PR #68's `rehearse-b0.sh`, unmodified)

The crew's harness at `cc28660c` (binaries checked against the Spark's build record) was run
against a fresh 0.3.0 relay. The script reads the relay image from `upstream.lock`, so it ran from
a scratch copy of the tree carrying this pin. No parameter was added.

| Cut | Handling | Condition 1 | Condition 2 | Turns | Reconnects seen | 403s at turn end |
|---|---|---|---|---|---|---|
| drop | steer | PASS | PASS | 6 | 2 | 0 |
| drop | queue | PASS | PASS | 6 | 2 | 0 |
| blackhole | steer | PASS | PASS | 6 | 2 | 0 |
| blackhole | queue | PASS | PASS | 6 | 2 | 0 |
| *control, today's pin `fccc07eb`*: drop | steer | PASS | PASS | 6 | 2 | **0** |

- **Runs:** 11:18 to 11:27 ET.
- **Condition 1:** every one of the five events sent during each cut reached the stub exactly once.
- **Condition 2:** a quiet reconnect started no turn.
- **Steer handling:** in steer runs, one event was re-sent with a cancelled turn, as on today's pin.
- **Timings:**
  - After a drop, the harness reconnected about 3 s after the link was restored.
  - A blackhole was noticed by the harness's own ping about 60 s after the connection's last
    traffic.

**The production 403 isn't reproduced on either version.** Every live role logs
`POST /events returned non-retriable HTTP 403 Forbidden` once at the end of each turn. Neither
rehearsal relay produced one, the control on today's pin included. So the rehearsal can't say
whether 0.3.0 changes it. It depends on something production has and the rehearsal doesn't: a real
agent's turn, a real channel's membership or policy, or the owner's settings. The live day will show
it in the journals.

## 5. What `upgrade.sh` now does differently

- **An offline copy of the object volume.** When the object-storage image changes, it stops only
  the `minio` container for the seconds `backup.sh` takes, so that volume's copy is consistent, and
  restarts it on the image it was running (on exit too).
- **The object-storage rehearsal.** It runs `rehearse-object-store.sh` on the off-host copy, after
  `rehearse-upgrade.sh`, before `install.sh`.

## 6. The rollback, after review (`rehearse-rollback.sh`, 11:45 and 11:48 ET)

An independent review of PR #72 at `e60ee34` found two P1 recovery faults:
- **P1a:** the README's rollback ended in `install.sh`, which refuses any change of deployed
  revision that doesn't come through `upgrade.sh`.
- **P1b:** restoring the relay pin left object storage on Silo, while the old configuration's MinIO
  images can't be pulled.

**What changed.**
- **The rollback configuration is defined:** the set's own relay, object storage (server and client)
  as the repo pins it now (Silo, never reverted), and the set's database plus its object, git and
  redis volumes.
- **`install.sh` has a guarded rollback path.** `NOSTROMO_RELAY_ROLLBACK_SET` must name a set that
  passes its checksums, was taken from the pinned commit, and comes with an overlay that doesn't name
  Quay's MinIO. An ordinary install still refuses a revision change.
- **`tests/test_jetson_infra.py`** runs the real script with a fake ssh. It shows:
  - the rollback allowed;
  - an ordinary change refused;
  - a set from another revision refused;
  - a tampered set refused;
  - a non-set refused;
  - a Quay overlay refused;
  - the upgrade flag still honoured.

  main's `install.sh` fails the rollback case ("that is an upgrade").
- **`upgrade.sh` proves the way back before the way forward.** It runs `rehearse-rollback.sh` on
  every upgrade's own set, before `install.sh`.

**What was rehearsed.** The old relay (`fccc07eb`, `sha256:0e44ea5488b9…`) ran in the exact rollback
configuration, as a throwaway Compose project on an internal network:
- upstream's compose file at `fccc07eb`, its sha256 checked against the set's lock;
- this repo's overlay, with Silo;
- the set's env, secrets and data.

```
   image: ghcr.io/block/buzz@sha256:0e44ea5488b9e286ff76f0b202d81ef9f16230cc78e3acaa52b0147fd7bcd3b7
   image: pgsty/mc:RELEASE.2026-09-16T00-00-00Z@sha256:cfc83108…
   image: pgsty/silo:RELEASE.2026-09-16T00-00-00Z@sha256:635197cb…
   image: postgres:17-alpine@sha256:18cfe3ef…   image: redis:7-alpine@sha256:ff02b58f…
   ok: every image is present or pullable; none of them is Quay's MinIO
== 11:48:45 restore the set: database, and the object, git and redis volumes
   database: schema 53, events 3137
   relay healthy after 17.0s, running sha256:0e44ea5488b9
   relay: "git object-store backend admitted: A3 conformance probe passed"
   synthetic member 7a6d2fd98a18… added to the throwaway database only
   24 objects with a sidecar (12 sidecars); orphans without one: 0c3a0e1d….png 0c3a0e1d….thumb.jpg
   read 24 of 24 through the relay (blobs hash to their names; thumbnails non-empty)
== 11:49:18 rollback rehearsal passed
```

- **Two kinds of evidence.** The relay read the objects through its own route, `GET /media` with
  Blossom auth, as a synthetic relay member: 12 blobs, each hashing to its name, and 12 thumbnails.
  Separately, its own git object-store conformance probe, which writes and reads, passed on Silo.
- **The orphan is refused by design.** `0c3a0e1d…` has no sidecar in any community, so the relay
  refuses it whatever its version or storage. The sidecar is authoritative. A first run that listed
  it read 24 of 26, with 404s for exactly that blob and its thumbnail.
- **An earlier run (11:45) passed the same way,** with a fresh Redis.

**Not done:**
- Route (i), exporting the Jetson's cached MinIO images into the backup, wasn't needed. No rollback
  uses MinIO now. A full revert to MinIO would still depend on those cached images, which nothing
  has verified.
- The volume restores and the database drop-and-recreate haven't been run on the Jetson itself.

## 7. NIP-11 and Buzz Desktop 1.0

- **Our relay already advertises a community id today.** It's in `read_state_snapshot.community_id`:
  `856f479e-1f59-4720-8768-1d44f7085f53`. An earlier reading in the owner's session checked only
  top-level keys and missed it.
- **What 0.3.0 adds:** `membership_snapshot` and `membership_public` blocks carrying the same id,
  when enabled. Buzz Desktop 1.0's code has a `read_state_snapshot` reader
  (`src/features/relay/read-state-snapshot.ts` in block/buzz-app, found by code search). Which
  field 1.0 joins a community by wasn't read; installing 1.0 against the upgraded relay will show
  it.
- **A change in 0.3.0:** with NIP-FI off, as ours is, a host bound to no community gets a 404 on
  NIP-11, where `fccc07eb` still served a document (`crates/buzz-relay/src/nip11.rs` at both pins).
  The relay serves one host, `nostromo.backspring.xyz` (`RELAY_HOSTNAMES`), and today that host is
  bound. This is from reading the code and today's NIP-11, not from a rehearsal with the production
  database. The live-day checklist confirms it.

## Not done

- No live upgrade, no install, and no Jetson container stopped or restarted.
- The production 403 is unexplained (§4).
- The old MinIO image starting on a volume after Silo has run on it: not tested (the rollback keeps Silo, §6), because the old
  image can't be pulled.
- A 0.3.0 relay *server* started on the migrated production database, and its NIP-11 read with the
  production host: not run. Only the migration was rehearsed.

## 7. After the second review (12:02 ET)

- **`install.sh` proves the host's state before guarding.** Its probe answers `fresh`,
  `deployed <commit>`, or a named fault: `no-ssd`, `unreadable`. An ssh failure, or any other answer,
  refuses. Read against the Jetson shortly before the re-run below, it answered `deployed fccc07ebe34361cdd4d8939c71340ab347902b04`.
  A named rollback set is now validated whether or not the revision changes.
- **The media list comes from `media-partition.sh`.** For it, `grep`'s no-match is an empty result,
  not a failure, so a set with no orphans completes. The old inline code exited 1 on such a set.
- **`rehearse-rollback.sh` re-run against set `20261220T161309Z`:** passed from 12:02:00 to 12:02:40
  ET.
  - The relay `fccc07eb` was healthy on Silo after 17.0 s, and the A3 conformance probe passed.
  - Through `GET /media` it read 24 of 24 objects: 12 sidecars, and the same one orphan blob with its
    thumbnail, reported apart.
  - No containers were left behind.
