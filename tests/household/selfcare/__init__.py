import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PROGRAM = ROOT / "scripts" / "household" / "selfcare"

sys.path.insert(0, str(PROGRAM))
