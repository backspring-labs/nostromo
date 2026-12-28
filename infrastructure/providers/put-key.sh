#!/usr/bin/env bash
# put-key.sh — the owner puts a role's new provider key where the role reads it. On the Mac:
#
#   put-key.sh <role>        with the key, just copied from the provider's page, in the clipboard
#
# It asks the provider for the role's model with that key, which costs nothing, and keeps the key only if the answer is
# yes. A key that was there before stays until then. The key is never shown, and is in no history and no process list.
set -euo pipefail
ROLE="${1:?usage: put-key.sh <role>}"
MANIFEST="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/crew/manifest.yaml"
of() { sed -n "/^  $ROLE:\$/,/^  [a-z]/p" "$MANIFEST" | awk -v k="$1:" '$1 == k { print $2; exit }'; }
PROVIDER="$(of provider)" MODEL="$(of model)"
case "$PROVIDER" in
  anthropic) URL=https://api.anthropic.com/v1/models/$MODEL HEADER='x-api-key: ' ;;
  openai)    URL=https://api.openai.com/v1/models/$MODEL HEADER='Authorization: Bearer ' ;;
  *)         echo "put-key: $ROLE has no key of a paid provider in crew/manifest.yaml" >&2; exit 1 ;;
esac
IFS= read -r -d '' THERE <<'THERE' || true
set -eu; umask 077; cd ~/.config/nostromo/secrets
key="$(tr -d '[:space:]')"
case "$key" in sk-*) ;; *) echo "put-key: what is in the clipboard is not a key; nothing was changed" >&2; exit 1 ;; esac
code="$(printf 'header = "%s%s"\nheader = "anthropic-version: 2023-06-01"\n' "$HEADER" "$key" \
  | curl -s -o /dev/null -w '%{http_code}' --max-time 30 --config - "$URL")" || true
if [ "$code" != 200 ]; then echo "put-key: $PROVIDER answered $code for ${URL##*/}, not 200; nothing was changed" >&2; exit 1; fi
printf '%s\n' "$key" > "$PROVIDER.key.new"; mv -f "$PROVIDER.key.new" "$PROVIDER.key"
echo "OK: $(id -un)'s key for $PROVIDER works for ${URL##*/}, and is in place"
THERE
pbpaste | ssh "$ROLE@spark" "PROVIDER='$PROVIDER' URL='$URL' HEADER='$HEADER'
$THERE"
