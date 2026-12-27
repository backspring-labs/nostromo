# Jetson: Buzz relay appliance

Runbook for WP-2 of Bootstrap Plan. The Jetson Orin Nano Super (`nano`, Tailscale `nano.tailc69e7d.ts.net`, `100.98.252.95`) runs the pinned Buzz production Compose stack and, of Nostromo's, only one read-only query beside it ([The Spark's read path](#the-sparks-read-path)). Everything here is driven from the owner's Mac over Tailscale SSH. The Nostromo repo is never cloned on the Jetson and no GitHub credential is placed there (Jetson handoff pack, plan §20).

## What is where

Repo (`infrastructure/jetson/`):

| Path | Purpose |
|---|---|
| `buzz/upstream.lock` | Pinned block/buzz commit, image digests, sha256 of the upstream Compose file |
| `buzz/compose.nostromo.yml` | The only overlay: port binding, env-file split, every dependency image pinned by digest |
| `buzz/buzz.env` | Non-secret relay configuration, synced verbatim to the Jetson on every install |
| `buzz/secrets.env.template` | Shape of the host-generated secrets file; never instantiated in the repo |
| `bin/install.sh` | Mac side: fetch upstream Compose at the pin, verify hash, sync, bootstrap |
| `bin/bootstrap-remote.sh` | Jetson side: generate secrets once, pull, start |
| `bin/buzzctl` | Jetson side: wrapper for the Compose stack and `buzz-admin` |
| `bin/backup.sh` | Jetson side: recovery copy of secrets, Postgres, and volumes |
| `bin/probe.sh` | Mac side: health and boundary probes, including that the relay runs the pinned image; prints evidence |
| `bin/resolve-pin.sh` | Mac side: resolve an image (`main` or a digest) to the `upstream.lock` it implies |
| `bin/rehearse-upgrade.sh` | Mac side, Docker: restore a backup set and rehearse the pinned migration on it |
| `bin/rehearse-object-store.sh` | Mac side, Docker: restore a backup set's object volume and prove the pinned object-storage server lists and reads every object |
| `bin/rehearse-rollback.sh` | Mac side, Docker: bring up the rollback configuration on a backup set and prove the old relay serves its objects |
| `bin/upgrade.sh` | Mac side: backup, off-host copy, rehearsal, install, probe, in that order |
| `bin/rehearse-b0.sh`, `rehearsal/b0/` | Mac side, Docker: B0's dropped-connection and duplicate tests (1.0 plan §2.2) against a fresh relay at the pin, with the crew's own `buzz-acp` and a stub agent |
| `evidence/` | Captured WP-2 evidence (plan §9.10), no secrets |

Jetson (`/mnt/ssd/buzz/`, NVMe, mode 700):

| Path | Purpose |
|---|---|
| `deploy/compose.yml` | Upstream file fetched at the pinned commit |
| `deploy/compose.nostromo.yml`, `deploy/buzz.env`, `deploy/buzzctl`, `deploy/backup.sh` | Synced from the repo |
| `deploy/secrets.env` | Host-generated, mode 600, never leaves the host except inside a backup set |
| `deploy/relay.pubkey` | The relay's signing public key (also visible as `self` in NIP-11) |
| `deploy/owner.placeholder.pubkey` | The placeholder owner pubkey, see "Owner identity" |
| `backups/<UTC stamp>/` | Backup sets, newest seven kept |

Durable state lives in named Docker volumes under the Docker data root, which is on the NVMe: `/mnt/ssd/docker/volumes/buzz-prod_buzz-{postgres,redis,minio,git}-data`. The root filesystem is the microSD and holds no Buzz state.

## Install or update

```bash
infrastructure/jetson/bin/install.sh        # from the repo root on the Mac
infrastructure/jetson/bin/probe.sh          # then prove it
```

`install.sh` is idempotent. It refuses to run if the upstream Compose file no longer matches the hash in `upstream.lock` or if `buzz.env` names a different image than the lock. Re-running syncs the repo-managed files and restarts the stack; `secrets.env` is never rewritten.

## Upgrade and rollback

**A relay newer than 0.3.0 links every crew identity to the owner at its first sign-in, and nothing
undoes that.** So the owner decides on the link before the pin moves
([the alignment note](../../docs/specs/buzz-1-0-alignment.md), §6). Pin a tagged release, never `main`.

```bash
infrastructure/jetson/bin/resolve-pin.sh <release> --write   # pin a tagged release, such as 0.3.0
# update the relay rows in docs/source-baseline.md, commit
infrastructure/jetson/bin/upgrade.sh                    # backup -> off-host copy -> rehearse -> install -> probe
```

- **`resolve-pin.sh`** reads the commit an image was built from out of its OCI revision label; ghcr publishes no per-commit tags. Name the release: `main` is unreleased, and on 2026-09-23 `latest` pointed at a build from 2026-08-08. Given a digest instead of `main`, it re-verifies an existing pin, and it reproduces the current `upstream.lock` exactly.
- **`upgrade.sh`** refuses uncommitted changes, backs up on the Jetson, copies the set to `~/.nostromo/backups/jetson/` and checks its hashes, then runs the rehearsals below on that copy before `install.sh`. Each step gates the next.
- **`rehearse-upgrade.sh <set>`** runs on the Mac in Docker and never touches the Jetson. It restores the set into the pinned Postgres (a restore test), checks that the old relay accepts it, migrates it with the new image and compares row counts, then asks whether the old relay would start on the result. Run it alone on any set to prove the set restores.
- **`rehearse-object-store.sh <set>`** restores the set's `minio.tgz` into a throwaway volume, starts the pinned object-storage server on it with the set's own credentials, and runs upstream's bucket init against it. Every object in the archive must be listed and read back whole through S3, and the bucket must stay private. `upgrade.sh` runs it whenever the object-storage image changes.
- **`rehearse-rollback.sh <set>`** brings up the rollback configuration below as a throwaway Compose project on an internal network: the set's own relay, the object storage the repo pins now, and the set's database, objects, git and redis data. A synthetic member, added to the throwaway database only, must read every media blob and thumbnail through the relay's own `GET /media`, each blob hashing to its name. `upgrade.sh` runs it on every upgrade, so the way back is proven on the same copy before the way forward.
- **When the object-storage image changes**, `upgrade.sh` stops that one container (`minio`) for the seconds its backup takes, so the volume copy is offline and consistent, then restarts it on the image it was running. Relay 0.3.0 replaces MinIO with Silo, a maintained fork that reuses the volume in place (block/buzz #8023; silo.pgsty.com/compatibility/migration/).
- **`rehearse-b0.sh [--cut drop|blackhole] [--handling steer|queue]`** runs on the Mac in Docker and never touches the Jetson or a crew unit. It starts a fresh, closed relay at the pinned image with keys generated for the run, copies `buzz-acp` from the Spark and checks it against the Spark's build record, and runs it with a stub agent in place of a model. It cuts the harness's link while five events are published to it, restores it, cuts it again with nothing new sent, and judges the stub's turn log: every event sent during the cut received exactly once (condition 1); no prompt, completed or cancelled, for an event already processed, and no turn after the second reconnect (condition 2). The link records every event the relay sends the harness, so condition 2 also needs the second reconnect to have replayed processed events and the harness to have dropped them; without that it is inconclusive (exit 2), not a pass. Evidence: `evidence/b0-rehearsal-2026-12-16.md` (relay 0.2.1) and `evidence/b0-rehearsal-2026-12-20.md` (relay 0.3.0).
- **`rehearse-owner-link.sh <C1..C6|all>`** runs on the Mac in Docker and never touches the Jetson,
  a crew unit, Desktop or a real identity. It is the relay side of the owner-link experiment matrix
  (`docs/specs/buzz-1-0-alignment.md` §4). Each configuration gets a fresh, closed relay at the pin,
  synthetic identities (an admin, an owner, two agents, an outsider), and the crew's own harness over
  a stub that reports usage and acts through the `buzz` CLI. Every change goes through a supported
  path: `buzz-admin`, the CLI, or signed events. It measures delivery, DMs, siblings, `kind:44200`
  accounting, `kind:24200` observation, `kind:30177` records, restarts and the synthetic owner's
  revocation. `OL_ONLY=<sections>` re-runs only some sections. Evidence:
  `evidence/owner-link-rehearsal-2026-12-20.md`.
- **`rehearse-comms-watch.sh`** runs on the Mac in Docker, under `caffeinate -s -i`, and never touches
  the Jetson or a crew unit. It is comms-watch's seeded-failure rehearsal (B0 conditions 3-5;
  `docs/specs/b0-health-signal.md` §4). It reuses rehearse-b0.sh's topology, with the link able to
  deafen (`LINK_FILTER=1`). comms-watch's own `tick_state()` and `deliver()` judge the crew's harness,
  fed by the real `nostromo-relay-mentions` against the throwaway Postgres, through one adapter,
  `rehearsal/comms/judge.py`. It seeds not_consuming (the stub stopped), not_receiving (the link
  deafened), unreachable (the harness frozen), and a relay unreadable for one tick. Each failure must be
  detected within a shortened bound and recovered, with exactly one failure and one recovery posted and
  read back as the owner, and nothing else posted in the whole run. A run in which the
  host slept is stopped as invalid. Evidence: `evidence/comms-watch-rehearsal-2026-12-21.md`.

**Migrations are one-way.** A relay refuses to start on a schema with migrations it does not know (sqlx: `migration 54 was previously applied but is missing in the resolved migrations`, measured for 0.3.0 on 2026-12-20). Starting the old relay with `BUZZ_AUTO_MIGRATE=false` gets past that, but it cannot verify audit entries the new relay hashed, so don't.

### Rollback

**The rollback configuration:**
- **The relay:** at the rollback set's own pin. Its `upstream.lock` names the commit and digest, and `buzz.env`'s `BUZZ_IMAGE` matches it.
- **Object storage, server and client:** as the repo pins them now (`compose.nostromo.yml`, Silo). They are **not** reverted. Quay's MinIO no longer pulls, so a rollback that needed it could not start. `install.sh` refuses a rollback whose overlay names it.
- **Postgres, Redis and the pairing service:** as pinned. `rehearse-rollback.sh` shows that the old relay (`fccc07eb`) serves its objects from Silo.
- **The data:** the set's database, and its object, git and redis volumes. **Anything written after the upgrade is lost.**

**In order:**

```bash
# 1. Mac: pin the relay back to the set's revision, and nothing else. Then commit it on a branch.
SET=~/.nostromo/backups/jetson/<stamp>            # the set upgrade.sh named as its rollback point
infrastructure/jetson/bin/resolve-pin.sh "$(sed -n 's/^BUZZ_IMAGE_INDEX_DIGEST=//p' "$SET/upstream.lock")" \
  --expect "$(sed -n 's/^BUZZ_COMMIT=//p' "$SET/upstream.lock")" --write
infrastructure/jetson/bin/rehearse-rollback.sh "$SET"   # if it wasn't run on this set already

# 2. Jetson: stop the stack, then restore the database and the volumes from the same set.
cd /mnt/ssd/buzz/deploy
./buzzctl stop
./buzzctl compose up -d --wait postgres
./buzzctl compose exec -T postgres dropdb -U buzz buzz
./buzzctl compose exec -T postgres createdb -U buzz buzz
./buzzctl compose exec -T postgres pg_restore -U buzz -d buzz --exit-on-error < ../backups/<stamp>/postgres.dump
./buzzctl compose stop postgres
for v in minio git redis; do
  vol=$(docker volume ls -q --filter "label=com.buzz.volume=$v")
  docker run --rm --entrypoint sh -v "$vol:/data" -v /mnt/ssd/buzz/backups/<stamp>:/bk:ro \
    postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73 \
    -c "find /data -mindepth 1 -delete && tar -xzf /bk/$v.tgz -C /data"
done

# 3. Mac: install the rollback. The set is what permits the revision change: it must pass its
#    checksums and have been taken from the pinned commit. An ordinary install still refuses.
NOSTROMO_RELAY_ROLLBACK_SET="$SET" infrastructure/jetson/bin/install.sh
infrastructure/jetson/bin/probe.sh
```

Then check what the live day checks below: steps 4 to 6.

- **What has been rehearsed:** the configuration and the data restore, by `rehearse-rollback.sh` on the Mac.
- **What has been tested:** `install.sh`'s guard, by `tests/test_jetson_infra.py`.
- **What has not been run on the Jetson:** the drop-and-recreate and the volume restores.

### The live day: relay 0.3.0

Each step gates the next. The owner approves the day; nothing here runs unasked.

1. **The crew is idle.** No turns in the role journals for the last hour, no Campaign window open (`crewctl mode`, the broker's tracked list), and the squad quiet. The relay restart drops every role's connection, and a turn in flight may be cut.
2. **The pin is merged.** `upgrade.sh` refuses uncommitted changes, and it deploys what `main` records.
3. **`infrastructure/jetson/bin/upgrade.sh`.** It runs, in order:
   - an offline backup of the object volume;
   - the off-host copy and its checksums;
   - `rehearse-upgrade.sh`, `rehearse-object-store.sh` and `rehearse-rollback.sh` on that copy;
   - `install.sh`;
   - readiness, then `probe.sh`.

   Note the rollback set it names.
4. **The probes pass,** including:
   - the pinned image (`75d38b6c`);
   - NIP-11 from the Mac and from the Spark.

   NIP-11 must still name the same community: `read_state_snapshot.community_id` was `856f479e-1f59-4720-8768-1d44f7085f53` before. Relay 0.3.0 answers 404 for a host bound to no community, so check that `nostromo.backspring.xyz` answers.
5. **Every role re-authenticates.**
   - Each active role's journal shows a reconnect and a NIP-42 authentication after the restart.
   - No role restarted itself: `crewctl --json status` shows the restart counts unchanged.
   - Each role answers one owner message in `#nostromo`.
   - Buzz Desktop reconnects.
6. **Media still reads.** Open an existing attachment in Desktop.
7. **Record it:**
   - an evidence file under `evidence/`;
   - the ledger's relay rows marked as running.

If a step after the install fails, follow **Rollback** above with the set from step 3.

On the Jetson, `buzzctl` gives `start`, `stop`, `restart`, `status`, `logs`, `config`, `admin <buzz-admin args>`, and `backup`.

## Network boundary

The relay publishes on loopback only: `127.0.0.1:3000` (app, WebSocket, REST) and `127.0.0.1:8080` (liveness and readiness). Tailscale Serve listens on 443 on the tailnet address and proxies to 3000, so the only way in is `wss://nano.tailc69e7d.ts.net` from a tailnet device. The plaintext port is closed to the tailnet, the LAN address refuses on both 3000 and 443, and nothing is reachable from the public Internet. Tailscale Funnel must never be enabled.

Connect by hostname, never by IP. The relay is multi-tenant: at startup it ensures a community row for the host in `RELAY_URL`, and every WebSocket is bound to a community by the request `Host` header. Any other host, including `100.98.252.95`, gets a generic 404 (`relay: no community is configured for this host`). NIP-11 at `/` is served regardless, so a passing NIP-11 probe does not prove the WebSocket path; `probe.sh` checks the `101` upgrade separately.

## TLS

Tailscale Serve terminates TLS with a Let's Encrypt certificate for `nano.tailc69e7d.ts.net`. Prerequisites done on 2026-09-08 by the owner: HTTPS Certificates enabled for the tailnet in the admin console, and `sudo tailscale set --operator=jladd` on the nano. The Serve configuration was then applied from the Mac:

```bash
ssh nano 'tailscale serve --bg --https=443 http://127.0.0.1:3000'
```

It persists in tailscaled state across reboots; `ssh nano tailscale serve status` must always show `(tailnet only)`. Tailscale renews the certificate itself. To take Serve down: `tailscale serve --https=443 off`. Never `tailscale funnel`.

Serve only serves the MagicDNS name, so it does not carry over to the hostname switch below. `buzz.backspring.xyz` needs its own terminator with a DNS-01 certificate: the upstream-supported path is `compose.caddy.yml` with a Caddy build that has the DNS provider plugin, proxying to the relay on loopback exactly as Serve does now.

## Owner identity

Closed mode (`BUZZ_REQUIRE_RELAY_MEMBERSHIP=true`) refuses to start without `RELAY_OWNER_PUBKEY`. The owner keypair is on hold until WP-3, so `buzz.env` carries a **placeholder** owner pubkey generated on the Jetson with `buzz-admin generate-key`; its secret was piped to `awk` and never written anywhere. Nobody can act as that owner, the relay is closed and inert, and the well-known NIP-05 map is empty.

At WP-3, once the real owner pubkey exists:

1. Put it in `buzz.env` as `RELAY_OWNER_PUBKEY` and run `install.sh`. On start the relay upserts the new owner and demotes the placeholder to `admin`.
2. Remove the placeholder from the roster: `ssh nano '/mnt/ssd/buzz/deploy/buzzctl admin remove-member --pubkey $(cat /mnt/ssd/buzz/deploy/owner.placeholder.pubkey) --role admin'`, then delete `owner.placeholder.pubkey`.
3. Verify with `buzzctl admin list-members`.

If nothing has been stored yet, the cleaner alternative is to stop the stack, remove the four `buzz-prod_buzz-*-data` volumes, and start again. The relay identity is in `secrets.env` and survives that.

## Secrets

`secrets.env` holds the relay signing key, git hook HMAC secret, Postgres and Redis passwords, and MinIO credentials. Generated once on first bootstrap, mode 600, owner `jladd`. Rotating any of them is a deliberate operation: back up first, edit, `buzzctl restart` (relay) or recreate the affected service. Rotating the relay signing key changes the relay's identity and breaks NIP-43 membership events, so treat it as a rebuild.

## The Spark's read path

comms-watch, on the Spark, asks the relay which mentions it holds (`docs/specs/b0-health-signal.md`, D2). `bin/install-relay-mentions.sh` creates the account `nostromo-watch`, whose one key can run only `/usr/local/sbin/nostromo-relay-mentions`, a fixed read-only query. Installed 2026-12-21.

To install or update it, copy just the two files. `COMMIT` is the merged commit live on the Spark, and `KEY` the key line `install-comms-watch.sh` prints there.

```bash
# On the Mac, from the repo. Note the sum it prints.
COMMIT=...
D=$(mktemp -d)   # private to you
git archive -o "$D/relay-mentions.tar" "$COMMIT" infrastructure/jetson/bin/install-relay-mentions.sh infrastructure/jetson/bin/nostromo-relay-mentions
shasum -a 256 "$D/relay-mentions.tar"
ssh nano 'umask 077; cat > ~/relay-mentions.tar' < "$D/relay-mentions.tar"

# On the Jetson. SUM is that sum: root checks its own copy, and unpacks it only if they match.
sudo install -d -m 700 /root/relay-mentions
sudo install -m 600 ~/relay-mentions.tar /root/relay-mentions/files.tar
sudo sh -c 'cd /root/relay-mentions && echo "SUM  files.tar" | sha256sum -c && tar -x --no-same-owner -f files.tar' &&
  sudo bash /root/relay-mentions/infrastructure/jetson/bin/install-relay-mentions.sh 'KEY'
```

## Backup and restore

`ssh nano /mnt/ssd/buzz/deploy/backup.sh` writes `/mnt/ssd/buzz/backups/<stamp>/` with `secrets.env`, `buzz.env`, `upstream.lock`, `relay.pubkey`, a `pg_dump` custom-format dump, and tarballs of the git, minio, and redis volumes, plus `SHA256SUMS`. Copy the newest set off-host afterwards; the Mac copy lives at `~/.nostromo/backups/jetson/` (mode 700, outside any repo). Run it before every upgrade and before crew state accumulates (plan §9.9).

Restore on a fresh host: install, stop the stack, restore `secrets.env`, start Postgres alone and `pg_restore` the dump, untar the three volumes into their mountpoints, start the stack, check `probe.sh`.

## Hostname switch before WP-5

The Tailscale name is the bootstrap value. Before WP-5 mints identities the relay moves to `buzz.backspring.xyz` (plan §9.6, `crew/manifest.yaml`). Two facts shape the procedure:

- **A new host is a new community.** The `communities` table is keyed by host with create-if-missing semantics (`ensure_configured_community_for_bootstrap`, buzz-db). Changing `RELAY_URL` does not rename the existing community; it creates another one and bootstraps the owner there. There is no rename in `buzz-admin`. So the switch must happen while nothing worth keeping exists, and it should be done with a data reset so no stale community lingers: `buzzctl stop`, remove the four `buzz-prod_buzz-*-data` volumes, `buzzctl start`. The relay identity lives in `secrets.env` and survives the reset.
- **Serve does not carry over.** Tailscale Serve only serves the MagicDNS name, so `buzz.backspring.xyz` needs its own TLS terminator with a DNS-01 certificate. The upstream-supported path is `compose.caddy.yml` with a Caddy build that includes the DNS provider plugin, proxying to the relay on loopback exactly as Serve does now. Serve is then switched off.

The commit that performs the switch changes the four `buzz.env` URL lines and `BUZZ_DOMAIN`, `relay.hostname` in `crew/manifest.yaml`, and the handles in the manifest, together. The natural moment is WP-3, when the real owner pubkey replaces the placeholder, since that also wants a reset.

## Other apps on the Nano

The relay's Caddy is the host's only front door. It holds `:443` on the tailnet address, and a second
app sits behind it as a separate site, never as a relay hostname. The relay binds a community to the
Host header, so a name in `RELAY_HOSTNAMES` becomes a Buzz community. `edge-lab.backspring.xyz` is the
first (2026-10-14), set up before the app exists. Until the app runs, the site answers 502 and
nothing else changes.

**The contract an app meets:**
- **DNS:** an A record to the tailnet address (`100.98.252.95`), DNS-only, like `nostromo`. The
  certificate comes from the same DNS-01 token and needs nothing from the app.
- **Its own compose project,** for example under `/mnt/ssd/edge-lab`, with a private network for its
  database and anything else. It never joins `buzz-net`.
- **One shared network,** `edge-net`, owned by `compose.caddy.yml` so the relay never depends on the
  app. The app's front service joins it as external, under the alias its site proxies to:
  ```yaml
  services:
    web:
      networks:
        edge-net:
          aliases: [edge-lab]   # the Caddyfile proxies to edge-lab:8000
        default: {}
      mem_limit: 2g
      cpus: 2
  networks:
    edge-net:
      external: true
  ```
- **Listens on 8000** inside its container. It publishes nothing on the host. If something must be
  published, bind it to `127.0.0.1`, never `3000` or `8080` (the relay) and never `443` (Caddy).
- **Memory and CPU limits.** The Nano has 7.6 GB, shared with its GPU. The relay stack uses about
  0.4 GB, and the host's own Ollama grows when it loads a model.
- **Its own volumes on the NVMe, without the `com.buzz.volume` label.** That label means relay data
  to `probe.sh` and `backup.sh`. Give the app a backup of its own.

**Adding another site** is a block in `caddy/Caddyfile`, validated in the running container first,
then `install.sh`:
```bash
scp caddy/Caddyfile nano:/tmp/Caddyfile.new
ssh nano 'docker cp /tmp/Caddyfile.new buzz-prod-caddy-1:/tmp/ && docker exec buzz-prod-caddy-1 caddy validate --config /tmp/Caddyfile.new --adapter caddyfile'
```
A Caddyfile change alone is a graceful `caddy reload`. A change to Caddy's networks recreates the
container, which drops the relay's connections for a few seconds, and the crew reconnects on its own.

## Known constraints on the Jetson

- `sudo` prompts for a password, so anything needing root (a reboot, changing the Tailscale operator) is an owner action typed at the prompt with the `!` prefix. Serve itself no longer needs root because `jladd` is the Tailscale operator.
- Reboot recovery is proven (2026-09-08): tailscaled starts before Docker, the stack returns under its restart policy, Serve persists. Give the relay its start period, about 30 s after the container appears, before trusting `probe.sh`.
- A native Ollama listens on loopback port 11434 on the nano. It is unrelated to Buzz and was left alone.
