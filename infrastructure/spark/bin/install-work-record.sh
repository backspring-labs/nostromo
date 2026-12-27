#!/usr/bin/env bash
# Install and start nostromo-work, the crew's durable work record (docs/runbooks/work-record.md). Runs ON
# the Spark, AS root, from a root-owned clone:
#
#   install-work-record.sh APP_ID INSTALLATION_ID KEY.pem    the first time, or with a new key
#   install-work-record.sh                                   again, for a changed unit file or a new role
#
# It makes the service account nostromo-work. The key and the settings are put beside the ones in use, and GitHub is
# asked what the App can do with those. Only if that is to write issues in this repository, and nothing else, are
# they put in use, with one rename: the settings name their key. Until then, and if the service doesn't stay up
# with them, what was installed before stays in use, and no restart or deploy can pick up the rest. No crew unit
# is restarted. Later changes to the service's code arrive with a deploy.
set -euo pipefail
REPO="${NOSTROMO_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
CONFIG=/etc/nostromo/work.json
KEYS=/etc/nostromo/work
UNIT=/etc/systemd/system/nostromo-work.service
SVC=nostromo-work
die() { echo "install-work-record: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 ]] || die "run as root: sudo $0"
if [[ $# == 0 ]]; then
  [[ -s "$CONFIG" ]] || die "the first time, name the App: $0 APP_ID INSTALLATION_ID KEY.pem"
elif [[ $# == 3 && "$1" =~ ^[0-9]+$ && "$2" =~ ^[0-9]+$ ]]; then
  [[ -f "$3" && ! -L "$3" ]] || die "there is no key file $3"
  openssl rsa -in "$3" -check -noout >/dev/null 2>&1 || die "$3 isn't a private key"
else
  die "usage: $0 [APP_ID INSTALLATION_ID KEY.pem]"
fi
[[ -x /opt/nostromo/current/infrastructure/spark/bin/work-service ]] \
  || die "the deployed release has no work-service: merge it, then deploy-spark.sh, then run this"
[[ -r /etc/nostromo/campaign-broker.json ]] || die "no /etc/nostromo/campaign-broker.json, which says who the owner is here"
getent group nostromo >/dev/null || die "no nostromo group on this host"

if ! id "$SVC" >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin --gid nostromo "$SVC"
fi
[[ "$(id -nG "$SVC")" == nostromo ]] || die "$SVC is in other groups than nostromo: $(id -nG "$SVC")"
# Root's own folders: the service account reads its key there, and can put nothing in root's way.
install -d -m 711 -o root -g root "$KEYS"
STAGE="$(mktemp -d /etc/nostromo/installing.XXXXXX)"
KEY=""
trap 'rm -rf -- "$STAGE"; [[ -z "$KEY" ]] || grep -qsF "\"$KEY\"" "$CONFIG" || rm -f -- "$KEY"' EXIT  # a key that isn't in use
chmod 755 "$STAGE"
if [[ $# == 3 ]]; then
  KEY="$KEYS/app-$1-$(sha256sum <"$3" | cut -c1-12).pem"  # named by what it is, so that no other key is ever replaced
  install -m 600 -o "$SVC" -g nostromo "$3" "$KEY"
fi

# Who calls is told by the kernel: each crew role by its own account, and the owner by the one that the
# campaign broker knows. Nobody else is admitted, the supervisor included.
python3 - "$REPO/crew/manifest.yaml" "$CONFIG" "$STAGE/work.json" "$KEY" "${@:1:2}" <<'PY'
import json, os, pathlib, pwd, sys
import yaml
manifest, config, new, key, *app = sys.argv[1:]
broker = json.loads(pathlib.Path("/etc/nostromo/campaign-broker.json").read_text())["callers"]
owners = [uid for uid, role in broker.items() if role == "owner"]
if len(owners) != 1 or int(owners[0]) < 1000:
    raise SystemExit("install-work-record: expected exactly one owner in campaign-broker.json, and not a system account")
callers = {owners[0]: "owner"}
for role in yaml.safe_load(pathlib.Path(manifest).read_text())["agents"]:
    try:
        uid = str(pwd.getpwnam(role).pw_uid)
    except KeyError:
        print(f"no account for {role} here, so it isn't admitted")
        continue
    if callers.setdefault(uid, role) != role:
        raise SystemExit(f"install-work-record: {role} and {callers[uid]} have the same account")
if not app:
    now = json.loads(pathlib.Path(config).read_text())
    key, *app = [str(now[k]) for k in ("key_file", "app_id", "installation_id")]
new = pathlib.Path(new)
new.write_text(json.dumps({"repository": "backspring-labs/nostromo", "app_id": int(app[0]), "installation_id": int(app[1]),
                           "key_file": key, "journal": "/var/lib/nostromo-work/work.sqlite3",
                           "socket": "/run/nostromo-work/work.sock", "callers": callers}, indent=2) + "\n")
new.chmod(0o644)
print("admitted: " + ", ".join(sorted(callers.values())))
PY

runuser -u "$SVC" -- /usr/bin/python3 -I -B "$REPO/infrastructure/spark/bin/work-service" --check --config "$STAGE/work.json" || {
  code=$?
  [[ $code != 75 ]] || die "GitHub gave no usable answer, so nothing was checked and nothing was changed. Run this again. If it says 401, the key or the App ID is wrong"
  [[ $code == 1 ]] || die "the check was cut off, so nothing was changed. Run this again"
  die "the App isn't as docs/runbooks/work-record.md sets it. Nothing was changed. Correct it, then run this again"
}

# From here on it is right. What is in use now comes back if the service doesn't stay up.
for old in "$CONFIG" "$UNIT"; do
  [[ ! -e "$old" ]] || cp -p -- "$old" "$STAGE/$(basename "$old").before"
done
back() {
  journalctl -u "$SVC" -n 20 --no-pager -o cat || true
  for old in "$CONFIG" "$UNIT"; do
    if [[ -e "$STAGE/$(basename "$old").before" ]]; then
      mv -f -- "$STAGE/$(basename "$old").before" "$old"
    else
      systemctl disable --now "$SVC" || true
      rm -f -- "$old"
    fi
  done
  systemctl daemon-reload || true
  [[ -e "$CONFIG" && -e "$UNIT" ]] || die "$SVC did not stay up. It isn't installed now"
  systemctl restart "$SVC" || true
  sleep 3
  die "$SVC did not stay up. What was installed before is in use again, and $SVC is $(systemctl is-active "$SVC" || true)"
}
install -m 644 "$REPO/infrastructure/spark/systemd/48-nostromo-release.rules" /etc/polkit-1/rules.d/
install -m 644 "$REPO/infrastructure/spark/systemd/nostromo-work.service" "$UNIT"
mv -f -- "$STAGE/work.json" "$CONFIG"
systemctl daemon-reload || back
systemctl enable "$SVC" || back
systemctl restart "$SVC" || back
sleep 3
systemctl is-active --quiet "$SVC" || back
echo "$SVC: active"

# Its posts in Buzz. The record doesn't depend on them, so nothing of it is taken back if they fail.
install -m 644 "$REPO/infrastructure/spark/systemd/nostromo-work-posts.service" "$REPO/infrastructure/spark/systemd/nostromo-work-posts.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nostromo-work-posts.timer
if systemctl start nostromo-work-posts.service; then
  echo "nostromo-work-posts: every minute"
else
  journalctl -u nostromo-work-posts -n 5 --no-pager -o cat || true
  echo "nostromo-work-posts: the first try FAILED, and it is tried again every minute. The work record itself is in use" >&2
fi

USED="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["key_file"])' "$CONFIG")"
find "$KEYS" -mindepth 1 -maxdepth 1 -name '*.pem' ! -path "$USED" -delete  # an earlier App's or an earlier key
if [[ $# == 3 ]]; then
  rm -f -- "$3"
  echo "The key is in $KEY, and $3 is deleted. Delete the copy on the Mac as well."
fi
