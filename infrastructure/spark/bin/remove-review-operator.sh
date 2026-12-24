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
# All that the Spark shows goes to a private log, outside this repository, because it can name people and machines. The
# evidence is another file, in the current folder: the commit, and the lines that prepare-campaign-auth.py signs for it.
# Everything that the Spark shows comes down one terminal, so the key made here for each run is what tells those lines from
# any other program's, and from keys pressed meanwhile. Only that program is given it. It's no secret from someone who is
# on the Spark already. Both files are saved as the lines arrive, so that closing the window costs none that has.
set -euo pipefail
[[ "${1:-}" =~ ^[0-9a-f]{40}$ ]] || { echo "usage: remove-review-operator.sh COMMIT (all 40 characters)" >&2; exit 2; }
umask 077
key=$(openssl rand -hex 32)
commit=$1 name="operator-removal-$(date +%Y-%m-%d-%H%M%S)"
private="$HOME/.config/nostromo/$name-private.log" evidence="$PWD/$name.txt"
mkdir -p "$HOME/.config/nostromo"
touch "$private" "$evidence"; rm "$evidence"  # unless both can be saved, nothing is begun
publishable() {  # a key pressed meanwhile stands before the next line, so only what follows a line's last return counts
  local line sum n last=0 r=$'\r' whole=yes
  while IFS= read -r line; do
    line=${line%$r} line=${line##*$r}
    [[ $line == "EVIDENCE  "* ]] || continue
    line=${line#EVIDENCE  } sum=${line%%  *} line=${line#*  } n=${line%%  *}
    # the number is read only once the line is known to be that program's
    if ! [[ $sum =~ ^[0-9a-f]{16}$ && $(printf %s "$key  $line" | shasum -a 256) == "$sum"* ]] || (( n <= last )); then whole=no; continue; fi
    (( n == last + 1 )) || whole=no
    last=$n
    { [ -s "$evidence" ] || echo "Nostromo at $commit"; printf '%s\n' "${line#*  }"; } >> "$evidence" || whole=no
  done  # to the end in any case, because the log and the screen would stop with it
  [ "$whole" = yes ] || { echo "The evidence may not be whole: a line marked for it was damaged, missing, not its own, or not saved."; return 1; }
}
on_the_spark=$(cat <<'SPARK'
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
ended=0; EVIDENCE_KEY="$key" python3 "$clone/infrastructure/spark/bin/prepare-campaign-auth.py" --remove-operator || ended=$?
echo "SquadOps's box isn't given back. The hold ends by itself within the hour, and nobody should end it sooner."
exit "$ended"
SPARK
)
{  # bash reads all of this before it runs any, because an update may change this file during the wait
  trap '' TTOU  # else a bash whose window is closed leaves ssh stopped, and the Spark's side running
  ended=0  # and cat shows it all, because a window that is paused holds up whatever writes to it
  # A Mac that nobody touches falls asleep within minutes, and can lose the connection that way.
  caffeinate -i ssh -t jladd@spark "commit=$commit key=$key; $on_the_spark" | { tee "$private" /dev/fd/3 3>&1 >&4 | publishable; } 4>&1 | cat || ended=$?
  echo "Private, never to be published: $private"
  [ ! -e "$evidence" ] || echo "The evidence, to publish: $evidence"
  exit "$ended"
}
