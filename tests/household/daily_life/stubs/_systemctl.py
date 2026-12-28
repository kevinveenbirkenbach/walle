#!/usr/bin/env python3
import sys
from pathlib import Path

root = Path(sys.argv[0]).parent.parent
words = [word for word in sys.argv[1:] if not word.startswith("-")]
running = root / (words[-1].removesuffix(".service") + "-run")
with (root / "systemctl-calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(words) + "\n")
closed = any((root / "etc/systemd").glob(f"{words[-1]}.d/*")) and (root / "run/walle/mute").exists()
if words[0] == "show":
    if words[-1] == "eras.service":
        print("not-found", "inactive")
    else:
        print("loaded", "activating" if words[-1] == "stuck.service" else "active" if running.exists() else "inactive")
if words[0] == "stop":
    running.unlink(missing_ok=True)
if words[0] in ("start", "restart") and not closed:
    running.touch()
