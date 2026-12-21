#!/usr/bin/env bash
# Verify, over a real SSH path, that the Spark's key can run only the relay query
# (install-relay-mentions.sh, D2). Runs on the Mac in Docker: a throwaway Debian with sshd and sudo, set
# up by the REAL installer, with a fake `docker` that records what the query would have run. Touches
# nothing on the Jetson.
#
#   verify-relay-mentions-ssh.sh          exit 0 only if every check passes
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
IMAGE="python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"  # as rehearse-b0.sh
N="nostromo-sshcheck-$$"
T="$(mktemp -d "${TMPDIR:-/tmp}/sshcheck.XXXXXX")"
cleanup() { docker rm -f "$N" >/dev/null 2>&1 || true; rm -rf "$T"; }
trap cleanup EXIT
ssh-keygen -q -t ed25519 -N "" -C "check@spark" -f "$T/key"
mkdir -p "$T/repo/infrastructure/jetson/bin"
cp "$HERE"/infrastructure/jetson/bin/{install-relay-mentions.sh,nostromo-relay-mentions} "$T/repo/infrastructure/jetson/bin/"
cat > "$T/docker" <<'D'
#!/bin/sh
echo "FAKE-DOCKER ran as $(id -un): $*" >> /tmp/docker.log
echo '{"recipient":"x","author":"y","id":"z","received":1,"channel":"c"}'
D
docker run -d --name "$N" -p 127.0.0.1::22 -v "$T/repo:/repo:ro" -v "$T/docker:/opt/fake-docker:ro" "$IMAGE" \
  sh -c 'apt-get -qq update >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y openssh-server sudo passwd >/dev/null \
         && install -m 755 /opt/fake-docker /usr/local/bin/docker && mkdir -p /run/sshd && ssh-keygen -A >/dev/null \
         && touch /ready && exec /usr/sbin/sshd -D -e' >/dev/null
for _ in $(seq 1 180); do docker exec "$N" test -f /ready 2>/dev/null && break; sleep 1; done
docker exec "$N" test -f /ready || { docker logs "$N" | tail -20; echo "container did not come up"; exit 1; }
docker exec "$N" bash /repo/infrastructure/jetson/bin/install-relay-mentions.sh "$(cat "$T/key.pub")"
PORT="$(docker port "$N" 22 | head -1 | sed 's/.*://')"
S=(ssh -i "$T/key" -p "$PORT" -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR nostromo-watch@127.0.0.1)
pass=0; fail=0
limit() {  # seconds command...: run it, killed if it outlives the limit (no `timeout` on the Mac)
  local s="$1"; shift
  "$@" <&0 & local p=$!   # explicit: a background job's stdin is otherwise /dev/null
  ( sleep "$s"; kill "$p" 2>/dev/null ) & local k=$!
  local rc=0; wait "$p" || rc=$?
  kill "$k" 2>/dev/null; wait "$k" 2>/dev/null || true
  return "$rc"
}
check() {
  if eval "$2"; then echo "PASS  $1"; pass=$((pass+1))
  else echo "FAIL  $1"; sed 's/^/      got: /' <<<"$out" | head -6; fail=$((fail+1)); fi
}
K=$(printf 'ab%.0s' {1..32})
out="$(printf '%s\n' "$K" | limit 30 "${S[@]}" 2>&1 || true)"
check "the key runs the query, as root through sudo, read-only" \
  '[[ "$out" == *"\"recipient\""* ]] && docker exec "$N" grep -q "ran as root: exec -i -e PGOPTIONS=-c default_transaction_read_only=on" /tmp/docker.log'
docker exec "$N" sh -c ': > /tmp/docker.log'
out="$(printf '%s\n' "$K" | limit 30 "${S[@]}" 'cat /etc/shadow; id' 2>&1 || true)"
check "a requested command is ignored: the forced command runs instead" \
  '[[ "$out" == *"\"recipient\""* && "$out" != *"root:"* && "$out" != *"uid="* ]] && docker exec "$N" grep -q "ran as root" /tmp/docker.log'

out="$(printf 'not-a-key\n' | limit 30 "${S[@]}" 'bash -i' 2>&1 || true)"
check "the query refuses bad input even when a shell is asked for" '[[ "$out" == *"refused"* ]]'
out="$(limit 30 "${S[@]}" -tt </dev/null 2>&1 || true)"
check "no pty is granted" '[[ "$out" == *"PTY allocation request failed"* ]]'
out="$( (printf '%s\n' "$K"; sleep 20) | limit 30 "${S[@]}" 2>&1 || true)"
check "input held open is refused after the timeout, not waited on" '[[ "$out" == *"refused: input did not arrive"* ]]'
out="$(limit 30 "${S[@]}" -N -o ExitOnForwardFailure=yes -R 0:127.0.0.1:22 2>&1; echo "rc=$?")" || true
check "port forwarding is refused" '[[ "$out" == *"forwarding failed"* && "$out" != *"rc=0"* ]]'
out="$(limit 30 scp -i "$T/key" -P "$PORT" -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
        nostromo-watch@127.0.0.1:/etc/passwd "$T/stolen" 2>&1 || true)"
check "scp gets nothing" '[[ ! -s "$T/stolen" ]]'
out="$(docker exec "$N" sudo -l -U nostromo-watch 2>&1)"
check "sudo allows that one file and nothing else" \
  '[[ "$out" == *"(root) NOPASSWD: /usr/local/sbin/nostromo-relay-mentions"* && $(grep -c NOPASSWD <<<"$out") == 1 ]]'
out="$(docker exec "$N" stat -c '%U %a' /usr/local/sbin/nostromo-relay-mentions /etc/sudoers.d/nostromo-watch)"
check "the query and its sudoers line are root-owned and not writable by others" '[[ "$out" == $'"'"'root 755\nroot 440'"'"' ]]'
out="$(docker exec "$N" passwd -S nostromo-watch)"
check "the account has no usable password" '[[ "$(awk "{print \$2}" <<<"$out")" == L ]]'
echo "== $pass passed, $fail failed"
(( fail == 0 ))
