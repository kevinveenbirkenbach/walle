#!/bin/sh
# Param: $@ - words for python: -P -m walle_upstream and what that program gets
# Param: REAL_PYTHON - the python that does the work
# Param: AT_HOME - starts the program with the second reader of the test
exec "$REAL_PYTHON" "$AT_HOME" "$@"
