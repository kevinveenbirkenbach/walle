# Inventories

walle splits its configuration into two Infinito.Nexus inventories. The split follows the trust boundary of the box: the outer inventory builds the cage, the inner inventory is what the agent does inside it.

| | Outer inventory | Inner inventory |
| --- | --- | --- |
| Describes | the Pi host and the box: Incus, storage pool, devices, network rules, egress | everything inside the box: the agent, its gateway, models, chat bridges, own tools |
| Maintained by | the operator and the operator's integrator agent | the agent itself, through its own account on the operator's Git server |
| Merged by | humans only | the agent |
| Deployed with | Infinito.Nexus from the control host | Infinito.Nexus from inside the box |

Neither inventory lives in this repository. Both are private repositories on the operator's Git server, because they hold vaulted secrets and personal settings. `make guard-settings REPO=<folder of the repository>` keeps a commit with a secret in plain text out of every branch of that folder, and `make check-settings REPO=<folder of the repository>` looks through the commits there are. Today the scripts here keep both hosts in one live inventory under `inventory/live/` (git-ignored); the split moves each host into its own repository.

## This repository

This repository holds only what is general and public:

- [access.yml](../../access.yml), the one place that lists every access of the box with its reason;
- the templates in [inventory/](../../inventory) that both inventories start from;
- the scripts in [scripts/](../../scripts) that build, unlock and deploy the Pi;
- this documentation.

It is written so that the agent can read it and rebuild the whole setup on its own. It never holds passwords, keys, host names of private services or personal data.

## access.yml

[access.yml](../../access.yml) is the single point of truth for everything the box may reach: its type, image and limits, nesting and snapshot certificate, the devices (`gid`, `gpu`, `unix_char`, `usb`, `hotplug`, `wifi`, and for Hermes `agent.allowlist` and `agent.hotplug`), the ports forwarded into it, its LAN egress, volumes, the terminal rights inside it, and the accounts and secrets it holds. `make render` takes all of these from access.yml, except the name of the WiFi adapter, which holds its hardware address and stands only in your inventory, so the templates and the variables in `inventory/vars.yml` hold no access of their own. Every widening of the box is a change to access.yml with a reason, reviewed by a human.

## make check-inventory

`make check-inventory` compares an outer inventory with access.yml. It reads only `applications.svc-virt-incus.services.incus.instances.<INSTANCE_HOST>` and `applications.svc-net-wireguard.networks.provider` from the Pi's host_vars and `ROBOT_DEVICE_ALLOWLIST`, `ROBOT_DEVICE_HOTPLUG` plus `applications.web-app-hermes.services.hermes.terminal` from the instance's host_vars. Vaulted values are replaced before parsing, and a message names only the key path and the offending device path, USB id, port or limit.

- `BLOCK:` lines, exit 1: a widening. The inventory passes a device, USB id, port, LAN egress entry or allowlist path that access.yml lacks; turns on GPU, nesting, the snapshot certificate or a WiFi adapter where access.yml keeps them off; sets a limit above access.yml or none; uses another `gid` or instance type; sets a shared directory or a volume access.yml lacks; ranks the terminal mode higher (sandbox, user, root); or drops required snapshots.
- `WARN:` lines: narrowing or neutral drift, such as a missing device or port, a lower limit, another image, another autostart or no `gid`.
- `BLOCK:` as well, while the VPN tunnel is switched on: `applications.svc-net-wireguard.networks.provider` in the Pi's host_vars opens something access.yml does not list, or it does not hold the box. Its `enabled` must be true or false without quotes, also while the tunnel is off, because core accepts nothing else.
- `OK: <file> matches access.yml` when nothing differs.

It checks the deployed `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` by default; set `CHECK_PI_VARS` and `CHECK_INSTANCE_VARS` (in `config.env` or on the command line) to the host_vars files of your outer inventory. Both settings count for `make check-inventory` alone: `make deploy-pi` and `make deploy-instance` run the same check, each on the one file it deploys, and stop at a `BLOCK:` line.

## Rules for the agent

- Inside the box the agent may change anything, including granting itself more rights there.
- It deploys every change through Infinito.Nexus from its inner inventory, never by hand, so every state can be rebuilt from Git.
- It takes a snapshot of the box before it changes itself, when the box offers one, and rolls back when the checks turn red. Without one it keeps a copy of what it changes, and asks before a change it could not undo.
- It never changes the outer inventory directly. It asks for a change with a pull request.

## How an outer pull request is judged

1. The agent opens a pull request against the outer inventory and explains why it needs the change.
2. The integrator runs `make check-inventory` on the changed files and compares them structurally with the templates of this repository: which keys are new, which differ from the template, which widen the box (devices, egress, ports, rights). A `BLOCK:` line is a widening.
3. Changes that stay within the template's structure and do not widen the box can be recommended for merge. Every widening is pointed out explicitly.
4. A human reviews and merges, or declines. The integrator never merges.
5. The operator deploys the outer inventory from the control host (`make deploy-pi`).

When the template itself should change, the pull request goes to this repository instead, and the same human review applies.
