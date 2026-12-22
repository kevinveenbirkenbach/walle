#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - listen, mute, unmute, status, settings, check or ended
cd /usr/local/lib/walle-voice || exit 1
umask 0002
exec /opt/walle-voice/bin/python -m scripts.voice /etc/walle-voice/voice.toml "$@"
