#!/bin/sh
{ echo "$@"; env | grep -E "^(WLR|LIBSEAT)_" | sort; } > "$SEEN"
