"""token-report.sh reads a role's session logs as that role (infrastructure/spark/bin).

From the Mac it goes over ssh <role>@spark. Run by the role itself on the Spark it must read directly:
in N1 (2026-12-16) Ripley ran it there, and the ssh to its own host failed host-key verification.
These stub `id`, `ssh` and `python3`, so they need neither the Spark nor a role's logs.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure" / "spark" / "bin" / "token-report.sh"


def run(tmp_path, user, on_spark=False):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stubs = {
        "id": f'#!/bin/sh\n[ "$1" = "-un" ] && echo {user}\n',
        "ssh": '#!/bin/sh\necho "SSH $1" >> "$CALLS"\ncat > /dev/null\n',
        "python3": '#!/bin/sh\necho "LOCAL $2" >> "$CALLS"\ncat > /dev/null\n',
    }
    for name, body in stubs.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    calls = tmp_path / "calls"
    spark = tmp_path / "nostromo-src"
    if on_spark:
        spark.mkdir(exist_ok=True)
    r = subprocess.run(
        ["bash", str(SCRIPT), "ripley", "--since", "2026-12-01"], capture_output=True, text=True,
        env={"PATH": f"{bindir}:/usr/bin:/bin", "CALLS": str(calls), "NOSTROMO_SPARK_REPO": str(spark)},
    )
    return r, (calls.read_text().split("\n") if calls.exists() else [])


def test_the_role_itself_reads_locally_without_ssh(tmp_path):
    r, calls = run(tmp_path, "ripley", on_spark=True)
    assert r.returncode == 0, r.stderr
    assert "LOCAL ripley" in calls
    assert not any(c.startswith("SSH") for c in calls)


def test_from_the_mac_it_reads_over_ssh_as_the_role(tmp_path):
    r, calls = run(tmp_path, "jladd", on_spark=False)
    assert r.returncode == 0, r.stderr
    assert "SSH ripley@spark" in calls
    assert not any(c.startswith("LOCAL") for c in calls)


def test_another_user_on_the_spark_is_refused(tmp_path):
    r, calls = run(tmp_path, "parker", on_spark=True)
    assert r.returncode == 2
    assert "run this as ripley itself" in r.stderr
    assert calls == []


def test_an_off_spark_account_named_like_the_role_still_uses_ssh(tmp_path):
    # Review of #76: matching the username alone would read locally on any machine.
    r, calls = run(tmp_path, "ripley", on_spark=False)
    assert r.returncode == 0, r.stderr
    assert "SSH ripley@spark" in calls
    assert not any(c.startswith("LOCAL") for c in calls)
