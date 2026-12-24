#!/usr/bin/env bash
# Param: $@ - what a make target passes on; kept in the file said, one per line
set -uo pipefail
printf '%s\n' "$@" >said
