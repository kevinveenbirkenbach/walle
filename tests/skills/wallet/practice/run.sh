#!/usr/bin/env bash
# Param: $@ - the plays: words, bitcoin, way, lightning, handshake, without, or one part of a play such as lightning.Lost
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
cd "$REPO"

docker build --quiet --file tests/skills/wallet/practice/Dockerfile --tag walle-wallet-practice . >/dev/null

plays=()
for part in "$@"; do
  plays+=("tests.skills.wallet.practice.plays._$part")
done
exec python3 -B -m unittest --verbose --durations 0 "${plays[@]}"
