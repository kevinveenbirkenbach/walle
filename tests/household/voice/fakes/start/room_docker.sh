#!/bin/sh
case "$*" in *"get platform_toolsets.api_server"*) printf "%s\n" "$LIST" ;; *"config get"*) echo x ;; *"sh -c"*) cat >/dev/null ;; esac
