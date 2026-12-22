from __future__ import annotations

import unittest


def load_tests(
    loader: unittest.TestLoader, _found: unittest.TestSuite, _pattern: str | None
) -> unittest.TestSuite:
    """
    Args:
        loader: loads the two live tests.
        _found: unused; the folder flat holds code for Home Assistant, not tests.
        _pattern: unused.

    Returns:
        The live tests.
    """
    names = [f"{__name__}.test_flat", f"{__name__}.test_zigbee"]
    return loader.loadTestsFromNames(names)
