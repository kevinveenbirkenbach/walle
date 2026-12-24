from __future__ import annotations

import glob
import subprocess
from pathlib import Path

NO_DEVICE = "none"
MESSAGES = {"standby": "--standby", "wake": "--image-view-on"}
CEC_SECONDS = 10


def _status(connector: str) -> str:
    try:
        return Path(connector, "status").read_text(encoding="ascii").strip()
    except OSError:
        return ""


def connected(pattern: str) -> str:
    """Args:
        pattern: glob of the projector's connector folders under /sys/class/drm.

    Returns:
        The first connector whose status is connected, an empty text when none is.
    """
    for connector in sorted(glob.glob(pattern)):
        if _status(connector) == "connected":
            return connector
    return ""


def cec(device: str, action: str) -> bool:
    """Args:
        device: the HDMI-CEC device of the projector's port, or none.
        action: standby or wake.

    Returns:
        True when the message went out and the projector acknowledged it.
    """
    if device == NO_DEVICE:
        return False
    command = ["cec-ctl", "-d", device, "--playback", "--to", "0", MESSAGES[action]]
    try:
        done = subprocess.run(command, capture_output=True, timeout=CEC_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and b"Not Acknowledged" not in done.stdout
