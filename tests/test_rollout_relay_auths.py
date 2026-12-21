"""rollout.sh's relay sign-in check (infrastructure/spark/bin/relay-auths.awk).

Relay 0.3.0 stopped writing "NIP-42 auth successful"; it records an access event instead. The check
matched only the old message, so after the 2026-12-20 relay upgrade it found nothing, and under
set -e and pipefail the rollout ended silently after the canary.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AWK = ROOT / "infrastructure" / "spark" / "bin" / "relay-auths.awk"
ROLLOUT = ROOT / "infrastructure" / "spark" / "bin" / "rollout.sh"

KEY = "ab" * 32    # synthetic: no real identity in a fixture
OTHER = "cd" * 32


def v030(ts, key=KEY, event="auth", outcome="success", method="nip42"):
    return ('relay-1  | {"timestamp":"%s","level":"INFO","message":"access","event":"%s","method":"%s",'
            '"conn_id":"x","community":"c","pubkey":"%s","pubkey_verified":true,"outcome":"%s"}'
            % (ts, event, method, key, outcome))


def v021(ts, key=KEY):
    return ('relay-1  | {"timestamp":"%s","level":"INFO","fields":{"message":"NIP-42 auth successful",'
            '"pubkey":"%s"}}' % (ts, key[:8] + "..."))


def count(lines, since="2026-12-21T02:35:00"):
    out = subprocess.run(["awk", "-v", f"key={KEY}", "-v", f"since={since}", "-f", str(AWK)],
                         input="\n".join(lines) + "\n", capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


def test_relay_0_3_0_sign_in_counts():
    assert count([v030("2026-12-21T02:35:25.496733Z")]) == 1


def test_relay_0_2_sign_in_still_counts():
    assert count([v021("2026-12-21T02:35:25.1Z")]) == 1


def test_only_this_role_successful_nip42_sign_ins_after_the_restart():
    lines = [
        v030("2026-12-21T02:34:59.9Z"),                      # before the restart
        v030("2026-12-21T02:35:25Z", key=OTHER),             # another role
        v030("2026-12-21T02:35:25Z", outcome="failure"),     # refused
        v030("2026-12-21T02:35:25Z", event="close"),         # a closed connection, not a sign-in
        v030("2026-12-21T02:35:25Z", method="nip98"),        # an HTTP request, not the socket
        '{"timestamp":"2026-12-21T02:35:26Z","message":"access","event":"req","pubkey":"%s"}' % KEY,
    ]
    assert count(lines) == 0


def test_no_match_is_zero_not_an_error():
    assert count([]) == 0 and count(["not json at all"]) == 0


def test_rollout_reports_an_unreadable_relay_log_instead_of_exiting():
    text = ROLLOUT.read_text()
    assert "relay-auths.awk" in text
    assert "could not read the relay's log" in text
    assert "grep -a 'NIP-42 auth successful'" not in text
