#!/usr/bin/env bash
# Take `operator` off campaign-review in the live realm, once. The owner runs it on the Mac, when no Campaign is
# running: docs/runbooks/campaign-control.md. If it stops, it can be run again.
#
#   remove-review-operator.sh COMMIT     the reviewed and merged commit to run, all 40 characters
#
# It asks for the Spark's sudo password, to copy that commit to where only root can change it, and later for the word
# "remove". It takes SquadOps's box for an hour, so that no Campaign can begin while SquadOps still takes a token from
# before the change. It never gives the box back, however it ends: the hold ends by itself.
#
# All that it prints goes to a private log, outside this repository, because it can name people and machines. The
# evidence is another file, in the current folder: the commit, and the lines that prepare-campaign-auth.py marks for it.
set -euo pipefail
[[ "${1:-}" =~ ^[0-9a-f]{40}$ ]] || { echo "usage: remove-review-operator.sh COMMIT (all 40 characters)" >&2; exit 2; }
umask 077
commit=$1 name="operator-removal-$(date +%Y-%m-%d-%H%M%S)"
private="$HOME/.config/nostromo/$name-private.log" evidence="$PWD/$name.txt"
mkdir -p "$HOME/.config/nostromo"
finish() {  # the evidence first: once the window is closed, whatever prints there fails, and that ends this
  trap '' HUP  # for awk
  marked=$(LC_ALL=C awk '{ sub(/\r$/, ""); sub(/.*\r/, "") } sub(/^EVIDENCE  /, "")' "$private")
  [ -z "$marked" ] || printf 'Nostromo at %s\n%s\n' "$commit" "$marked" > "$evidence"
  echo "Private, never to be published: $private"
  [ -z "$marked" ] || echo "The evidence, to publish: $evidence"
}
trap finish EXIT
trap : HUP  # a closed window hangs up more than once. That ends ssh and tee, and this goes on to save the evidence
ssh -t jladd@spark "commit=$commit; $(cat <<'SPARK'
set -euo pipefail
own=$(mktemp -d); clone=$(sudo mktemp -d /var/tmp/nostromo-root.XXXXXX)
trap 'rm -rf "$own"; sudo rm -rf "$clone" || echo "Still on the Spark, and safe to delete: $clone"' EXIT
sudo chmod 755 "$clone"; sudo git -C "$clone" init -q
sudo git -C "$clone" fetch -q --depth 1 https://github.com/backspring-labs/nostromo.git "$commit"
sudo git -C "$clone" checkout -q FETCH_HEAD
# SquadOps's own command line, in the folder its containers were started from. It gets a sign-in of its own here,
# so that one this account already has isn't replaced.
cd "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' squadops-keycloak)"
squadops() { XDG_CONFIG_HOME="$own" TERM=dumb .venv/bin/squadops "$@"; }  # and no colours in what is saved
echo "Nostromo at $commit and SquadOps in $PWD, on $(hostname), $(date)"
SQUADOPS_PASSWORD="$(grep '^SQUADOPS_ADMIN_PASSWORD=' .env | tail -1 | cut -d= -f2-)" squadops login -u squadops-admin --realm squadops-local
squadops box lease acquire --for 1h --reason "maintenance: no Campaign may begin. Let this run out by itself"
ended=0; python3 "$clone/infrastructure/spark/bin/prepare-campaign-auth.py" --remove-operator || ended=$?
echo "SquadOps's box isn't given back. The hold ends by itself within the hour, and nobody should end it sooner."
exit "$ended"
SPARK
)" | tee "$private"; exit  # on this line: bash reads as it goes, and an update may change this file during the wait
