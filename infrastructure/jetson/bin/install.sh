#!/usr/bin/env bash
# Install or update the Buzz relay on the Jetson from the owner's Mac (Bootstrap Plan WP-2).
# Idempotent: every run re-syncs the repo-managed files and restarts the stack; host-generated secrets are never
# touched. The Nostromo repo is never cloned on the Jetson, and no GitHub credential is placed there.
# Usage: infrastructure/jetson/bin/install.sh [ssh-host]   (default: nano)
set -euo pipefail
HOST="${1:-nano}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOCK="$HERE/buzz/upstream.lock"
REMOTE_ROOT=/mnt/ssd/buzz
# shellcheck disable=SC1090
source "$LOCK"

# install.sh re-syncs config, and a config re-sync must not change the relay's revision by accident.
# With a new pin committed, running this for an unrelated buzz.env change would move the relay across
# one-way migrations with no backup and no rehearsal. So the deployed commit changes only two ways:
#   - an upgrade, through upgrade.sh, which sets NOSTROMO_RELAY_UPGRADE after its backup and rehearsal;
#   - a rollback (README, "Rollback"), with NOSTROMO_RELAY_ROLLBACK_SET naming the off-host copy of the
#     backup set being restored. The set must pass its own checksums and must have been taken FROM the
#     pinned commit, so the target is a revision this host really ran, with its data in hand. And the
#     overlay must keep the object storage the repo pins: Quay's MinIO no longer pulls, so a rollback
#     that reverted the storage images too could not start (rehearse-rollback.sh runs this configuration).
# A fresh host has nothing deployed, and that has to be shown, not assumed: a failed ssh, an unmounted
# SSD or an unreadable lock must never read as "fresh", or it would pass both the revision guard and the
# rollback set's checks. The probe answers "fresh", "deployed <commit>", or a named fault; anything
# else, and any ssh failure, refuses.
refuse() { echo "install.sh: $*" >&2; exit 1; }
# shellcheck disable=SC2016  # expanded on the Jetson
PROBE='d=/mnt/ssd/buzz/deploy
mountpoint -q /mnt/ssd || { echo no-ssd; exit 0; }
[ -e "$d" ] || { echo fresh; exit 0; }
c="$(sed -n "s/^BUZZ_COMMIT=//p" "$d/upstream.lock" 2>/dev/null)"
if [ -n "$c" ]; then echo "deployed $c"; else echo unreadable; fi'
rc=0
STATE="$(ssh "$HOST" "$PROBE")" || rc=$?
(( rc == 0 )) || refuse "cannot inspect ${HOST}'s deployment (ssh exited $rc); refusing to install on a guess"
case "$STATE" in
  fresh)       DEPLOYED="" ;;
  "deployed "*) DEPLOYED="${STATE#deployed }"
               [[ "$DEPLOYED" =~ ^[0-9a-f]{40}$ ]] || refuse "${HOST} reports a deployed commit that isn't one: '$DEPLOYED'" ;;
  no-ssd)      refuse "${HOST}'s /mnt/ssd is not mounted; the relay's data lives there" ;;
  unreadable)  refuse "${HOST} has ${REMOTE_ROOT}/deploy but no readable BUZZ_COMMIT in its upstream.lock: a partial or damaged install, not a fresh one" ;;
  *)           refuse "cannot read ${HOST}'s deployment state (got '$STATE')" ;;
esac

# A named rollback set is checked whenever it is given, whether or not the revision changes, so a bad
# set never passes silently.
ROLLBACK=0
if [[ -n "${NOSTROMO_RELAY_ROLLBACK_SET:-}" ]]; then
  SET="${NOSTROMO_RELAY_ROLLBACK_SET%/}"
  [[ -f "$SET/upstream.lock" && -f "$SET/SHA256SUMS" ]] || refuse "rollback set $SET is not a backup set"
  (cd "$SET" && shasum -a 256 -c --quiet SHA256SUMS >/dev/null 2>&1) || refuse "rollback set $SET fails its own checksums"
  SET_COMMIT="$(sed -n 's/^BUZZ_COMMIT=//p' "$SET/upstream.lock")"
  [[ "$SET_COMMIT" == "$BUZZ_COMMIT" ]] \
    || refuse "rollback set was taken from ${SET_COMMIT:0:10}, but upstream.lock pins ${BUZZ_COMMIT:0:10}: pin the set's own revision"
  ! grep -qE 'image: *quay\.io/minio/' "$HERE/buzz/compose.nostromo.yml" \
    || refuse "a rollback keeps the pinned object storage; compose.nostromo.yml names Quay's MinIO, which no longer pulls"
  ROLLBACK=1
fi

if [[ -n "$DEPLOYED" && "$DEPLOYED" != "$BUZZ_COMMIT" ]]; then
  if [[ "${NOSTROMO_RELAY_UPGRADE:-}" == 1 ]]; then
    :
  elif (( ROLLBACK )); then
    echo "rollback: ${DEPLOYED:0:10} -> ${BUZZ_COMMIT:0:10}, restoring set $(basename "$SET")"
  else
    refuse "${HOST} runs ${DEPLOYED:0:10} but upstream.lock pins ${BUZZ_COMMIT:0:10}: that is an upgrade. Use bin/upgrade.sh (or, to roll back, the README's Rollback)."
  fi
fi
FROM="${DEPLOYED:0:10}"; FROM="${FROM:-a fresh host}"
[[ "${2:-}" == "--check" ]] && { echo "install.sh would proceed: $FROM -> ${BUZZ_COMMIT:0:10}"; exit 0; }

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

echo "==> fetching block/buzz deploy/compose/compose.yml at ${BUZZ_COMMIT}"
gh api "repos/block/buzz/contents/deploy/compose/compose.yml?ref=${BUZZ_COMMIT}" \
  -H "Accept: application/vnd.github.raw" > "$STAGE/compose.yml"
actual=$(shasum -a 256 "$STAGE/compose.yml" | awk '{print $1}')
if [[ "$actual" != "$SHA256_COMPOSE_YML" ]]; then
  echo "compose.yml sha256 $actual does not match upstream.lock ($SHA256_COMPOSE_YML); refusing to install" >&2
  exit 1
fi
grep -q "BUZZ_IMAGE=ghcr.io/block/buzz@${BUZZ_IMAGE_INDEX_DIGEST}" "$HERE/buzz/buzz.env" \
  || { echo "buzz.env BUZZ_IMAGE does not match upstream.lock" >&2; exit 1; }

cp "$HERE/buzz/compose.nostromo.yml" "$HERE/buzz/compose.caddy.yml" \
   "$HERE/buzz/buzz.env" "$HERE/buzz/secrets.env.template" "$LOCK" "$STAGE/"
mkdir -p "$STAGE/caddy"
cp "$HERE/caddy/Dockerfile" "$HERE/caddy/Caddyfile" "$STAGE/caddy/"
cp "$HERE/bin/buzzctl" "$HERE/bin/backup.sh" "$HERE/bin/bootstrap-remote.sh" "$STAGE/"
chmod 644 "$STAGE"/compose.yml "$STAGE"/compose.nostromo.yml "$STAGE"/compose.caddy.yml \
  "$STAGE"/buzz.env "$STAGE"/secrets.env.template "$STAGE"/upstream.lock "$STAGE"/caddy/*
chmod 755 "$STAGE"/buzzctl "$STAGE"/backup.sh "$STAGE"/bootstrap-remote.sh

echo "==> syncing to ${HOST}:${REMOTE_ROOT}/deploy"
ssh "$HOST" "mkdir -p ${REMOTE_ROOT}/deploy ${REMOTE_ROOT}/backups && chmod 700 ${REMOTE_ROOT} ${REMOTE_ROOT}/deploy ${REMOTE_ROOT}/backups"
rsync -a "$STAGE/compose.yml" "$STAGE/compose.nostromo.yml" "$STAGE/compose.caddy.yml" \
  "$STAGE/buzz.env" "$STAGE/secrets.env.template" "$STAGE/upstream.lock" "${HOST}:${REMOTE_ROOT}/deploy/"
rsync -a "$STAGE/caddy/" "${HOST}:${REMOTE_ROOT}/deploy/caddy/"
rsync -a "$STAGE/buzzctl" "$STAGE/backup.sh" "$STAGE/bootstrap-remote.sh" "${HOST}:${REMOTE_ROOT}/deploy/"

echo "==> bootstrapping on ${HOST}"
ssh "$HOST" "${REMOTE_ROOT}/deploy/bootstrap-remote.sh"
