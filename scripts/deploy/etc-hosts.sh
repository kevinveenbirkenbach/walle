#!/bin/sh
# Param: $1 - the host name to map to 127.0.0.1
# Param: $2 - the marker that ends the managed /etc/hosts line
set -eu
line="127.0.0.1 $1 $2"
if ! grep -qxF "$line" /etc/hosts; then
  sed -i "/ $2\$/d" /etc/hosts
  printf '%s\n' "$line" >>/etc/hosts
fi
getent hosts "$1"
