import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
for folder in ("scripts/agent/cozmo", "inner/skills/home/daily-life", "inner/skills/home/walle-privacy-switch"):
    if str(ROOT / folder) not in sys.path:
        sys.path.append(str(ROOT / folder))
