"""Buzz Desktop's two apps, as desktop-upgrade.sh resolves them (infrastructure/buzz/bin).

The legacy app (block/buzz, 0.x) and Buzz 1.0 (block/buzz-app, 1.x) both ship an image whose app is
named Buzz.app. If 1.0 were installed at /Applications/Buzz.app it would replace the legacy app,
which is the fallback while 1.0 is proved. These tests pin each line's repository, tag, bundle, path
and backups, and check that the two never share a path. Only the script's `line` command runs here:
the others need macOS's signing and disk-image tools and the owner's apps.
"""

import platform
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure" / "buzz" / "bin" / "desktop-upgrade.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or platform.machine() not in {"x86_64", "arm64"},
    reason="needs bash, on an architecture the script knows an asset for",
)


def resolve(version, home):
    out = subprocess.run(
        ["bash", str(SCRIPT), "line", version],
        capture_output=True, text=True, check=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


def test_script_parses():
    subprocess.run(["bash", "-n", str(SCRIPT)], check=True)


def test_a_1_x_version_is_buzz_1_0_from_buzz_app(tmp_path):
    got = resolve("1.0.21", tmp_path)
    assert got["line"] == "1.0"
    assert got["repo"] == "block/buzz-app"
    assert got["tag"] == "v1.0.21"
    assert got["bundle"] == "xyz.block.buzz.desktop"
    assert got["app"] == "/Applications/Buzz 1.0.app"
    assert got["backups"] == f"{tmp_path}/.nostromo/backups/buzz-desktop-1.0"


def test_a_0_x_version_is_the_legacy_app_unchanged(tmp_path):
    got = resolve("0.5.30", tmp_path)
    assert got["line"] == "legacy"
    assert got["repo"] == "block/buzz"
    assert got["tag"] == "desktop-v0.5.30"
    assert got["bundle"] == "xyz.block.buzz.app"
    assert got["app"] == "/Applications/Buzz.app"
    assert got["backups"] == f"{tmp_path}/.nostromo/backups/buzz-desktop"


def test_the_two_apps_share_no_path(tmp_path):
    new, old = resolve("1.0.21", tmp_path), resolve("0.5.30", tmp_path)
    for key in ("app", "support", "backups", "bundle"):
        assert new[key] != old[key], key


@pytest.mark.parametrize("bad", ["2.0.0", "1.0", "v1.0.21", "latest"])
def test_an_unknown_or_malformed_version_is_refused(bad, tmp_path):
    run = subprocess.run(
        ["bash", str(SCRIPT), "line", bad],
        capture_output=True, text=True, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
    )
    assert run.returncode != 0
