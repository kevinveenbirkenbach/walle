#!/usr/bin/env bash
# Env: RESULTS - how the jobs folders, tests and journey ended, in this order
# Env: JOURNEY - false when the long test is not needed, the only reason to skip it
[[ "$RESULTS" = "success success success" ]] || [[ "$JOURNEY" = false && "$RESULTS" = "success success skipped" ]]
