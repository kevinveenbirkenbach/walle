#!/usr/bin/env bash
set -euo pipefail
find tests/household/cozmo -name 'test_*.py' -print0 | xargs -0 -P 4 -n 1 python -m unittest
