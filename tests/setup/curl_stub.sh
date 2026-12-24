#!/usr/bin/env bash
# Param: -d - body of the request, kept in the file $STUB_REQUEST
# Param: -o - file that gets the answer
while [ $# -gt 0 ]; do
  case "$1" in
  -d) printf '%s' "$2" >"$STUB_REQUEST" ;;
  -o) printf '%s' '{"output": [{"type": "message", "content": [{"text": "I read it"}]}]}' >"$2" ;;
  esac
  shift
done
printf 200
