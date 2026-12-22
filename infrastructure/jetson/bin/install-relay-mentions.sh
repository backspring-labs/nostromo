#!/usr/bin/env bash
# Install the Spark's one read path to the relay (B0 health signal, D2; docs/specs/b0-health-signal.md).
# Runs ON the Jetson, AS root. The repo is never cloned there: copy this file and the query beside it, at
# the merged commit, into a directory only root can write, and check their sums. The commands are in
# infrastructure/jetson/README.md, "The Spark's read path". Then:
#
#   sudo bash /root/relay-mentions/infrastructure/jetson/bin/install-relay-mentions.sh '<ssh-ed25519 public key line>'
#
# The key line is the one install-comms-watch.sh printed on the Spark. It creates:
#   - the account `nostromo-watch`: no password, and one authorized key, whose only command is the
#     fixed query (`restrict`: no shell, pty, or forwarding);
#   - /usr/local/sbin/nostromo-relay-mentions, root-owned: the fixed read-only query;
#   - one sudoers line letting that account run that file, and nothing else, as root (the query runs
#     through `docker exec`, and the docker group would be root by another name).
# Nothing in the relay's database changes: no role, no grant (see the query's header for why).
set -euo pipefail
REPO="${NOSTROMO_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
KEYLINE="${1:-}"
ACCOUNT=nostromo-watch
QUERY=/usr/local/sbin/nostromo-relay-mentions
SUDOERS=/etc/sudoers.d/nostromo-watch
die() { echo "install-relay-mentions: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 ]] || die "run as root"
[[ "$KEYLINE" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [^\ ]+)?$ ]] || die "pass the one ssh-ed25519 public key line from the Spark"
[[ -r "$REPO/infrastructure/jetson/bin/nostromo-relay-mentions" ]] || die "nostromo-relay-mentions isn't beside this script: copy both (infrastructure/jetson/README.md)"

id "$ACCOUNT" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/sh "$ACCOUNT"
passwd -l "$ACCOUNT" >/dev/null
install -m 755 -o root -g root "$REPO/infrastructure/jetson/bin/nostromo-relay-mentions" "$QUERY"

HOME_DIR="$(getent passwd "$ACCOUNT" | cut -d: -f6)"
install -d -m 700 -o "$ACCOUNT" -g "$ACCOUNT" "$HOME_DIR/.ssh"
printf 'restrict,command="sudo -n %s" %s\n' "$QUERY" "$KEYLINE" > "$HOME_DIR/.ssh/authorized_keys"
chown "$ACCOUNT:$ACCOUNT" "$HOME_DIR/.ssh/authorized_keys"; chmod 600 "$HOME_DIR/.ssh/authorized_keys"

tmp="$(mktemp)"
printf '%s ALL=(root) NOPASSWD: %s\n' "$ACCOUNT" "$QUERY" > "$tmp"
visudo -cf "$tmp" >/dev/null || { rm -f "$tmp"; die "the sudoers line did not validate"; }
install -m 440 -o root -g root "$tmp" "$SUDOERS"; rm -f "$tmp"

echo "installed: $ACCOUNT, $QUERY, $SUDOERS"
echo "Check from the Spark (as mother):  echo <a crew pubkey> | ssh -i ~/.config/nostromo/secrets/jetson-watch.key $ACCOUNT@$(hostname -s)"
