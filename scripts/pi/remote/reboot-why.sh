#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
PATTERN='reboot|Rebooting|power ?off|Powering|shutdown|Shutting down|Reached target|under-voltage|Undervoltage|throttl|watchdog|panic|Oops|Out of memory|oom-kill|oom_reaper|thermal|Power key|unattended-upgrade|hard resetting|I/O error|EXT4-fs error|mmc|nvme.*timeout'
IDS=(-t kernel -t systemd -t systemd-logind -t systemd-shutdown -t unattended-upgrade -t needrestart -t watchdog -t incusd -t incus)

step() {
  printf '\n== %s\n' "$1"
}

step "boots known to the journal"
journalctl --list-boots --no-pager -q | tail -n 8

step "first and last kernel or systemd line of the previous boot, then the time of its very last entry"
journalctl -b -1 --no-pager -q -o short-iso -t kernel -t systemd | head -n 1
journalctl -b -1 --no-pager -q -o short-iso -n 1 -t kernel -t systemd -t systemd-shutdown
journalctl -b -1 --no-pager -q -o short-iso -n 1 | awk 'NR == 1 { print $1 }'

step "reboot, power and crash signals of the previous boot"
journalctl -b -1 --no-pager -q -o short-iso "${IDS[@]}" -g "$PATTERN" | tail -n 40

step "last 30 kernel and systemd lines of the previous boot"
journalctl -b -1 --no-pager -q -o short-iso -n 30 -t kernel -t systemd -t systemd-shutdown

step "power and watchdog signals of the current boot"
journalctl -b 0 --no-pager -q -o short-iso -t kernel -g 'under-voltage|Undervoltage|throttl|watchdog|panic|Out of memory|oom-kill|thermal|EXT4-fs error|I/O error|brownout|pmic' | tail -n 20

step "firmware throttle state, temperature and supply"
vcgencmd get_throttled
vcgencmd measure_temp
vcgencmd pmic_read_adc EXT5V_V

step "kernel crash records (pstore)"
ls -la /sys/fs/pstore /var/lib/systemd/pstore

step "wtmp records"
{ last -x -F -n 12 reboot shutdown || wtmpdb last -n 12; } | awk 'NF >= 5 && $1 ~ /^(reboot|shutdown)$/ { printf "%s", $1; for (i = 5; i <= NF; i++) printf " %s", $i; print "" }'

step "watchdog origin"
grep -rhsE '^[^#]*(RuntimeWatchdog|RebootWatchdog)' /etc/systemd/system.conf /etc/systemd/system.conf.d/ /usr/lib/systemd/system.conf.d/ || echo "no watchdog line in system.conf(.d)"

step "journal storage"
grep -rhsE '^[^#]*Storage=' /etc/systemd/journald.conf /etc/systemd/journald.conf.d/ /usr/lib/systemd/journald.conf.d/ || echo "no Storage= line"

step "incus units and autostart of $INSTANCE"
systemctl is-enabled incus.service incus.socket incus-startup.service
systemctl is-active incus.service incus.socket incus-startup.service
journalctl -b 0 --no-pager -q -o short-iso -u incus.service -u incus-startup.service -n 25
incus config get "$INSTANCE" boot.autostart --project "$PROJECT"
incus list --project "$PROJECT" -f compact -c ns
