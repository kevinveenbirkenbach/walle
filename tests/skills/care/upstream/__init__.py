import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[4] / "inner" / "skills" / "care" / "walle-skill-grow" / "walle-upstream-send"
sys.path.insert(0, str(SKILL))
