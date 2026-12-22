#!/usr/bin/env bash
# Param: $@ - an ssh command line; the remote command runs on this computer with /srv/homedisk mapped to HOME_DISK_ROOT, and findmnt answers with HOME_DISK_MOUNTS
set -uo pipefail
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o | -l) shift 2 ;;
    -*) shift ;;
    *) break ;;
  esac
done
shift
command="$*"
printf '%s\n' "$command" >>"$HOME_DISK_ROOT/../commands"
case "$command" in
  "findmnt "*) [ -d "$HOME_DISK_ROOT/shared" ] && printf '%b\n' "$HOME_DISK_MOUNTS" ;;
  *) bash -c "cd '$HOME_DISK_ROOT' && ${command//\/srv\/homedisk/$HOME_DISK_ROOT}" ;;
esac
