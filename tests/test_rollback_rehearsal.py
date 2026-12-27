"""rehearse-rollback.sh takes away all that it made."""
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure/jetson/bin/rehearse-rollback.sh"

# As Docker does it: a network that still has a container in it stays, and Compose removes only its own containers.
DOCKER = r"""#!/bin/bash
cd "$STATE"
case "$*" in
  "rm -f"*-front) rm -f front ;;
  compose*" down "*) rm -f relay; [[ -e front ]] || rm -f network ;;
  *) echo "unexpected: $*" >> surprises ;;
esac
"""


def test_the_rehearsal_leaves_no_container_network_or_folder(tmp_path):
    state, folder, tools = tmp_path / "state", tmp_path / "folder", tmp_path / "bin"
    for made in (state, folder, tools):
        made.mkdir()
    for thing in ("front", "relay", "network"):
        (state / thing).touch()
    (tools / "docker").write_text(DOCKER)
    (tools / "docker").chmod(0o755)
    script = SCRIPT.read_text()
    functions = script[script.index("dc() {"):script.index("trap cleanup EXIT")]
    subprocess.run(["bash", "-euc", f'P=nostromo-rollback-1 T="{folder}"\n{functions}\ncleanup'], check=True,
                   env={"PATH": f"{tools}:{os.environ['PATH']}", "STATE": str(state)})
    assert list(state.iterdir()) == [] and not folder.exists()
