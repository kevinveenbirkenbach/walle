#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
IN=(incus exec "$INSTANCE" --project "$PROJECT" --)

step() {
  printf '\n== %s\n' "$1"
}

step "Pi filesystems"
df -h -x tmpfs -x devtmpfs -x overlay

step "incus storage pools"
incus storage list -f compact
incus storage list -f csv -c n | xargs -r -n1 incus storage info

step "$INSTANCE disk usage and snapshots"
incus info "$INSTANCE" --project "$PROJECT" | grep -iE 'disk|root|snapshot|pre-|Created' | head -n 40

step "$INSTANCE root disk quota against its real use (df inside shows the whole pool)"
echo "quota: $(incus config device get "$INSTANCE" root size --project "$PROJECT")"
echo "used:  $("${IN[@]}" sh -c 'du -xsh / 2>/dev/null' | cut -f1)"

step "filesystems inside $INSTANCE"
"${IN[@]}" df -h -x tmpfs -x devtmpfs -x overlay -x fuse.fuse-overlayfs

step "docker space inside $INSTANCE"
"${IN[@]}" docker system df

step "largest docker volumes"
"${IN[@]}" sh -c 'du -sh /var/lib/docker/volumes/*/_data | sort -h | tail -n 10'

step "largest dirs under /var inside $INSTANCE"
"${IN[@]}" sh -c 'du -xh --max-depth=2 /var | sort -h | tail -n 15'

step "journal size inside $INSTANCE"
"${IN[@]}" journalctl --disk-usage
