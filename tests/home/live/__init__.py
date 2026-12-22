from __future__ import annotations

import unittest
from pathlib import Path


def load_tests(
    loader: unittest.TestLoader, _found: unittest.TestSuite, _pattern: str | None
) -> unittest.TestSuite:
    """
    Args:
        loader: loads the live tests.
        _found: unused; the folders flat and inside hold code for Home Assistant.
        _pattern: unused.

    Returns:
        The tests of every test_*.py file in this folder.
    """
    files = sorted(Path(__file__).parent.glob("test_*.py"))
    return loader.loadTestsFromNames([f"{__name__}.{file.stem}" for file in files])
