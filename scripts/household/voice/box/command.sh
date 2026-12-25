#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - listen, guard, alone, left, mute, unmute, status, settings, check or ended
cd /usr/local/lib/walle-voice || exit 1
umask 0022
exec /opt/walle-voice/bin/python -m scripts.household.voice /run/walle /var/lib/walle-voice/keep /etc/walle-voice/voice.toml "$@"
