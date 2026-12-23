# If something goes wrong

Find what you see in the left column.


| What you see | What it means | What you do |
| --- | --- | --- |
| `FAIL: a local incus daemon is active` | Your computer runs its own Incus server. | Stop and disable it (`sudo systemctl disable --now incus.service incus.socket`), then run [step 1.4](setup.md#1-prepare-your-computer) again. |
| `make unlock` hangs or is refused | The Pi is off, has another address, or the unlock fingerprint does not match. | Check cable, power and `PI_ADDRESS`. Never delete the fingerprint to "make it work". |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | The Pi shows a different fingerprint than before. | Stop. Either the system was reinstalled or someone is in between. Check on the Pi's own screen as in [step 3.2](setup.md#3-unlock-the-pi-and-check-its-fingerprint). |
| A deploy step ends with `FAIL` | The log has an error. | Open `logs/deploy-<host>.log` and search for `[ERROR]` or `fatal:`. Fix it and run the same command again. |
| The deploy refuses because of a placeholder | A `<vault: ...>` is left in `host_vars`. | Do [step 4.3](setup.md#4-create-the-configuration) for the value it names. |
| The browser cannot find `hermes.ai...` | Your computer does not know the address. | Run `make local-dns` again. |
| The chat does not answer | The API key is wrong or out of credit. | Check the key in your provider's console, vault a new one, run `make deploy-instance`. |
| The chat answers `HTTP 503 ... authentication database is temporarily unreachable` | LiteLLM lost its PostgreSQL container. | `make diagnose-containers` shows which containers run and `make diagnose-postgres` why PostgreSQL is down (state, health checks, counts of server events, no log text); `make db-up` prints why PostgreSQL stopped as counts of error classes, recreates it and then LiteLLM from their compose projects (dropping a network endpoint a hard kill left behind; volumes stay; a container that is gone entirely comes back from `/opt/compose/<name>`, but only while every volume it mounts still exists) and waits up to 600 s for each to report healthy, stopping before LiteLLM when PostgreSQL does not. |
| `[Errno 28] No space left on device` | The Incus storage pool on the Pi is full. | `make diagnose-disk` shows where the space went; `make pool-grow SIZE=200GiB` grows the pool, then set the same `size` in the Pi's host_vars. |
| Hermes answers `502`, or walle reports `disk I/O error` on `state.db` while `df` shows free space | The instance's own root disk quota is full; `df` inside the container shows the whole pool, not the quota. | `make diagnose-disk` prints the quota next to the real use; `make diagnose-hermes` shows the container state and error counts; `make diagnose-io` rules out kernel, btrfs and memory errors. `make disk-grow SIZE=120GiB` raises the quota live, `make hermes-start` then recreates Hermes from its compose project, dropping the network endpoint a hard kill left behind; finally set the same `limits.disk` in the Pi's host_vars. |
| The Pi rebooted by itself or the container did not start after a boot | Power, watchdog, crash or a stopped Incus daemon. | `make diagnose-reboot` collects the signals of the previous boot and the autostart state; it keeps no user names or addresses, and `make diagnose-containers` reports only counts and classes of errors, no log text. Every run of these diagnoses deletes `logs/pi-*.log` files, and the chat log `logs/ask.log`, that have not changed for 7 days; deploy logs stay. |
| Hermes runs but sees no camera | The camera was unplugged or switched off when Hermes was created; the camera is a hotplug device, so Hermes starts without it, and Docker hands a device to a container only when it is created. | Switch the camera on, then `make diagnose-devices` shows whether the Pi and the instance see it and which devices Hermes got; `make hermes-start` recreates Hermes with the camera. A camera plugged in while Hermes runs also needs `make hermes-start` before Hermes can use it. |
| You want to talk to walle from the terminal | | Write the message into a file and run `make ask MESSAGE=<file>`; message and answer land in `logs/ask.log`. walle keeps one conversation per name (`walle-terminal`, or `make ask MESSAGE=<file> CONVERSATION=<name>`), so he remembers your earlier messages there. |

Every `make diagnose-*`, `db-up`, `pool-grow`, `disk-grow` and `snapshot` step runs its script from `scripts/pi/remote/` as root on the Pi and writes `logs/pi-<script>.log`. Run `make snapshot` before every `make deploy-instance`; it creates `pre-deploy-<UTC time>` of the container.

The log files can contain passwords. Never post them online as a whole; copy only the error line. Delete `logs/` once a deploy is green and you no longer need it.
