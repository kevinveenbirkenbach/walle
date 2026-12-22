import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "scripts" / "pi" / "disk"
sys.path.insert(0, str(TOOL))
