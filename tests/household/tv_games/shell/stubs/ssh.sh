#!/bin/bash
[ "${!#}" != true ] || exit 0
[ ! -e "$HOME/broken" ] || exit 255
cat "$HOME/$([ -e "$HOME/looked" ] && echo now || echo before)"
touch "$HOME/looked"
