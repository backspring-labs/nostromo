# Shared by the Buzz Desktop scripts on the owner's Mac. Sourced, not run.
#
# One definition of "Buzz is running". The previous one looked for a process named `Buzz`, but the
# binary is Contents/MacOS/buzz-desktop and pgrep is case-sensitive, so it never matched: measured
# 2026-09-23 with Buzz open, purge-desktop-agents.sh would have rewritten the app's files underneath
# it. Match the bundle path instead. It also catches the agent processes the app spawns from the
# bundle (buzz-acp, buzz-agent), which must be gone too before anything touches the app's files.
#
# Two apps, side by side (2026-12-20):
#   legacy  Buzz 0.x from block/buzz, bundle xyz.block.buzz.app, at /Applications/Buzz.app.
#           Its last release is desktop-v0.5.30; block/buzz removed it on 2026-12-08 (#9563).
#   1.0     Buzz 1.x from block/buzz-app, bundle xyz.block.buzz.desktop, kept at
#           /Applications/Buzz 1.0.app. Its disk image names the app Buzz.app too, so a drag into
#           /Applications would replace the legacy app, which is the fallback.
# buzz_line picks one. The defaults below are the legacy app's, so purge-desktop-agents.sh, which only
# knows the legacy app's agent files, is unchanged.

buzz_line() {  # legacy | 1.0
  case "$1" in
    legacy)
      BUZZ_LINE=legacy
      BUZZ_BUNDLE_ID=xyz.block.buzz.app
      BUZZ_APP=/Applications/Buzz.app
      BUZZ_RUNNING_RE='^/Applications/Buzz\.app/Contents/MacOS/'
      BUZZ_MAIN_EXE=buzz-desktop
      BUZZ_REPO=block/buzz
      BUZZ_TAG_PREFIX=desktop-v
      ;;
    1.0)
      BUZZ_LINE=1.0
      BUZZ_BUNDLE_ID=xyz.block.buzz.desktop
      BUZZ_APP="/Applications/Buzz 1.0.app"
      BUZZ_RUNNING_RE='^/Applications/Buzz 1\.0\.app/Contents/MacOS/'
      BUZZ_MAIN_EXE=Buzz
      BUZZ_REPO=block/buzz-app
      BUZZ_TAG_PREFIX=v
      ;;
    *) echo "unknown Buzz line '$1' (legacy or 1.0)" >&2; return 1 ;;
  esac
  BUZZ_SUPPORT="$HOME/Library/Application Support/$BUZZ_BUNDLE_ID"
  # Browser storage. The legacy app keeps buzz-welcome-channel-ensured.v2 there, the flag that stops
  # the Welcome team being provisioned again, so a backup or rollback that leaves this out can bring the
  # default agents back.
  BUZZ_WEBKIT="$HOME/Library/WebKit/$BUZZ_BUNDLE_ID"
}

buzz_line legacy

# pgrep exits 0 for a match, 1 for none, and 2 or 3 when it couldn't look. A failure to look is
# never read as "nothing is running": that would let a script touch an open app's files, or pass a
# check it never made.
proc_list() {  # extended regex -> prints matches; returns 0 some, 1 none, 2 could not inspect
  local out rc=0
  out="$(pgrep -fl "$1")" || rc=$?
  case $rc in
    0) printf '%s\n' "$out"; return 0 ;;
    1) return 1 ;;
    *) echo "cannot inspect processes: pgrep exited $rc" >&2; return 2 ;;
  esac
}

# 0 running, 1 not. If it can't tell, it stops the whole script, so nothing proceeds on a guess.
buzz_running() {
  local rc=0
  pgrep -qf "$BUZZ_RUNNING_RE" || rc=$?
  case $rc in
    0) return 0 ;;
    1) return 1 ;;
    *) echo "error: cannot tell whether $BUZZ_APP is running: pgrep exited $rc; stopping" >&2; exit 3 ;;
  esac
}
