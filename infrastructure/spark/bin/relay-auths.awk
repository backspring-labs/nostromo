# Count a crew role's successful relay sign-ins (NIP-42) at or after a time, from the relay's json log
# on stdin. Used by rollout.sh.
#
#   awk -v key=<hex pubkey> -v since=<YYYY-MM-DDTHH:MM:SS> -f relay-auths.awk
#
# Both log formats count:
#   relay 0.2.x  a line with the message "NIP-42 auth successful" naming the pubkey
#   relay 0.3.0  an access record: "event":"auth", "method":"nip42", "outcome":"success",
#                "pubkey":"<hex>". 0.3.0 no longer writes the 0.2.x message at all, so matching
#                only that one failed every rollout after the relay upgrade (2026-12-20).
# Always prints a number and exits 0, so a log with no match is a count of 0, not an error.
{
  ok = 0
  if (index($0, "NIP-42 auth successful") && index($0, substr(key, 1, 8))) ok = 1
  if (index($0, "\"event\":\"auth\"") && index($0, "\"method\":\"nip42\"") &&
      index($0, "\"outcome\":\"success\"") && index($0, "\"pubkey\":\"" key "\"")) ok = 1
  if (!ok) next
  if (match($0, /"timestamp":"[^"]+"/)) {
    t = substr($0, RSTART + 13, RLENGTH - 14)
    if (t >= since) n++
  }
}
END { print n + 0 }
