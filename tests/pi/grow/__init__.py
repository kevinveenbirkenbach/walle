import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

for home in ("inner/skills/care/walle-skill-grow", "scripts/pi/grow"):
    if str(REPO / home) not in sys.path:
        sys.path.insert(0, str(REPO / home))
