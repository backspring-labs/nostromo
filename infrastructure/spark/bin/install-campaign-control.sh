#!/usr/bin/env bash
# Reviewed root step, ON the Spark. Never installs or grants a sudoers exception to an agent.
# Usage: sudo bash "$C/infrastructure/spark/bin/install-campaign-control.sh" "$C" /path/to/owner-staging
#   where "$C" is a root-owned clone at the reviewed commit, never /opt/nostromo (docs/runbooks/deployment.md)
set -euo pipefail
REPO="${1:?usage: install-campaign-control.sh REPO STAGING}"
STAGING="${2:?usage: install-campaign-control.sh REPO STAGING}"
[[ $(id -u) == 0 ]] || { echo "run as root; no changes made" >&2; exit 1; }
[[ -f "$STAGING/config.json" ]] || { echo "prepare-campaign-auth.py must succeed first" >&2; exit 1; }
# The key each client will have after this, staged or already installed, has to be the one that preparation checked
# against the realm. With another, the broker couldn't sign in.
python3 - "$STAGING" <<'PY'
import json, pathlib, subprocess, sys
staging=pathlib.Path(sys.argv[1])
clients=json.loads((staging/'config.json').read_text())['clients']
for role in ('control','review','read','deploy','verify'):
    key=staging/(role+'.pem')
    if not key.is_file():
        key=pathlib.Path('/etc/nostromo/secrets/campaign-'+role+'.pem')
    pem=subprocess.run(['openssl','pkey','-in',str(key),'-pubout'],capture_output=True,text=True).stdout
    public=''.join(line for line in pem.splitlines() if not line.startswith('---'))
    if not public or public!=clients.get(role,{}).get('public_key'):
        raise SystemExit(f"config.json wasn't prepared with the key at {key}. Run prepare-campaign-auth.py again; no changes made")
PY
getent group nostromo >/dev/null
OWNER_USER="$(python3 - "$STAGING/config.json" <<'PY'
import json, pathlib, pwd, sys
c=json.loads(pathlib.Path(sys.argv[1]).read_text())
owners=[int(uid) for uid,role in c['callers'].items() if role=='owner']
if len(owners)!=1 or owners[0]<1000:
    raise SystemExit('expected exactly one non-root owner UID')
print(pwd.getpwuid(owners[0]).pw_name)
PY
)"
# The owner is a socket caller too. A fresh login picks up this supplementary group.
usermod -aG nostromo "$OWNER_USER"
if ! id nostromo-broker >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin --gid nostromo nostromo-broker
fi
for forbidden in sudo docker adm; do
  if id -nG nostromo-broker | tr ' ' '\n' | grep -qx "$forbidden"; then
    echo "refusing broker with privileged group $forbidden" >&2; exit 1
  fi
done
install -d -m 755 /etc/nostromo
install -d -m 700 -o nostromo-broker -g nostromo /etc/nostromo/secrets
install -d -m 755 -o nostromo-broker -g nostromo /var/lib/nostromo-campaign-broker
python3 - <<'PY'
import datetime, os, pathlib, sqlite3
path=pathlib.Path('/var/lib/nostromo-campaign-broker/control.sqlite3')
if path.exists():
    os.umask(0o077)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup=path.with_name('control.pre-upgrade-'+stamp+'.sqlite3')
    source=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)
    destination=sqlite3.connect(backup)
    source.backup(destination)
    destination.close(); source.close()
    print('Saved campaign state backup: '+str(backup))
PY
# Code, entry points, campaignctl and the runbooks are not copied here. They are root-owned links
# into /opt/nostromo/current, made once by install-release-deploy.py, and nostromo-release.py
# deploys them (docs/runbooks/deployment.md). Copying through those links would write into a
# read-only release, so refuse until they exist.
[[ -L /usr/local/lib/nostromo/campaigns ]] \
  || { echo "run install-release-deploy.py first: campaign code is deployed as a release" >&2; exit 1; }
for role in ripley dallas; do
  install -d -m 700 -o "$role" -g "$role" "/home/$role/.local/state/nostromo-reviews"
done
for role in control review read deploy verify; do
  if [[ -f "$STAGING/$role.pem" ]]; then
    install -m 600 -o nostromo-broker -g nostromo "$STAGING/$role.pem" "/etc/nostromo/secrets/campaign-$role.pem"
  fi
  [[ -s "/etc/nostromo/secrets/campaign-$role.pem" ]] || { echo "missing key for $role" >&2; exit 1; }
done
python3 - "$STAGING/config.json" "$REPO/crew/manifest.yaml" <<'PY'
import json, pathlib, sys
c=json.loads(pathlib.Path(sys.argv[1]).read_text())
for principal, client in c['clients'].items():
    client['key_file']='/etc/nostromo/secrets/campaign-'+principal+'.pem'
# Read the same flat manifest fields as the role launcher; no provider credential is copied.
agents={}; role=None
for line in pathlib.Path(sys.argv[2]).read_text().splitlines():
    if line.startswith('  ') and not line.startswith('   ') and line.strip().endswith(':'):
        role=line.strip()[:-1]; agents.setdefault(role,{})
    elif role and line.startswith('    ') and ':' in line and not line.lstrip().startswith('#'):
        key,value=line.strip().split(':',1); agents[role][key]=value.strip().strip("'")
expected={'ripley':('openai','gpt-5.6-sol'),'dallas':('anthropic','claude-opus-5-5')}
for role,(provider,model) in expected.items():
    if (agents[role].get('review_provider'),agents[role].get('review_model'))!=(provider,model):
        raise SystemExit('review worker model differs from manifest; refuse installation')
c['review_auth_tags']={r:agents[r]['buzz_auth_tag'] for r in expected}
c['review_personas']={r:'/usr/local/share/nostromo/campaign-'+r+'.md' for r in expected}
c['automation_enabled']=True
c['launch_enabled']=True
p=pathlib.Path('/etc/nostromo/campaign-broker.json')
p.write_text(json.dumps(c,indent=2)+'\n')
p.chmod(0o644)
PY
install -m 644 "$REPO/infrastructure/spark/systemd/50-nostromo-campaign-window.rules" /etc/polkit-1/rules.d/
for name in nostromo-campaign-broker.service nostromo-campaign-watch.service nostromo-campaign-window.service nostromo-campaign-window.timer nostromo-campaign-review@.service nostromo-campaign-review@.timer nostromo-campaign-advance.service nostromo-campaign-advance.timer nostromo-campaign-launch.service nostromo-campaign-launch.timer; do
  install -m 644 "$REPO/infrastructure/spark/systemd/$name" /etc/systemd/system/
done
for role in mother brett lambert; do
  install -d -m 755 "/etc/systemd/system/nostromo@$role.service.d"
  install -m 644 "$REPO/infrastructure/spark/systemd/20-campaign-window.conf" "/etc/systemd/system/nostromo@$role.service.d/20-campaign-window.conf"
done
systemctl daemon-reload
systemctl enable --now nostromo-campaign-broker.service nostromo-campaign-window.timer nostromo-campaign-watch.service
# A changed unit or config must reach running daemons, including when they were already active.
systemctl restart nostromo-campaign-broker.service nostromo-campaign-watch.service
systemctl enable --now nostromo-campaign-advance.timer nostromo-campaign-review@ripley.timer nostromo-campaign-review@dallas.timer
systemctl enable --now nostromo-campaign-launch.timer
systemctl is-active nostromo-campaign-broker.service nostromo-campaign-window.timer nostromo-campaign-watch.service
echo "Installed. Existing crew services need no restart; the startup condition applies at their next start."
echo "Verify the socket's role refusals before approving any definition or starting a campaign."
