#!/usr/bin/env bash
# Param: $@ - what the laptop would run under the name this file has
set -euo pipefail
printf '%s %s\n' "${0##*/}" "$*" >>"$CALLS"
[[ "${0##*/} $*" != "docker run "*"--gpus=all"* || -n "$HAS_GPU" ]]
