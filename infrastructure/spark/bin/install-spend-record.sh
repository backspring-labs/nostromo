#!/usr/bin/env bash
# Install and start nostromo-spend@<role>.timer for each metered role. Runs ON the Spark, AS root, once.
# Later changes to spend-record itself arrive with a deploy (deploy-spark.sh).
#
# Touches nothing else: no crew unit is restarted, and no log is changed.
set -euo pipefail
# The tree this script runs from: a root-owned clone, never /opt/nostromo (docs/runbooks/deployment.md).
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
UNITS="$REPO/infrastructure/spark/systemd"
die() { echo "install-spend-record: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 ]] || die "run as root: sudo $0"
[[ -r "$UNITS/nostromo-spend@.service" && -r "$UNITS/nostromo-spend@.timer" ]] || die "missing units in $UNITS"
[[ -x /opt/nostromo/nostromo-src/infrastructure/spark/bin/spend-record ]] \
  || die "the deployed release has no spend-record: deploy first (deploy-spark.sh)"
# Two assignments, so that a failure stops the script: in a here-string it would be read as "no roles".
METERED="$("$REPO/infrastructure/spark/bin/spend-record" roles)"
read -ra ROLES <<< "$METERED"
[[ ${#ROLES[@]} -gt 0 ]] || die "the manifest has no metered role"
for role in "${ROLES[@]}"; do id -u "$role" >/dev/null 2>&1 || die "no such user: $role"; done

install -d -m 755 -o nostromo -g nostromo /opt/nostromo/state /opt/nostromo/state/spend
install -m 644 "$UNITS/nostromo-spend@.service" "$UNITS/nostromo-spend@.timer" /etc/systemd/system/
systemctl daemon-reload
for role in "${ROLES[@]}"; do
  install -d -m 2750 -o "$role" -g nostromo "/opt/nostromo/state/spend/$role"
  systemctl start "nostromo-spend@$role.service"   # the first reading, and a failure shows here
  systemctl enable --now "nostromo-spend@$role.timer"
done
runuser -u nostromo -- /opt/nostromo/nostromo-src/infrastructure/spark/bin/spend-record show
