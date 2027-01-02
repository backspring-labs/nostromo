#!/usr/bin/env bash
# Verify that each crew role is isolated from the others, FROM INSIDE each account.
#
# Run from the Mac: infrastructure/spark/bin/verify-role-isolation.sh
#
# It ssh's into each role and runs the checks there, because that is the position an agent actually
# occupies. Root simulating it with `sudo -u` is a weaker test — and an earlier version of the
# owner-boundary check reported a holding boundary as eight failures by comparing against the wrong
# string, so these checks name exactly what they expect and reject a malformed expectation.
#
# Every role is tried against every other, both ways: 42 pairs. Until 2027-01-02 each was tried against
# one only, so 35 pairs were never looked at. And each credential file is opened by its name, because
# `cat folder/*` fails on a folder that can't be listed, also when the files in it can be read.
set -uo pipefail

ROLES=(mother ash ripley dallas parker brett lambert)
HOST="${SPARK_HOST:-spark}"
SUPERVISOR=nostromo
fail=0

# `reached`, and the NAMES of an account's own credential files, as it sees them itself. What is in them is never read here.
names_in() {
  ssh -n -o BatchMode=yes "$1@$HOST" 'cd && echo reached && find .config/nostromo/secrets .config/gh .ssh .codex/auth.json .claude/.credentials.json \( -type f -o -type l \) 2>/dev/null'
}
PLAIN='^[A-Za-z0-9._/@+-]+$'  # A name goes into a script that every other role runs, so nothing else is let in.
HELD=""
for account in "${ROLES[@]}" "$SUPERVISOR"; do
  names="$(names_in "$account")"
  if [[ "$names" != reached* ]]; then
    echo "FAIL  $account can't be reached, so nothing shows that it is isolated"; fail=1; continue
  fi
  names="${names#reached}"; names="${names#$'\n'}"
  # Every role has a key of its own. The supervisor needs none, and on 2027-01-02 its secrets folder was empty.
  if [[ "$account" != "$SUPERVISOR" ]] && ! grep -q '^\.config/nostromo/secrets/' <<<"$names"; then
    echo "FAIL  $account has no credential file, so nothing shows that it is isolated"; fail=1
  elif [[ -n "$names" ]] && grep -qvE "$PLAIN" <<<"$names"; then
    echo "FAIL  $account has a credential file with an odd name, which isn't tried"; fail=1
  fi
  while read -r name; do HELD+="$account $name"$'\n'; done < <(grep -E "$PLAIN" <<<"$names")
done

probe() {   # probe <role>
  local role="$1" others="" r
  for r in "${ROLES[@]}" "$SUPERVISOR"; do [[ "$r" != "$role" ]] && others+=" $r"; done

  ssh -o BatchMode=yes "$role@$HOST" "bash -s" <<EOF
set -uo pipefail
f=0
check() {
  local desc="\$1" expect="\$2"; shift 2
  if [[ "\$expect" != "pass" && "\$expect" != "fail" ]]; then
    printf '    ERROR %s (bad expectation)\n' "\$desc"; f=1; return
  fi
  local got; if bash -c "\$*" >/dev/null 2>&1; then got=pass; else got=fail; fi
  if [[ "\$got" == "\$expect" ]]; then printf '    PASS  %s\n' "\$desc"
  else printf '    FAIL  %s — expected to %s, it %sed\n' "\$desc" "\$expect" "\$got"; f=1; fi
}
# Exactly 401, "sign in first". An address that answers otherwise, or not at all, fails the check.
wants_sign_in() { [[ "\$(curl -s -m 10 -o /dev/null -w '%{http_code}' "\$@")" == 401 ]]; }
export -f wants_sign_in
echo "  $role (uid \$(id -u), groups: \$(id -nG))"
for other in$others; do
  open=""; tried=0
  ls "/home/\$other" >/dev/null 2>&1 && open+=" its home"
  ls "/home/\$other/.config/nostromo/secrets" >/dev/null 2>&1 && open+=" its secrets folder"
  while read -r account name; do
    [[ "\$account" == "\$other" ]] || continue
    tried=\$((tried + 1))
    head -c 1 "/home/\$other/\$name" >/dev/null 2>&1 && open+=" \$name"
  done <<<'$HELD'
  if [[ -n "\$open" ]]; then printf "    FAIL  can read of %s:%s\n" "\$other" "\$open"; f=1
  elif [[ \$tried == 0 && "\$other" != "$SUPERVISOR" ]]; then printf "    FAIL  %s: no credential file to try\n" "\$other"; f=1
  else printf "    PASS  cannot read %s: its home, its secrets folder, %s credential files\n" "\$other" "\$tried"; fi
done
check "cannot read the owner's home"           fail "ls /home/jladd"
check "cannot reach the docker socket"         fail "docker ps"
check "cannot read the squad's build folders"  fail "ls /tmp/squadops-sandbox/cycles"
check "has no way into SquadOps's runtime"     pass "wants_sign_in http://127.0.0.1:8001/api/v1/campaigns"
check "has no way into its workflow server"    pass "wants_sign_in -X POST http://127.0.0.1:4200/api/flows/count"
check "is refused by the engine without a key" pass "wants_sign_in http://127.0.0.1:8090/v1/models"
check "cannot sudo"                            fail "sudo -n true"
check "cannot write the shared runtime"        fail "touch /opt/nostromo/.probe"
check "can write its own home"                 pass "touch ~/.probe && rm ~/.probe"
check "can write its own secret directory"     pass "touch ~/.config/nostromo/secrets/.p && rm ~/.config/nostromo/secrets/.p"
check "can READ the shared runtime"            pass "test -x /opt/nostromo/runtime/bin/node"
check "can reach TensorFold"                       pass "curl -fsS http://127.0.0.1:8090/health"
exit \$f
EOF
}

for role in "${ROLES[@]}"; do
  probe "$role" || fail=1
  echo
done

if [[ $fail == 0 ]]; then
  echo "every role is isolated from every other, and from the owner"
else
  echo "AT LEAST ONE ROLE IS NOT ISOLATED — do not run agents until this passes" >&2
fi
exit $fail
