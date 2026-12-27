#!/usr/bin/env bash
# Param: $1 - run, or what bank.py knows: begin, give, mine, address, balance
# Param: $2 - with run: the address the bank listens on; otherwise what bank.py needs
set -euo pipefail
PLACE=/var/lib/walle-wallet/bank

if [ "$1" != run ]; then
  exec python3 -I "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/bank.py" "$@"
fi
exec /usr/bin/node /opt/walle-wallet/hsd/node_modules/hsd/bin/node --network=regtest --prefix="$PLACE" --host="$2" \
  --listen=true --bip37=true --api-key=play --http-port=15037 --wallet-http-port=15039 --no-dns --no-rs --no-ns --log-file=false
