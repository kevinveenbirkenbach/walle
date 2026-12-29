#!/usr/bin/env bash
# Env: AGE - seconds since the tunnel was heard of; without it there is no tunnel
[ -v AGE ] || exit 0
printf 'one\t0\ntwo\t%s\n' "$(($(date +%s) - AGE))"
