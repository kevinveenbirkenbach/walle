import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[2] / "inner" / "skills" / "home"
for skill in ("daily-life", "guest-mode"):
    sys.path.insert(0, str(HOME / skill))
