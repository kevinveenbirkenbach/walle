import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "agent" / "cozmo"))

if find_spec("pycozmo") is None:
    raise unittest.SkipTest("pycozmo is not installed; docs/developer/cozmo.md shows the pinned install")
