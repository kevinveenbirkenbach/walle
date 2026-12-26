#!/bin/bash
left=$DEAF
end() { [ "$left" -eq 0 ] && echo "${0##*/}" >>"$HOME/ended" && exit 0; left=$((left - 1)); }
trap end TERM
echo on
while true; do sleep 0.05; done
