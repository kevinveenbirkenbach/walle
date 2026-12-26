#!/usr/bin/env bash
# Param: $1 - folder of that unit file, such as /etc/systemd/system/walle-cozmo.service.d
# Param: $2 - name under which the service finds the secret in CREDENTIALS_DIRECTORY
# Param: stdin - the secret
set -euo pipefail
umask 077

folder="$1" name="$2"
install -d -m 0755 "$folder"
{
  printf '[Service]\n'
  systemd-creds encrypt --with-key=host --name="$name" --pretty - -
} >"$folder/$name.conf.new"
mv "$folder/$name.conf.new" "$folder/$name.conf"
