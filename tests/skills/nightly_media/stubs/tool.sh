#!/bin/sh
pwd > "$0.log"
printf "%s\n" "$@" >> "$0.log"
