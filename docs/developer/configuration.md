# Configuration

For developers: every settings file, the access list and the placeholders.

## The settings files

| File | Holds | Read by |
| --- | --- | --- |
| `config.env` | host names, addresses, paths; every value is documented in [config.env.example](../../inventory/config.env.example); a value set in the environment wins over the file, and a line that would change it all the same is refused by name | every script |
| `access.yml` | every access of the box, each with its reason: type, image, limits, nesting, devices, ports, LAN egress, volumes, terminal rights, accounts and secrets | `make render`, `make check-inventory` |
| `inventory/vars.yml` | the values of the templates `inventory/host_vars/*.yml.j2` and `inventory/group_vars/all.yml.j2`, each documented in `inventory/vars.example.yml` | `make render` |
| `inventory/live/vars/*.yml` | the rendered templates | `make provision`, once per host |
| `inventory/live/host_vars/*.yml` | the live inventory the deploys use | every deploy |
| `inner/SOUL.md` | the agent's charter: identity, laws, ethics, consent, how it manages itself; always loaded | the agent, cloned from `main` on every start |
| `inner/goals.yml` | the agent's goals as numbers: for each key result the baseline, the target, the source and how often it is reviewed. `null` means not measured or not set yet, `withheld` means measured but private | the agent, when it reviews its goals; cloned from `main` on every start |
| `inner/skills/**/walle-<thing>-<action>/SKILL.md` | the agent's procedures (guest consent, deploy pause, access request, model choice, accounts); the name tells them from the skills of others and says what they do; loaded only when a task needs one | the agent, cloned from `main` on every start |

These settings of `config.env` work with the values of the example; most of them name a place that something else chose:

| Setting | What it is, and when you change it |
| --- | --- |
| `INSTANCE_HOST` | the name of the container and of its host in the inventory; choose it before the first `make render`, because files and the Incus project carry it |
| `DOMAIN_PRIMARY` | the domain the agent's web address ends with; a name that only your home network knows is enough |
| `INCUS_REMOTE`, `INCUS_PROJECT` | the names under which the program `incus` on your computer finds the Pi and the project of the container; both follow from the host names |
| `INCUS_SOCKET`, `INCUS_REMOTE_SOCKET` | the two ends of the SSH tunnel to Incus: a file on your computer and the socket on the Pi |
| `BOOT_HOST_ALIAS`, `PINNED_KNOWN_HOSTS` | the name and the file under which lim stored the key of the small unlock system; `make unlock` trusts no other key |
| `SYSTEM_KNOWN_HOSTS` | the file with the key of the running Pi; the scripts read it and never add a key |
| `UNLOCK_COMMAND`, `UNLOCK_TIMEOUT` | what `make unlock` runs on the locked Pi, and how many seconds it then waits for the system |
| `INFINITO_BIN`, `ANSIBLE_BIN` | two programs of Infinito.Nexus; if you installed it outside `/opt/venvs/infinito`, change them together with `ANSIBLE_VAULT_BIN` and `PYTHON_BIN` |
| `PYTHON_BIN` | the Python beside them, for `make check-inventory`, `make test` and the wizards |
| `INVENTORY_DIR`, `INVENTORY_FILE` | the folder of the live inventory, which holds your secrets, and the list of hosts in it |
| `VARS_FILE` | the file with your values for the templates |
| `PI_APPS`, `INSTANCE_APPS` | the Infinito.Nexus roles `make provision` writes into the inventory of the Pi and of the container, separated by spaces |
| `DEPLOY_EXTRA_ARGS` | the options every deploy passes on to `infinito administration deploy dedicated` |
| `INSTANCE_WAIT` | how many seconds `make deploy-instance` waits for the container to run before it starts it itself |
| `HOME_HOST`, `HOME_IPV4` | the name and the fixed address of the second box, the one of Home Assistant; choose both before you set that box up, and never the address of walle's own box |
| `HOME_APPS` | the Infinito.Nexus roles that go into that second box |
| `BACKUP_KEEP_DAILY`, `BACKUP_KEEP_WEEKLY` | how many daily and weekly copies stay on the data disk; more copies need more space |
| `BACKUP_KEEP_MONTHLY` | the same for the monthly copies |
| `BACKUP_SECOND_PORT` | the SSH port of the server that holds the second copy; change it only when that server does not listen on 22 |
| `BACKUP_AGENT_DATA` | the folder in walle's box that the nightly copy takes: chats, memory and settings; change it only when the role `web-app-hermes` moves it |
| `BACKUP_DATABASE_CONTAINER` | the name of the database container in the box, whose content the copy takes too |
| `LOG_DIR` | the folder for the logs of the deploys and of most other steps; `make status` reads the last deploys from it |
| `HERMES_CLIENT_DIR` | for `make ask`: the folder with `auth.header` (the Authorization header of the Hermes API, as secret as a password) and `ca.crt` (the CA of the agent's web address) |

`make render` also passes these `config.env` values into the templates: `PI_HOST`, `INSTANCE_HOST`, `PI_ADDRESS`, `PI_ADMIN_USER`, `DOMAIN_PRIMARY`, `HERMES_FQDN`, `INCUS_REMOTE`, `INCUS_PROJECT`, `INSTANCE_APPS` and `HOSTS_SELF_RESOLVE`. After the first `make provision`, a changed value reaches a deploy only once you copy it from `inventory/live/vars/<host>.yml` into `inventory/live/host_vars/<host>.yml` (or re-apply every rendered value with `REPROVISION=true make provision`, see [setup guide, step 4](../guide/setup.md#4-create-the-configuration)).

## Choose the inner source

Set `WALLE_INNER_SOURCE` in `inventory/vars.yml` on the control machine. Existing inventories must add this key before their next render. Use `upstream` for `kevinveenbirkenbach/walle:main`. Use `fork` for `wallededomo/walle:inner-live`. Other values stop rendering. This selects **both** the charter and the skills. The provisioning checkout, core roles and `access.yml` stay upstream.

When walle [grows by himself](../guide/growing.md), choose `upstream` and do step 2 only: a program on the Pi checks `inner-live` and hands it over. walle must be able to push to that branch then, so do not protect it as step 1 says.

1. Before opting in, create `inner-live` in the fork from a reviewed upstream commit. Protect it against direct pushes and require operator review. Keep `inner/SOUL.md` identical to reviewed upstream. Do not select an unprotected branch.
2. Run `make render`. Inspect `applications.web-app-hermes.services.hermes.charter` in the rendered instance variables. For an existing installation copy only that block as described above, then snapshot and run `make deploy-instance` from the trusted control checkout. Check the source and loaded skills.
3. Develop reversible local changes on topic branches in the fork. Use pull requests for review, including upstream contributions. Keep private settings in the inner inventory. Selecting a source does not grant merge rights, install a sync job or change the approval rules for local or external work.
4. To revert, select `upstream`, render and deploy the same block again. Restore the snapshot if checks fail.

## access.yml and make check-inventory

[access.yml](../../access.yml) is the one place that lists what the box may reach. `make render` takes the box (type, image, limits, autostart, nesting, snapshot certificate), the devices (`gid`, `gpu`, `unix_char`, `usb`, `hotplug`, and for Hermes `agent.allowlist` and `agent.hotplug`), the ports (`network.proxies`), the LAN egress and the terminal rights from it; `inventory/vars.yml` holds only the values around them. To grant the box more, change access.yml with a reason, never the inventory alone. One thing comes only from you: `devices.wifi` says that the box may have a WiFi adapter, and its name, for example `wlx00c0ca123456`, holds its hardware address, so write it only into your own `host_vars/<PI_HOST>.yml` as `devices.wifi`.

`make check-inventory` compares a live inventory with access.yml, reading only the instance subtree of `svc-virt-incus` and the settings of the VPN tunnel in the Pi file, and `ROBOT_DEVICE_ALLOWLIST`, `ROBOT_DEVICE_HOTPLUG` and the Hermes terminal in the instance file. It never prints a vaulted or any other value beyond a device path, USB id, port or limit.

| Result | When |
| --- | --- |
| `BLOCK:` (exit 1) | the inventory grants more than access.yml: a device, USB id, port, LAN egress entry or allowlist path not in it; GPU, nesting, snapshot certificate or a WiFi adapter on where access.yml says off, or a flag that is no plain true or false (a quoted or vaulted value); a higher or missing limit; another `gid`, instance type or terminal mode above it; a shared directory or volume not in it; snapshots not required where access.yml requires them |
| `WARN:` | the inventory grants less or differs harmlessly: a device or port missing, a lower limit, another image, autostart, no `gid` |
| `OK:` | the file matches access.yml |

While the VPN tunnel is switched on, its settings (`applications.svc-net-wireguard.networks.provider` in the Pi's host_vars) are compared as well: it may open nothing that access.yml does not list, and it must hold the box.

It checks the deployed `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` by default. Point it at an inventory kept elsewhere with `CHECK_PI_VARS` and `CHECK_INSTANCE_VARS`:

```bash
CHECK_PI_VARS=/path/to/inventory/host_vars/<PI_HOST>.yml CHECK_INSTANCE_VARS=/path/to/inventory/host_vars/<INSTANCE_HOST>.yml make check-inventory
```

`make deploy-pi` and `make deploy-instance` run it first, each on the one file it deploys, and stop at a `BLOCK:` line. So an entry in the Pi's file never holds up a new key for the instance. `make test` runs the unit tests of the check.

## Placeholders

Two kinds of placeholders mark what is still missing:

| Placeholder | Meaning | Who refuses while one is left |
| --- | --- | --- |
| `<set: ...>` | a value you fill in in `inventory/vars.yml` | `make provision` |
| `<vault: ...>` | a secret rendered into `host_vars`; replace it with the output of `ansible-vault encrypt_string` ([setup guide, step 4.3](../guide/setup.md#4-create-the-configuration)) | every deploy |

`make provision` generates every other secret itself, so you never write it anywhere: the `secrets.credentials` entries of the provisioned roles (for `web-app-hermes`: `litellm_api_key`, `api_server_key`, `webui_password`, `sso_proxy_cookie_secret`; for `svc-ai-litellm`: `master_key`, `ui_password`, `database_password`; the `svc-db-postgres` passwords), the users' passwords and the instance's become password.

## Options from upcoming Infinito.Nexus requirements

These values render nothing until you set them, except the access.yml rights, which always render; use them only with a core checkout that implements the requirement.

| Value | Requirement | Effect |
| --- | --- | --- |
| `HOSTS_SELF_RESOLVE=true` (config.env) | 150, local hosts entries | `sys-hostname` writes the `/etc/hosts` entries; `make local-dns` and `make deploy-instance` then skip their own entries on the Pi and in the instance |
| `HERMES_MODEL` | 151, role model manifest | the gateway alias Hermes chats with; 151 adds a hardware-aware pick of local models for small arm64 hosts |
| `HERMES_VAULT_URL`, `HERMES_VAULT_PATH` | 152, agent vault in Nextcloud | `HERMES_VAULT_URL` turns on a KeePassXC database in the agent's own Nextcloud at that URL (`HERMES_VAULT_PATH` picks the file, empty keeps the role's default); renders two more `<vault: ...>` placeholders under `secrets.credentials` (Nextcloud app password, master password) |
| `rights.terminal_mode` (access.yml) | 153, terminal modes | `sandbox`, `user` or `root` inside the instance; `root` is refused outside an Incus guest |
| `rights.terminal_snapshot_required` (access.yml), `HERMES_SNAPSHOT_API`, `HERMES_SNAPSHOT_SERVER_CERTIFICATE` | 153, terminal snapshots | rendered only with terminal mode `user` or `root`, which refuse to deploy without a restore point. Either give them snapshots: `INCUS_API_ENABLED: true` and `box.snapshot_certificate.enabled: true` in access.yml (needs Incus 6.0.6 or newer on the Pi, for example from Zabbly; Debian's 6.0.4 cannot issue the snapshot certificate), `HERMES_SNAPSHOT_API` the Incus API URL as the instance reaches it and `HERMES_SNAPSHOT_SERVER_CERTIFICATE` the path of the Pi's Incus server certificate (PEM) inside the instance; the instance then snapshots itself before every deploy and daily. Or set `rights.terminal_snapshot_required.value: false`: the terminal then runs with no restore point, so whatever the agent breaks with sudo stays broken |
