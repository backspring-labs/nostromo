"""Exclusive verification windows and an owner-controlled return to shared TensorFold use."""
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .core import Refused

# The crew's roles on the local model. The installer's drop-ins and the polkit rule name the same.
LOCAL_ROLES = ("mother", "brett", "lambert")


class Window:
    def __init__(self, flag, run=subprocess.run, meminfo="/proc/meminfo"):
        self.flag, self.run, self.meminfo = Path(flag), run, Path(meminfo)

    def unit(self, verb, role):
        result = self.run(["systemctl", verb, "nostromo@" + role], capture_output=True, text=True, timeout=30)
        return result.returncode, result.stdout.strip()

    def close(self):
        # The ExecCondition sees this across reboot, before either crew launcher can run.
        memory = {}
        for line in self.meminfo.read_text().splitlines():
            key, value = line.split(":", 1)
            if key in {"MemAvailable", "SwapFree"}:
                memory[key] = value.strip()
        tmp = self.flag.with_suffix(".tmp")
        tmp.write_text(json.dumps({"closed_at": time.time(), "memory": memory}) + "\n")
        tmp.chmod(0o644)
        tmp.replace(self.flag)
        self.flag.with_name("crew-window-lease").unlink(missing_ok=True)
        for role in LOCAL_ROLES:
            # One that is switched off and not running needs no stop. Before the owner's installer has run for a new role,
            # the host would refuse the stop, and with it every counted Campaign.
            if self.unit("is-enabled", role)[1] == "disabled" and self.quiescent(role):
                continue
            code, _ = self.unit("stop", role)
            if code:
                raise Refused("could not stop local role " + role + "; squad action was not submitted")
            if not self.quiescent(role):
                raise Refused("local role did not become quiescent: " + role)

    def quiescent(self, role):
        result = self.run(["systemctl", "show", "nostromo@" + role, "-p", "ActiveState", "-p", "MainPID"],
                          capture_output=True, text=True, timeout=10)
        props = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        # `failed` has ended as well: systemd gave up on it, and stopping it leaves it so. One between two tries is `activating`.
        return not result.returncode and props.get("ActiveState") in {"inactive", "failed"} and props.get("MainPID") == "0"

    def open(self, expires_at):
        deadline = datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp()
        if deadline - time.time() < 90:
            raise Refused("lease is too close to expiry to admit a local inference window")
        lease_file = self.flag.with_name("crew-window-lease")
        lease_file.write_text(str(deadline) + "\n")
        lease_file.chmod(0o644)
        self.flag.unlink(missing_ok=True)
        for role in LOCAL_ROLES:
            enabled, state = self.unit("is-enabled", role)
            if enabled == 0 and state == "enabled":
                code, _ = self.unit("start", role)
                if code:
                    self.close()
                    raise Refused("local role failed to start inside the held lease")

    def expire(self):
        path = self.flag.with_name("crew-window-lease")
        try:
            deadline = float(path.read_text())
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            self.close()
            return
        if time.time() >= deadline - 60:
            self.close()

    def restore_shared(self, mode_file="/opt/nostromo/state/spark-mode"):
        if Path(mode_file).read_text().strip() != "development":
            raise Refused("exclusive verification mode still holds the Spark")
        self.flag.with_name("crew-window-lease").unlink(missing_ok=True)
        self.flag.unlink(missing_ok=True)
        for role in LOCAL_ROLES:
            enabled, state = self.unit("is-enabled", role)
            if enabled == 0 and state == "enabled":
                code, _ = self.unit("start", role)
                if code:
                    self.close()
                    raise Refused("shared local role failed to start: " + role)

    def check_shared(self, mode_file="/opt/nostromo/state/spark-mode"):
        if Path(mode_file).read_text().strip() != "development" or self.flag.exists() or self.flag.with_name("crew-window-lease").exists():
            raise Refused("shared inference is not open; owner must restore it after exclusive work")


def startup_check():
    flag = Path("/var/lib/nostromo-campaign-broker/squad-window")
    try:
        flag.stat()
    except FileNotFoundError:
        try:
            deadline = float(flag.with_name("crew-window-lease").read_text())
        except FileNotFoundError:
            return 0
        except (OSError, ValueError):
            return 1
        return 0 if deadline - time.time() >= 60 else 1
    except OSError:
        return 1
    return 1
