#!/usr/bin/env bash
# Install and start nostromo-work, the crew's durable work record (docs/runbooks/work-record.md). Runs ON
# the Spark, AS root, from a root-owned clone:
#
#   install-work-record.sh APP_ID INSTALLATION_ID KEY.pem    the first time, or with a new key
#   install-work-record.sh                                   again, for a changed unit file or a new role
#
# It makes the service account nostromo-work, and gives it the App's key. Then it asks GitHub what the App can
# do, and starts nothing unless that is: write issues in this repository. No crew unit is restarted. Later
# changes to the service's code arrive with a deploy.
set -euo pipefail
REPO="${NOSTROMO_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
CONFIG=/etc/nostromo/work.json
SECRET=/etc/nostromo/work/github-app.pem
SVC=nostromo-work
die() { echo "install-work-record: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 ]] || die "run as root: sudo $0"
if [[ $# == 0 ]]; then
  [[ -s "$CONFIG" && -s "$SECRET" ]] || die "the first time, name the App: $0 APP_ID INSTALLATION_ID KEY.pem"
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
install -d -m 700 -o "$SVC" -g nostromo /etc/nostromo/work
[[ $# == 0 ]] || install -m 600 -o "$SVC" -g nostromo "$3" "$SECRET"

# Who calls is told by the kernel: each crew role by its own account, and the owner by the one that the
# campaign broker knows. Nobody else is admitted, the supervisor included.
python3 - "$REPO/crew/manifest.yaml" "$CONFIG" "$SECRET" "${@:1:2}" <<'PY'
import json, os, pathlib, pwd, sys
import yaml
manifest, config, secret, *app = sys.argv[1:]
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
app = app or [str(json.loads(pathlib.Path(config).read_text())[k]) for k in ("app_id", "installation_id")]
new = pathlib.Path(config + ".new")
new.write_text(json.dumps({"repository": "backspring-labs/nostromo", "app_id": int(app[0]), "installation_id": int(app[1]),
                           "key_file": secret, "journal": "/var/lib/nostromo-work/work.sqlite3",
                           "socket": "/run/nostromo-work/work.sock", "callers": callers}, indent=2) + "\n")
new.chmod(0o644)
os.replace(new, config)
print("admitted: " + ", ".join(sorted(callers.values())))
PY

runuser -u "$SVC" -- /usr/bin/python3 -I -B "$REPO/infrastructure/spark/bin/work-service" --check \
  || die "the App isn't as docs/runbooks/work-record.md sets it. Correct it, then run this again. Nothing was started"

install -m 644 "$REPO/infrastructure/spark/systemd/48-nostromo-release.rules" /etc/polkit-1/rules.d/
install -m 644 "$REPO/infrastructure/spark/systemd/nostromo-work.service" /etc/systemd/system/nostromo-work.service
systemctl daemon-reload
systemctl enable "$SVC"
systemctl restart "$SVC"
sleep 3
systemctl is-active --quiet "$SVC" || { journalctl -u "$SVC" -n 20 --no-pager -o cat; die "$SVC did not stay up"; }
echo "$SVC: active"
if [[ $# == 3 ]]; then
  rm -f -- "$3"
  echo "The key is in $SECRET, and $3 is deleted. Delete the copy on the Mac as well."
fi
