#!/usr/bin/env bash
# Split a backup set's object keys into the media the relay should serve and the orphans it refuses.
#
#   media-partition.sh <keys-file> <out-dir>
#
# <keys-file> lists one object key per line, as rehearse-rollback.sh reads them from the set's
# minio.tgz. The relay serves a blob only when its community holds the blob's sidecar
# (_meta/<community>/<sha>.json), so a blob or thumbnail with a sidecar is media, and one without is an
# orphan. Writes <out-dir>/media.list and <out-dir>/orphans, one name per line, and prints
# "media=<n> sidecars=<n> orphans=<n>".
#
# grep exits 1 when nothing matches, and here that is a result, not a failure: a set where every blob
# has its sidecar has no orphans. Only an error (exit 2 and up: an unreadable file, a bad pattern)
# stops it. An earlier version ran `grep -v` inside a command substitution under set -e and pipefail,
# so a set with no orphans ended the rehearsal before it had read anything.
set -euo pipefail
KEYS="${1:?usage: media-partition.sh <keys-file> <out-dir>}"
OUT="${2:?usage: media-partition.sh <keys-file> <out-dir>}"
[[ -r "$KEYS" ]] || { echo "media-partition: cannot read $KEYS" >&2; exit 2; }
mkdir -p "$OUT"

lines() {  # grep args... : matching lines, where no match is an empty result and only an error fails
  local rc=0
  grep "$@" || rc=$?
  (( rc <= 1 )) || { echo "media-partition: grep $* failed (exit $rc)" >&2; return 2; }
}

lines -E '^[^/]+/[0-9a-f]{64}(\.[a-z0-9]+|\.thumb\.jpg)$' "$KEYS" > "$OUT/blob-keys"
sed 's|^[^/]*/||' "$OUT/blob-keys" | sort > "$OUT/blobs"
lines -E '^[^/]+/_meta/[0-9a-f-]{36}/[0-9a-f]{64}\.json$' "$KEYS" > "$OUT/sidecar-keys"
sed -E 's|.*/([0-9a-f]{64})\.json$|\1|' "$OUT/sidecar-keys" | sort -u > "$OUT/sidecars"

if [[ -s "$OUT/sidecars" ]]; then
  lines -F -f "$OUT/sidecars" "$OUT/blobs" > "$OUT/media.list"
  lines -v -F -f "$OUT/sidecars" "$OUT/blobs" > "$OUT/orphans"
else
  # No sidecar at all: grep -f with an empty pattern file matches nothing, so say it plainly.
  : > "$OUT/media.list"
  cp "$OUT/blobs" "$OUT/orphans"
fi
rm -f "$OUT/blob-keys" "$OUT/sidecar-keys"
echo "media=$(wc -l < "$OUT/media.list" | tr -d ' ') sidecars=$(wc -l < "$OUT/sidecars" | tr -d ' ') orphans=$(wc -l < "$OUT/orphans" | tr -d ' ')"
