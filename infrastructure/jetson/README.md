# Jetson: Buzz relay appliance

Runbook for WP-2 of Bootstrap Plan. The Jetson Orin Nano Super (`nano`, Tailscale `nano.tailc69e7d.ts.net`, `100.98.252.95`) runs the pinned Buzz production Compose stack and nothing else of Nostromo's. Everything here is driven from the owner's Mac over Tailscale SSH. The Nostromo repo is never cloned on the Jetson and no GitHub credential is placed there (Jetson handoff pack, plan §20).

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
| `bin/upgrade.sh` | Mac side: backup, off-host copy, rehearsal, install, probe, in that order |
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

```bash
infrastructure/jetson/bin/resolve-pin.sh main --write   # pin the image main points at now
# update the relay rows in docs/source-baseline.md, commit
infrastructure/jetson/bin/upgrade.sh                    # backup -> off-host copy -> rehearse -> install -> probe
```

- **`resolve-pin.sh`** reads the commit an image was built from out of its OCI revision label; ghcr publishes no per-commit tags. Track `main`: on 2026-09-23 `latest` pointed at a build from 2026-08-08. Given a digest instead of `main`, it re-verifies an existing pin, and it reproduces the current `upstream.lock` exactly.
- **`upgrade.sh`** refuses uncommitted changes, backs up on the Jetson, copies the set to `~/.nostromo/backups/jetson/` and checks its hashes, then runs `rehearse-upgrade.sh` on that copy before `install.sh`. Each step gates the next.
- **`rehearse-upgrade.sh <set>`** runs on the Mac in Docker and never touches the Jetson. It restores the set into the pinned Postgres (a restore test), checks that the old relay accepts it, migrates it with the new image and compares row counts, then asks whether the old relay would start on the result. Run it alone on any set to prove the set restores.
- **`rehearse-object-store.sh <set>`** restores the set's `minio.tgz` into a throwaway volume, starts the pinned object-storage server on it with the set's own credentials, and runs upstream's bucket init against it. Every object in the archive must be listed and read back whole through S3, and the bucket must stay private. `upgrade.sh` runs it whenever the object-storage image changes.
- **When the object-storage image changes**, `upgrade.sh` stops that one container (`minio`) for the seconds its backup takes, so the volume copy is offline and consistent, and restarts it on the image it was running. Relay 0.3.0 replaces MinIO with Silo, a maintained fork that reuses the volume in place (block/buzz #8023; silo.pgsty.com/compatibility/migration/). Silo can update `.minio.sys` metadata once it runs, so after that switch, rolling back also means restoring the `minio` volume from the same set, not only the old image.

**Migrations are one-way.** A relay refuses to start on a schema with migrations it does not know (sqlx: `migration 45 was previously applied but is missing in the resolved migrations`, measured 2026-09-23). Starting the old relay with `BUZZ_AUTO_MIGRATE=false` gets past that, but it cannot verify audit entries the new relay hashed, so don't. Rolling back means the old pin plus that upgrade's backup, and **anything written after the upgrade is lost**:

```bash
# Mac: put the old pin back. The rollback set's upstream.lock names the digest.
infrastructure/jetson/bin/resolve-pin.sh sha256:<old index digest> --write   # then commit
# Jetson: replace the database with the pre-upgrade dump
cd /mnt/ssd/buzz/deploy
./buzzctl stop
./buzzctl compose up -d --wait postgres
./buzzctl compose exec -T postgres dropdb -U buzz buzz
./buzzctl compose exec -T postgres createdb -U buzz buzz
./buzzctl compose exec -T postgres pg_restore -U buzz -d buzz --exit-on-error < ../backups/<stamp>/postgres.dump
# Mac
infrastructure/jetson/bin/install.sh && infrastructure/jetson/bin/probe.sh
```

The restore itself is what `rehearse-upgrade.sh` exercises. The drop-and-recreate on the Jetson has not been run. Redis, MinIO and git volumes are untouched by relay migrations and stay as they are; media uploaded after the upgrade is left orphaned, not lost.

After an object-storage change (MinIO → Silo), restore that volume too, before `install.sh`:

```bash
# Jetson, with the stack stopped as above
vol=$(docker volume ls -q --filter label=com.buzz.volume=minio)
docker run --rm --entrypoint sh -v "$vol:/data" -v /mnt/ssd/buzz/backups/<stamp>:/bk:ro \
  postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73 \
  -c 'find /data -mindepth 1 -delete && tar -xzf /bk/minio.tgz -C /data'
```

That restore is what `rehearse-object-store.sh` exercises. It has not been run on the Jetson.

### The live day: relay 0.3.0

Each step gates the next. The owner approves the day; nothing here runs unasked.

1. **The crew is idle.** No turns in the role journals for the last hour, no Campaign window open (`crewctl mode`, the broker's tracked list), and the squad quiet. The relay restart drops every role's connection, and a turn in flight may be cut.
2. **The pin is merged.** `upgrade.sh` refuses uncommitted changes, and it deploys what `main` records.
3. **`infrastructure/jetson/bin/upgrade.sh`.** It runs, in order: an offline object-volume backup, the off-host copy and its checksums, `rehearse-upgrade.sh` and `rehearse-object-store.sh` on that copy, `install.sh`, readiness, and `probe.sh`. Note the rollback set it names.
4. **The probes pass,** including the pinned image (`75d38b6c`), and NIP-11 from the Mac and from the Spark. NIP-11 still names the same community (`read_state_snapshot.community_id`; it was `856f479e-1f59-4720-8768-1d44f7085f53` before). Relay 0.3.0 answers 404 for a host bound to no community, so check that `nostromo.backspring.xyz` answers.
5. **Every role re-authenticates.** Each active role's journal shows a reconnect and a NIP-42 authentication after the restart, with no restart of the role itself (`crewctl --json status`: restarts unchanged). Each role answers one owner message in `#nostromo`. Buzz Desktop reconnects.
6. **Media still reads.** Open an existing attachment in Desktop; `mc ls` through the new server lists the bucket.
7. **Record it:** an evidence file under `evidence/`, and the ledger's relay rows marked as running.

**Rollback**, if a step after the install fails: the old pin (`resolve-pin.sh sha256:0e44ea5488b9… --write`, commit), then the database and the `minio` volume from the rollback set, as above, then `install.sh` and `probe.sh`. Anything written after the upgrade is lost.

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
