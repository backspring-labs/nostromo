#!/usr/bin/env bash
# Install and start nostromo-comms-watch (B0 health signal; docs/specs/b0-health-signal.md). Runs ON
# the Spark, AS root, once. Later changes to the watcher arrive with a deploy (deploy-spark.sh), then
# `systemctl restart nostromo-comms-watch`.
#
# It prepares, for the service account (mother), without printing any secret:
#   - /opt/nostromo/state/comms, the signal's state;
#   - jetson-watch.key, the key whose only use is the Jetson's forced read-only query (D2). Its public
#     half is printed: install it on the Jetson with install-relay-mentions.sh;
#   - nano's host key in mother's known_hosts, after the owner confirms its fingerprint;
#   - ntfy-topic, a random secret topic (D5). Subscribe to it in the ntfy app: the script says where
#     the topic file is; read it there, as root, rather than from a log.
# Touches nothing else: no crew unit is restarted.
set -euo pipefail
REPO="${NOSTROMO_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
SRC="$REPO/infrastructure/spark/systemd/nostromo-comms-watch.service"
DST=/etc/systemd/system/nostromo-comms-watch.service
SVC=mother
JETSON_HOST="${NOSTROMO_JETSON_HOST:-nano}"
die() { echo "install-comms-watch: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 ]] || die "run as root: sudo $0"
[[ -r "$SRC" ]] || die "missing $SRC: run this from a root-owned clone (docs/runbooks/deployment.md)"
[[ -x "$REPO/infrastructure/spark/bin/comms-watch" ]] || die "comms-watch is missing or not executable"
[[ -x /opt/nostromo/current/infrastructure/spark/bin/comms-watch ]] \
  || die "the deployed release has no comms-watch: merge it, then deploy-spark.sh, then run this"
getent group systemd-journal >/dev/null || die "no systemd-journal group on this host"
HOME_DIR="$(getent passwd "$SVC" | cut -d: -f6)"
SECRETS="$HOME_DIR/.config/nostromo/secrets"
[[ -d "$SECRETS" ]] || die "no $SECRETS: mother's Buzz key lives there, and campaign-watch uses it"

install -d -m 755 -o nostromo -g nostromo /opt/nostromo/state
install -d -m 750 -o "$SVC" -g "$SVC" /opt/nostromo/state/comms

if [[ ! -f "$SECRETS/jetson-watch.key" ]]; then
  sudo -u "$SVC" ssh-keygen -q -t ed25519 -N "" -C "nostromo-comms-watch@spark" -f "$SECRETS/jetson-watch.key"
fi
chmod 600 "$SECRETS/jetson-watch.key"

KNOWN="$HOME_DIR/.ssh/known_hosts"
if ! sudo -u "$SVC" ssh-keygen -F "$JETSON_HOST" -f "$KNOWN" >/dev/null 2>&1; then
  scan="$(ssh-keyscan -t ed25519 "$JETSON_HOST" 2>/dev/null)" || true
  [[ -n "$scan" ]] || die "could not read $JETSON_HOST's host key"
  echo "The Jetson's host key, as seen from here:"
  ssh-keygen -lf - <<<"$scan"
  echo "Compare it with what the Jetson says:  ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub  (on nano)"
  read -r -p "Same fingerprint? [y/N] " ok
  [[ "$ok" == y || "$ok" == Y ]] || die "host key not confirmed; nothing trusted"
  install -d -m 700 -o "$SVC" -g "$SVC" "$HOME_DIR/.ssh"
  printf '%s\n' "$scan" >> "$KNOWN"
  chown "$SVC:$SVC" "$KNOWN"; chmod 600 "$KNOWN"
fi

if [[ ! -f "$SECRETS/ntfy-topic" ]]; then
  umask 077
  printf 'nostromo-%s\n' "$(openssl rand -hex 16)" > "$SECRETS/ntfy-topic"
  chown "$SVC:$SVC" "$SECRETS/ntfy-topic"
fi
chmod 600 "$SECRETS/ntfy-topic"

install -m 644 "$SRC" "$DST"
systemctl daemon-reload
systemctl enable nostromo-comms-watch
systemctl restart nostromo-comms-watch
sleep 3
echo "nostromo-comms-watch: $(systemctl is-active nostromo-comms-watch)"
journalctl -u nostromo-comms-watch -n 10 --no-pager -o cat
echo
echo "Next, within 10 min, on the Jetson. Copy the two files there first, without a clone"
echo "(infrastructure/jetson/README.md, \"The Spark's read path\"), then:"
echo "  sudo bash /root/relay-mentions/infrastructure/jetson/bin/install-relay-mentions.sh '$(cat "$SECRETS/jetson-watch.key.pub")'"
echo "Then subscribe to the ntfy topic in $SECRETS/ntfy-topic (read it there as root: sudo cat it)."
