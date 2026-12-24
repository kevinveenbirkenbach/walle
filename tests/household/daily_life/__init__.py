import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[3] / "inner" / "skills" / "home"
for skill in ("daily-life", "walle-privacy-switch"):
    sys.path.insert(0, str(HOME / skill))
