import unittest
from importlib.util import find_spec

if find_spec("pycozmo") is None:
    raise unittest.SkipTest("pycozmo is not installed; scripts/agent/cozmo/README.md shows the pinned install")
