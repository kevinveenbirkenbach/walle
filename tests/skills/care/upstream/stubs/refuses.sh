#!/bin/sh
# Param: STAND_IN - the folder of the test: refused holds what the server answers, refused.at the branches it refuses
grep -q "$(cat "$STAND_IN/refused.at")" || exit 0
cat "$STAND_IN/refused" >&2
exit 1
