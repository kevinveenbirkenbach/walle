import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "scripts" / "selfcare"

sys.path.insert(0, str(PROGRAM))
