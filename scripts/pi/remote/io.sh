#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes (unused, passed by run.sh)
# Param: $2 - Incus project of that instance (unused, passed by run.sh)
set -uo pipefail

step() {
  printf '\n== %s\n' "$1"
}

step "kernel I/O, loop, btrfs, nvme and memory errors today"
journalctl -k --since today --no-pager -o short-iso | grep -i -E 'loop|btrfs|nvme|i/o error|blk_update|csum|EXT4-fs error|oom|hung_task' | tail -60

step "btrfs device error counters of every btrfs pool"
incus storage list -f csv -c nd | grep ',btrfs$' | cut -d, -f1 | xargs -r -I{} btrfs device stats /var/lib/incus/storage-pools/{}

step "loop devices"
losetup -l --noheadings -O NAME,SIZELIMIT,BACK-FILE,DIO

step "filesystem of the loop backing files"
df -h /var/lib/incus

step "Pi memory and swap"
free -h
