#!/usr/bin/env bash
cat >/dev/null; printf '%s: !vault |\n  1\n' "${@: -1}"
