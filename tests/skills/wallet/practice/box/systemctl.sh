#!/usr/bin/env bash
printf '%s\n' "$*" >>/var/log/systemctl.log
