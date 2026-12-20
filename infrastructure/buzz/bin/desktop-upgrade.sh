#!/usr/bin/env bash
# Upgrade Buzz Desktop on the owner's Mac: verified before it replaces anything, reversible after.
#
#   desktop-upgrade.sh prepare <version>      download, check the digest, verify the app inside the
#                                             image. Changes nothing; Buzz may stay open.
#   desktop-upgrade.sh install <version>      quit that app, back up app and data, swap in the verified
#                                             app, relaunch, verify.
#   desktop-upgrade.sh verify [legacy|1.0]    the installed app is Block's and no agent came back. Works
#                                             after any update path, the in-app updater included.
#   desktop-upgrade.sh rollback [legacy|1.0]  quit it, restore the previous app and data from the latest
#                                             backup, relaunch, verify. Moves the current copy aside.
#   desktop-upgrade.sh line <version>         print the app, repository and paths a version resolves to.
#
# Two apps (desktop-common.sh): a 0.x version is the legacy app (block/buzz, /Applications/Buzz.app),
# a 1.x version is Buzz 1.0 (block/buzz-app, /Applications/Buzz 1.0.app). Each is backed up and rolled
# back on its own and neither touches the other, so the legacy app stays the fallback while 1.0 is
# proved. verify and rollback default to legacy, as before.
#
# Why not the in-app Update button: it is sound — it checks a minisign key built into the installed
# app — but it replaces the only working copy and leaves nothing to roll back to, and releases migrate
# data on first launch, so a rollback needs the old app AND the pre-upgrade data. Buzz 1.0 updates
# itself from its stable feed; `verify 1.0` afterwards still checks what was installed.
#
# The trust anchor is Apple, not GitHub: the app must be signed by Block's Team ID and notarized.
# The GitHub digest comes from the same place as the download, so it proves only that the bytes
# arrived intact. It is still worth having: it is the hash docs/source-baseline.md records.
#
# Quitting uses SIGTERM, not an AppleScript quit. AppleScript would need a one-time Automation grant
# ("Terminal wants to control Buzz"), which blocks unattended. The legacy app handles SIGTERM with the
# same shutdown as Cmd-Q — terminals, managed agents, mesh — (desktop/src-tauri/src/shutdown.rs,
# install_signal_handler, desktop-v0.5.24); Buzz 1.0's handling of it has not been read. The script
# never escalates to SIGKILL: an app that will not exit may be mid-write, and a person should look.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/desktop-common.sh"

TEAM_ID=EYF346PHUG      # Block, Inc.
WORK="$HOME/.nostromo/buzz-desktop"
SETTLE="${BUZZ_VERIFY_SETTLE:-30}"   # seconds after launch before looking for provisioned agents
MNT=""

die() { echo "error: $*" >&2; exit 1; }
say() { echo "== $*"; }
sha() { shasum -a 256 "$1" | cut -d' ' -f1; }
stamp() { date -u +%Y%m%dT%H%M%SZ; }
plist() { /usr/libexec/PlistBuddy -c "Print :$2" "$1/Contents/Info.plist" 2>/dev/null; }  # not `defaults`: cfprefsd caches
installed_version() { plist "$BUZZ_APP" CFBundleShortVersionString || echo none; }
newer() { python3 -c 'import sys; v=lambda s: tuple(int(x) for x in s.split("."))
sys.exit(0 if sys.argv[2] == "none" or v(sys.argv[1]) > v(sys.argv[2]) else 1)' "$1" "$2"; }
asset_name() {
  case "$(uname -m)" in arm64) echo "Buzz_$1_aarch64.dmg" ;; x86_64) echo "Buzz_$1_x64.dmg" ;; *) die "unknown arch $(uname -m)" ;; esac
}

set_line() {  # legacy | 1.0: the app, its repository, and its own backups
  buzz_line "$1" || exit 2
  REPO="$BUZZ_REPO"
  case "$BUZZ_LINE" in
    legacy) BACKUPS="$HOME/.nostromo/backups/buzz-desktop" ;;
    1.0)    BACKUPS="$HOME/.nostromo/backups/buzz-desktop-1.0" ;;
  esac
}
line_of() {  # version -> line
  case "$1" in 0.*) echo legacy ;; 1.*) echo 1.0 ;; *) die "no Buzz line for version $1" ;; esac
}
tag() { echo "$BUZZ_TAG_PREFIX$1"; }
# Buzz 1.0 also keeps a federated-session directory beside its support directory.
extra_data() { [[ "$BUZZ_LINE" == 1.0 ]] && echo "$HOME/Library/Application Support/.$BUZZ_BUNDLE_ID.federated-session"; return 0; }

detach() { [[ -n "$MNT" ]] && { hdiutil detach -quiet "$MNT" 2>/dev/null; rmdir "$MNT" 2>/dev/null; }; MNT=""; }
trap detach EXIT
mount_dmg() {
  MNT="$(mktemp -d /tmp/buzz-dmg.XXXXXX)"
  hdiutil attach -nobrowse -readonly -noautoopen -quiet -mountpoint "$MNT" "$1" || die "cannot mount $1"
  # Both lines' images name the app Buzz.app. That's why 1.0 is copied to its own path, never dragged.
  [[ -d "$MNT/Buzz.app" ]] || die "$1 holds no Buzz.app"
}

verify_app() {  # app [expected-version]
  local app="$1" want="${2:-}" got team assess
  [[ "$(plist "$app" CFBundleIdentifier)" == "$BUZZ_BUNDLE_ID" ]] || die "$app is not $BUZZ_BUNDLE_ID"
  got="$(plist "$app" CFBundleShortVersionString)"
  [[ -z "$want" || "$got" == "$want" ]] || die "$app is version $got, expected $want"
  codesign --verify --deep --strict "$app" 2>/dev/null || die "$app: code signature does not verify"
  team="$(codesign -dv "$app" 2>&1 | sed -n 's/^TeamIdentifier=//p')"
  [[ "$team" == "$TEAM_ID" ]] || die "$app: signed by team '$team', expected $TEAM_ID (Block, Inc.)"
  assess="$(spctl -a -t exec -vv "$app" 2>&1)" || die "$app: Gatekeeper rejects it: $assess"
  grep -q 'source=Notarized Developer ID' <<<"$assess" || die "$app: not notarized: $assess"
  echo "   $got  signed by $team, notarized, Gatekeeper accepts  ($app)"
}

quit_buzz() {
  buzz_running || return 0
  local pid i rc=0
  pid="$(pgrep -f "${BUZZ_RUNNING_RE}${BUZZ_MAIN_EXE}( |\$)")" || rc=$?
  case $rc in
    0) pid="$(head -1 <<<"$pid")" ;;
    1) die "Buzz processes are running but no $BUZZ_MAIN_EXE to ask: $(pgrep -fl "$BUZZ_RUNNING_RE")" ;;
    *) die "cannot inspect processes (pgrep exited $rc); not quitting anything" ;;
  esac
  say "quitting $BUZZ_APP (pid $pid) — anything unsent in the app is lost"
  kill -TERM "$pid"
  for i in $(seq 1 30); do buzz_running || { echo "   exited after ${i}s"; return 0; }; sleep 1; done
  die "Buzz did not exit within 30s; not force-killing it. Still running: $(pgrep -fl "$BUZZ_RUNNING_RE" | tr '\n' ' ')"
}

launch_buzz() {
  local i
  say "launching $BUZZ_APP"
  open "$BUZZ_APP"
  for i in $(seq 1 20); do buzz_running && return 0; sleep 1; done
  die "Buzz did not start within 20s"
}

cmd_prepare() {
  local ver="$1" asset dir dmg digest have
  asset="$(asset_name "$ver")"; dir="$WORK/$ver"; dmg="$dir/$asset"
  have="$(installed_version)"
  newer "$ver" "$have" || die "installed is $have and $ver is not newer (going back is 'rollback')"
  digest="$(gh release view "$(tag "$ver")" -R "$REPO" --json assets -q ".assets[] | select(.name==\"$asset\") | .digest")"
  [[ "$digest" == sha256:* ]] || die "$(tag "$ver") publishes no sha256 digest for $asset"
  digest="${digest#sha256:}"
  mkdir -p "$dir"
  if [[ ! -f "$dmg" || "$(sha "$dmg")" != "$digest" ]]; then
    say "downloading $asset"
    gh release download "$(tag "$ver")" -R "$REPO" -p "$asset" -D "$dir" --clobber
  fi
  [[ "$(sha "$dmg")" == "$digest" ]] || die "$asset does not match GitHub's digest $digest"
  echo "   sha256 $digest matches GitHub's digest"
  if [[ "$BUZZ_LINE" == 1.0 ]]; then
    # buzz-app also publishes SHA256SUMS. It comes from the same release, so it is a consistency check,
    # not a second trust anchor.
    gh release download "$(tag "$ver")" -R "$REPO" -p SHA256SUMS -D "$dir" --clobber
    grep -qE "^$digest  (\./)?$asset\$" "$dir/SHA256SUMS" || die "$asset's digest is not the one in the release's SHA256SUMS"
    echo "   and agrees with the release's SHA256SUMS"
  fi
  say "verifying the app inside the image, before anything is replaced"
  mount_dmg "$dmg"; verify_app "$MNT/Buzz.app" "$ver"; detach
  echo "$digest" > "$dir/verified.sha256"
  gh release view "$(tag "$ver")" -R "$REPO" --json publishedAt -q '.publishedAt[:10]' > "$dir/published"
  say "ready: $have -> $ver ($BUZZ_APP). Release notes: https://github.com/$REPO/releases/tag/$(tag "$ver")"
  echo "   next: $0 install $ver   (quits that app only)"
}

cmd_install() {
  local ver="$1" dir dmg from bk x
  dir="$WORK/$ver"; dmg="$dir/$(asset_name "$ver")"
  [[ -f "$dir/verified.sha256" ]] || die "run '$0 prepare $ver' first"
  [[ "$(sha "$dmg")" == "$(cat "$dir/verified.sha256")" ]] || die "$dmg changed since prepare; run prepare again"
  from="$(installed_version)"
  newer "$ver" "$from" || die "installed is $from and $ver is not newer"
  # Copy from the image only after checking it again, so the bytes installed are the bytes verified.
  # Staging sits on the same volume as /Applications, so the swap below is a rename, not a copy.
  mount_dmg "$dmg"; verify_app "$MNT/Buzz.app" "$ver"
  rm -rf "$dir/staged"; mkdir -p "$dir/staged"
  ditto "$MNT/Buzz.app" "$dir/staged/Buzz.app"; detach

  quit_buzz
  bk="$BACKUPS/$(stamp)-$from-to-$ver"; mkdir -p "$bk"
  say "backing up to $bk"
  # APFS clones: instant, and no extra space until the app changes the files. Keys are in the
  # Keychain, which an app upgrade does not touch, so they are not part of this backup.
  [[ -d "$BUZZ_SUPPORT" ]] && cp -Rc "$BUZZ_SUPPORT" "$bk/support"
  [[ -d "$BUZZ_WEBKIT" ]] && cp -Rc "$BUZZ_WEBKIT" "$bk/webkit"
  x="$(extra_data)"; [[ -n "$x" && -d "$x" ]] && cp -Rc "$x" "$bk/extra"
  echo "$from" > "$bk/from-version"
  if [[ -d "$BUZZ_APP" ]]; then
    mv "$BUZZ_APP" "$bk/Buzz.app"
  else
    echo "   no earlier $BUZZ_APP: a first install, with no app to roll back to"
  fi
  mv "$dir/staged/Buzz.app" "$BUZZ_APP" || { [[ -d "$bk/Buzz.app" ]] && mv "$bk/Buzz.app" "$BUZZ_APP"; die "swap failed; $from put back"; }
  say "installed $from -> $ver at $BUZZ_APP"
  verify_app "$BUZZ_APP" "$ver"
  launch_buzz
  cmd_verify --just-launched
}

# Buzz 1.0 keeps agent identities in an identity list (identities.json; block/buzz-app
# src-tauri/src/app_agents.rs) and runs agents through plugins, some with harnesses it downloads into
# its own data. So look for any saved identity, and for harness processes from the bundle or its data.
# The Mac runs no agents (Operating Model §35.4); the crew's identities live only on the Spark.
verify_no_agents_1_0() {
  local fail=0 out procs rc=0
  out="$(proc_list "$BUZZ_RUNNING_RE|$BUZZ_BUNDLE_ID")" || rc=$?
  if (( rc == 2 )); then
    echo "   FAIL cannot inspect processes, so agents can't be ruled out"; fail=1
  elif (( rc == 0 )); then
    procs="$(grep -E 'buzz-acp|buzz-agent|goose|codex|claude|acp' <<<"$out")" || procs=""
    if [[ -n "$procs" ]]; then echo "   FAIL agent processes running:"; sed 's/^/     /' <<<"$procs"; fail=1; fi
  fi
  python3 - "$BUZZ_SUPPORT" <<'PY' || fail=1
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
files = sorted(root.rglob("identities.json")) if root.exists() else []
def keys(x):
    if isinstance(x, dict):
        if isinstance(x.get("pubkey"), str) and x["pubkey"]:
            yield x.get("name") or "?", x["pubkey"]
        for v in x.values():
            yield from keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from keys(v)
bad = []
for f in files:
    try:
        found = list(keys(json.load(f.open())))
    except (OSError, ValueError) as e:
        bad.append(f"{f}: unreadable ({e.__class__.__name__})")
        continue
    bad += [f"agent identity saved: {n} {k[:12]} in {f.relative_to(root)}" for n, k in found]
for b in bad:
    print("   FAIL", b)
if not bad:
    print(f"   ok: no saved agent identities ({len(files)} identity list(s) read)")
sys.exit(1 if bad else 0)
PY
  return $fail
}

# The legacy app migrates built-in persona records, and is_active:false on those same records is what
# keeps them hidden, so check the flags, not only the identities. A persona active that was not
# before may also be a new starter the release added: look before deciding it is harmless.
verify_no_agents_legacy() {
  local fail=0 rc=0
  proc_list "${BUZZ_RUNNING_RE}(buzz-acp|buzz-agent)" || rc=$?
  case $rc in
    0) echo "   FAIL agent processes running"; fail=1 ;;
    2) echo "   FAIL cannot inspect processes, so agents can't be ruled out"; fail=1 ;;
  esac
  python3 - "$BUZZ_SUPPORT/agents" <<'PY' || fail=1
import json, pathlib, sys
d = pathlib.Path(sys.argv[1])
load = lambda n: json.load((d / n).open()) if (d / n).exists() else []
bad = []
for a in load("managed-agents.json"):
    if a.get("pubkey"):
        bad.append(f"agent with an identity: {a.get('name')} {a['pubkey'][:12]} relay={a.get('relay_url') or '-'}")
    elif a.get("is_active"):
        bad.append(f"persona active again: {a.get('name')}")
teams = load("teams.json")
for t in (teams.values() if isinstance(teams, dict) else teams):
    if t.get("persona_ids"):
        bad.append(f"team references personas again: {t.get('name')} {t['persona_ids']}")
for b in bad:
    print("   FAIL", b)
if not bad:
    print("   ok: no identities, no active personas, no team members")
sys.exit(1 if bad else 0)
PY
  return $fail
}

cmd_verify() {
  local fail=0
  say "installed app"
  verify_app "$BUZZ_APP"
  if [[ "${1:-}" == "--just-launched" ]]; then
    # After an install or a rollback the point is what the app does on start, so it must be up before
    # the settle and still up after it. A file-only pass here would be a pass for an app that died.
    buzz_running || die "$BUZZ_APP is not running after launch, so what it does on start wasn't checked. To go back: $0 rollback $BUZZ_LINE"
    say "waiting ${SETTLE}s for anything Buzz provisions on start"
    sleep "$SETTLE"
    buzz_running || die "$BUZZ_APP exited during the ${SETTLE}s settle. To go back: $0 rollback $BUZZ_LINE"
    echo "   still running after the settle"
  elif ! buzz_running; then
    echo "   Buzz is not running: checking its files only. Launch it and run verify again to see what it does on start."
  fi
  say "no agents on the Mac (Operating Model §35.4)"
  if [[ "$BUZZ_LINE" == 1.0 ]]; then verify_no_agents_1_0 || fail=1; else verify_no_agents_legacy || fail=1; fi
  [[ $fail == 0 ]] || die "verify failed. To go back: $0 rollback $BUZZ_LINE"
  ledger_row
}

ledger_row() {
  local ver dir row
  ver="$(installed_version)"; dir="$WORK/$ver"
  say "docs/source-baseline.md, Buzz Desktop row"
  if [[ -f "$dir/verified.sha256" ]]; then
    row="Buzz Desktop"; [[ "$BUZZ_LINE" == 1.0 ]] && row="Buzz Desktop 1.0"
    echo "| $row | \`$(tag "$ver")\`, \`$(asset_name "$ver")\` sha256 \`$(cat "$dir/verified.sha256")\`, installed at \`$BUZZ_APP\` by \`infrastructure/buzz/bin/desktop-upgrade.sh\`. The disk image carries no signature; the app inside is signed and notarized by **Block, Inc., Team ID \`$TEAM_ID\`**, and Gatekeeper accepts it — verified on the mounted image before install and on the installed copy after | \`$(tag "$ver")\` ($(cat "$dir/published" 2>/dev/null)) | https://github.com/$REPO/releases | $(date +%Y-%m-%d) on the Mac |"
  else
    echo "   $ver was not installed by this script (no prepare record), so there is no DMG hash to record."
  fi
}

cmd_rollback() {
  local bk cur want aside x
  bk="$(ls -1d "$BACKUPS"/2*/ 2>/dev/null | tail -1 || true)"; bk="${bk%/}"   # names start with a UTC stamp
  [[ -n "$bk" && -d "$bk/Buzz.app" ]] || die "no backup with an app under $BACKUPS (after a first install there is none)"
  cur="$(installed_version)"; want="$(cat "$bk/from-version")"
  say "rolling back $cur -> $want from $bk"
  verify_app "$bk/Buzz.app" "$want"
  quit_buzz
  aside="$bk/rolled-back-$cur-$(stamp)"; mkdir -p "$aside"
  say "moving the current app and data aside to $aside"
  [[ -d "$BUZZ_APP" ]] && mv "$BUZZ_APP" "$aside/Buzz.app"
  [[ -d "$BUZZ_SUPPORT" ]] && mv "$BUZZ_SUPPORT" "$aside/support"
  [[ -d "$BUZZ_WEBKIT" ]] && mv "$BUZZ_WEBKIT" "$aside/webkit"
  x="$(extra_data)"; [[ -n "$x" && -d "$x" ]] && mv "$x" "$aside/extra"
  mv "$bk/Buzz.app" "$BUZZ_APP"
  [[ -d "$bk/support" ]] && cp -Rc "$bk/support" "$BUZZ_SUPPORT"   # copy, so the backup survives another attempt
  [[ -d "$bk/webkit" ]] && cp -Rc "$bk/webkit" "$BUZZ_WEBKIT"
  [[ -n "$x" && -d "$bk/extra" ]] && cp -Rc "$bk/extra" "$x"
  launch_buzz
  cmd_verify --just-launched
}

version_arg() {  # version command
  [[ -n "${1:-}" ]] || die "usage: $0 $2 <version>"
  [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version must look like 1.0.21 or 0.5.30, got '$1'"
  set_line "$(line_of "$1")"
}

main() {
case "${1:-}" in
  prepare)  version_arg "${2:-}" prepare; cmd_prepare "$2" ;;
  install)  version_arg "${2:-}" install; cmd_install "$2" ;;
  verify)   set_line "${2:-legacy}"; cmd_verify ;;
  rollback) set_line "${2:-legacy}"; cmd_rollback ;;
  line)     version_arg "${2:-}" line
            printf 'line=%s\nrepo=%s\ntag=%s\nbundle=%s\napp=%s\nsupport=%s\nbackups=%s\nasset=%s\n' \
              "$BUZZ_LINE" "$REPO" "$(tag "$2")" "$BUZZ_BUNDLE_ID" "$BUZZ_APP" "$BUZZ_SUPPORT" "$BACKUPS" "$(asset_name "$2")" ;;
  *) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
}

# Sourced by tests/test_desktop_upgrade.py to drive single functions with a stand-in pgrep.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
