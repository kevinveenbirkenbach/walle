#!/usr/bin/env bash
# Env: BOX - folder that stands for the box
printf '%s %s\n' "$(basename "$0")" "$*" >>"$BOX/log"
