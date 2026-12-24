# Test on the Pi: VPN

Commands with `make` run on the control host. The tunnel lies around walle's box, so walle cannot run them. Steps 2 and 7 run inside the box; walle can do them himself. They show a checksum instead of the address.

Before you start: an active plan and a fresh file, see [docs/household/vpn.md](../../docs/household/vpn.md).

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make deploy-pi` | last line ends with `OK: <PI_HOST> deployed, log ...` |
| 2 | in the box: `curl -4s https://api.ipify.org \| sha256sum` | a checksum; note it |
| 3 | `make setup-vpn` | `FAIL: FILE is missing; ...`. A sentence about core or the firewall instead means: stop, core's change is missing in the checkout or on the Pi. |
| 4 | `make setup-vpn FILE=<path>`, answer `no`, then `yes` | `OK` in steps 1, 3 and 4, no key on the screen, the file is gone |
| 5 | `make check-inventory` | `OK: ... matches access.yml` for the Pi |
| 6 | `make deploy-pi` | last line ends with `OK: <PI_HOST> deployed, log ...` |
| 7 | in the box: `curl -4s https://api.ipify.org \| sha256sum` | another checksum than in step 2 |
| 8 | `make vpn-check`, answer `yes` | five times `yes`, last line `OK: ...` |
| 9 | `make vpn-check`, answer `yes`, press Ctrl+C while `2/3` is the last line | `OK: the tunnel runs again`; wait a minute, then `make vpn-check` once more: five times `yes` |
| 10 | `make vpn-off`, `make deploy-pi`, then step 2 again | the checksum of step 2; `make vpn-on` and `make deploy-pi` bring the tunnel back |
