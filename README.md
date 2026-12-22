# walle

walle is your own AI helper that lives in a small box on your desk.

You talk to it in your web browser or in a chat app (Matrix). It answers like a chatbot, but it runs on **your** hardware, inside a locked box, and it can only touch what you allow.

This repository holds everything you need to build one: the scripts for every step, fill-in-the-blanks configuration files, and this guide. It contains **no passwords or keys**. You add your own, and they stay on your computers.

## Contents

- [What you get](#what-you-get)
- [What you need](#what-you-need)
- [Words you will meet](#words-you-will-meet)
- [The whole set-up at a glance](#the-whole-set-up-at-a-glance)
- [Step by step](#step-by-step)
- [If something goes wrong](#if-something-goes-wrong)
- [For advanced users](#for-advanced-users)
- [Documentation](#documentation)
- [License](#license)

## What you get

- A Raspberry Pi 5 whose disk is encrypted. A thief who takes it gets nothing.
- Inside it, a sealed-off box (a container) running the AI agent [Hermes Agent](https://hermes-agent.nousresearch.com/).
- A web page where you chat with the agent.
- Optional: a chat account on Matrix or a Telegram bot, so you can write to the agent from your phone.
- Updates with one command, done by [Infinito.Nexus](https://github.com/infinito-nexus/core).

## What you need

Tick each box before you start. Plan about two hours for the first build.

**Hardware**

- [ ] Raspberry Pi 5 with 8 GB RAM (16 GB if you want to run AI models on the Pi itself)
- [ ] The official 27 W USB-C power supply and the active cooler
- [ ] An SSD with at least 256 GB, on an M.2 HAT (NVMe) or over USB. **Not** an SD card: it is too slow and wears out.
- [ ] A network cable from the Pi to your router
- [ ] Optional: sensors, servos or a camera for the agent

**Your own computer** (this guide calls it the *control host*)

- [ ] A Linux computer (Arch, Manjaro, Debian or Ubuntu) on the same network as the Pi
- [ ] An SSH key (`ls ~/.ssh/*.pub` shows one; if not, run `ssh-keygen -t ed25519`)

**Accounts**

- [ ] An API key from an AI provider (for example OpenAI or Anthropic). Create a **separate** workspace with a spending limit, so a mistake can never cost you much. Everything you write in the chat goes to that provider; Anthropic, OpenAI and OpenRouter process it in the USA, outside the EU.
- [ ] Optional: a Matrix account for the bot, or a Telegram account to create a bot with

**A password manager**

- [ ] You will create three passwords you must never lose: the disk passphrase, the sudo password of the admin user and the vault password. Store each in a password manager right away.

## Words you will meet

| Word | Meaning |
| --- | --- |
| Control host | Your own Linux computer. You type every command there, never on the Pi. |
| Pi | The Raspberry Pi 5, the box on your desk. |
| Container / instance | A sealed-off box inside the Pi. The agent lives there and cannot reach the rest of the Pi. walle uses [Incus](https://linuxcontainers.org/incus/) for it. |
| LUKS passphrase | The password that unlocks the Pi's encrypted disk after every power-on. |
| SSH | The safe remote connection from your computer to the Pi. |
| Host key | The Pi's fingerprint. It proves you talk to your Pi and not to an impostor. |
| Inventory | The configuration files that describe your Pi and your agent. |
| Vault | Encrypted values inside the inventory. The *vault password* opens them. |
| Deploy | Installing or updating everything on the Pi with one command. |
| Hermes | The AI agent program. |
| LiteLLM | A switchboard that forwards the agent's questions to the AI model. |
| Matrix | An open chat network, like WhatsApp but self-hostable. |

In commands, a word in `CAPITALS` (such as `PI_HOST`) is a setting from your `config.env` file. A word in `<angle brackets>` is a placeholder: replace it, brackets included.

## The whole set-up at a glance

| # | You do | Command |
| --- | --- | --- |
| 1 | Prepare your computer | `make install-incus-client` |
| 2 | Write the encrypted system onto the SSD | `lim --type guided` |
| 3 | Unlock the Pi and check its fingerprint | `make unlock` |
| 4 | Create the configuration | `make render`, then `make provision` |
| 5 | Install everything | `make deploy` |
| 6 | Say hello in the browser | open `https://hermes.ai.<DOMAIN_PRIMARY>` |
| 7 | Optional: chat from your phone over Matrix or Telegram | `make setup-account` (or `make setup-matrix`) or `make setup-telegram` |
| 8 | Optional: let the agent work on GitHub | `make setup-github` |
| 9 | Optional: hand the agent your KeePass database | `make setup-vault` |
| 10 | Optional: give the gateway your AI provider keys | `make setup-llm-keys` |

Every script prints `OK: ...` when a step worked and `FAIL: ...` with the reason when it did not. A `FAIL` never leaves things half-done in a dangerous way: fix the reason and run the same command again.

## Step by step

### 1. Prepare your computer

1. Install Infinito.Nexus as its [installation guide](https://github.com/infinito-nexus/core/blob/feature/walle/docs/administration/installation.md) explains, but from the branch `feature/walle` instead of `main` (`git checkout feature/walle` in the checkout). walle needs the role `svc-virt-incus` and the provision option `--become-password-stdin`, which exist only on that branch until it is merged; on `main`, `make provision` fails. The scripts expect the checkout in `INFINITO_DIR` and the programs in `/opt/venvs/infinito/bin`; that environment must include the `community.general` Ansible collection.
2. Install [Linux Image Manager](https://github.com/kevinveenbirkenbach/linux-image-manager), the tool that writes the encrypted system onto the SSD:

   ```bash
   package-manager install lim
   ```

3. Download this repository and enter it:

   ```bash
   git clone https://github.com/kevinveenbirkenbach/walle.git
   cd walle
   ```

4. Install the Incus client (only the client: your computer does not run containers itself):

   ```bash
   make install-incus-client
   ```

   You should see `OK: incus client installed, no local daemon running`.

5. Create your two settings files from the examples:

   ```bash
   cp config.env.example config.env
   cp inventory/vars.example.yml inventory/vars.yml
   ```

6. Open both files in a text editor and fill in every value. `inventory/vars.yml` explains each value right next to it; [config.env.example](config.env.example) explains every value of `config.env` and holds a working value for each; every script stops with the name of a missing one. Git ignores both files, so your values never end up online.

   What the box may reach (its size, devices, ports, LAN access and terminal rights) is not in these files: [access.yml](access.yml) lists it, each access with its reason. Change it only to grant or take away an access.

   walle talks to Anthropic by default. To use another provider instead, set in `inventory/vars.yml`: `API_ANTHROPIC: false`, `API_OPENAI: true` (or `API_OPENROUTER: true`) and a `HERMES_MODEL` of that provider, for example `openai/gpt-5.4-mini` or `openrouter/auto`.

### 2. Write the encrypted system onto the SSD

1. Connect the SSD to your computer and run:

   ```bash
   lim --type guided
   ```

   The wizard encrypts the disk (LUKS), sets up the remote unlock over a Tor onion service and creates your admin user. You do not choose any of this: it always does all three.
2. Answer the questions in this order:

   | lim asks | You answer |
   | --- | --- |
   | `Press Enter to execute or Ctrl+C to cancel...` | Enter |
   | `Continue?` | `y` |
   | `Which distribution`, then `Pick a number or name:` | `raspios` |
   | `Which Raspberry Pi OS image`, then `Pick a number or name:` | `lite64` (arm64, runs on the Raspberry Pi 5) |
   | `Continue WITHOUT verification?` | `y` to go on: lim's catalog pins no checksum for the always-latest Raspberry Pi OS download, so lim cannot check it; it comes over HTTPS from `downloads.raspberrypi.com` |
   | `Please type in the name of the device: /dev/` | the SSD's name from the list lim shows, for example `sda` |
   | `Retype the device name (...) to confirm ERASE of ...` | the same name again; everything on the SSD is erased |
   | `Hostname for the system:` | exactly your `PI_HOST` from `config.env` |
   | `Login username to create on the system (default pi):` | your `PI_ADMIN_USER` from `config.env` |
   | `Password for ... (used for sudo; SSH login stays key-only):`, then `Repeat the password ...` | a strong sudo password; save it in your password manager, `make provision` asks for it in step 4 |
   | `Path to the SSH PUBLIC key (unlocks AND logs in):` | the full path of your public key, for example `/home/<your user>/.ssh/id_ed25519.pub`; not `~/...`, because lim runs as root and would read root's home |
   | `Install qemu-user-static and register binfmt now?` (only if your computer cannot run arm64 programs yet) | `y` |

   Then the build runs on its own, except for the disk encryption: answer `Are you sure? (Type 'yes' in capital letters):` with `YES`, then type the disk passphrase at `Enter passphrase for ...`, again at `Verify passphrase:`, and a third time when lim opens the new disk (`Enter passphrase for ...`). Save it in your password manager **now**.
3. At the end lim prints the onion address and `Pinned the initramfs host key as boot.<PI_HOST> in ~/.ssh/config.` It stored the fingerprint of the small unlock system as `boot.<PI_HOST>` in `~/.config/lim/known_hosts` and wrote a `Host boot.<PI_HOST>` block into `~/.ssh/config` with the onion address as `HostName` and your private key as `IdentityFile`. `make unlock` only talks to exactly this fingerprint, but over your home network: it uses that block with `PI_ADDRESS` instead of the onion address. `lim --type remote-unlock` unlocks over Tor from anywhere. If that line is missing, `make unlock` refuses to start: build the SSD again.
4. Put the SSD into the Pi, plug in the network cable, then the power.
5. In your router, give the Pi a fixed address by its MAC address (so the unlock system gets the same one) and write it into `PI_ADDRESS`.

### 3. Unlock the Pi and check its fingerprint

The Pi's disk is locked after every power-on. You unlock it from your computer.

1. Run:

   ```bash
   make unlock
   ```

   Type the disk passphrase when asked. You see nothing while typing; that is normal. Nothing is saved or logged.

   You should see `OK: <PI_HOST> booted; its sshd presents the trusted key`.

2. **Only the very first time:** the unlocked Pi shows a new fingerprint that your computer does not know yet. `make unlock` then ends with `OK: the disk of <PI_HOST> is unlocked ...` and prints the new fingerprint as `new key: SHA256:...`. It never trusts that key for you. Check it is really yours:
   1. On the Pi itself (screen and keyboard attached) run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. It prints a `SHA256:...` fingerprint.
   2. On your computer run `ssh PI_ADMIN_USER@PI_ADDRESS` (with your values). It shows a fingerprint and asks whether to continue.
   3. Answer `yes` **only** if all three fingerprints (`make unlock`, the Pi's screen, the `ssh` question) are identical. Otherwise answer `no` and stop.

3. From then on, `make hostkey-verify` checks the fingerprint on every run. It never accepts a changed fingerprint. A changed fingerprint means: stop and find out why.
4. The Pi needs at least `MIN_FREE_GB` (default 100 GB) of free disk space; step 5 checks it for you.

### 4. Create the configuration

1. Turn your settings into configuration files:

   ```bash
   make render
   ```

2. Create the inventory. You are asked once for the sudo password of `PI_ADMIN_USER` (the one you gave lim in step 2); it is stored encrypted and never shown:

   ```bash
   make provision
   ```

   This also creates the vault password file `inventory/live/.password`. **Copy it into your password manager now.** Without it, your configuration cannot be opened again. All other app passwords are generated for you.

3. Your API key is still missing. Open each file in `inventory/live/host_vars/` and look for `<vault: ...>`. Replace each one with an encrypted value. This command reads the secret from your keyboard, so it never lands in your shell history:

   ```bash
   /opt/venvs/infinito/bin/ansible-vault encrypt_string --vault-password-file inventory/live/.password --prompt
   ```

   At `Variable name (enter for no name):` type the name in front of the placeholder's colon on its line, for example `api_key` for `api_key: "<vault: ...>"` or `vault_master_password` for `vault_master_password: "<vault: ...>"`. At `String to encrypt (hidden):` paste the secret and press Enter; you see nothing while typing, and the Enter does not become part of the secret. The command prints `<key name>: !vault |` and an indented block: replace the **whole** placeholder line with it, keep the line's indentation and indent the block below it the same amount more. Run the command once for each placeholder.

The install refuses to start while a `<vault: ...>` placeholder is left, so you cannot forget one. `make provision` never overwrites files you already have: it skips a host whose file exists, so after a `FAIL` you can simply run it again. `REPROVISION=true make provision` re-applies the rendered values over the existing files: it merges them in, so values you vaulted come back as placeholders, while keys you removed from the templates since (for example after turning an option off) stay until you delete them by hand.

### 5. Install everything

```bash
make deploy
```

This takes a while (the first time up to an hour). It runs four steps and stops at the first problem:

| Step | Command on its own | What happens |
| --- | --- | --- |
| 1 | `make deploy-pi` | checks the free space, installs Incus and the container on the Pi |
| 2 | `make incus-remote` | connects your computer to the Pi's Incus through a safe SSH tunnel |
| 3 | `make local-dns` | teaches your computer and the Pi the agent's web address (asks for your sudo password) |
| 4 | `make deploy-instance` | waits for the container, installs Hermes and its helpers inside it |

To watch the progress, open a second terminal and run `tail -f logs/deploy-<host>.log`.

At the end you see `OK: Pi, incus remote, local DNS and instance green`. `make status` shows the result of the last install at any time.

### 6. Say hello

1. Open `https://hermes.ai.<DOMAIN_PRIMARY>` (or your `HERMES_FQDN`, if you set one) in the browser on your computer. If you chose `TLS_MODE: self_signed`, the browser warns you first: import the instance's CA certificate into your browser to make the warning go away.
2. Sign in as `administrator`. Show the generated password with:

   ```bash
   /opt/venvs/infinito/bin/ansible -i inventory/live/servers.yml <INSTANCE_HOST> --vault-password-file inventory/live/.password \
     -m ansible.builtin.debug -a 'var=applications["web-app-hermes"].secrets.credentials.webui_password'
   ```

   Store it in your password manager and clear the terminal afterwards.

3. Write "Hello" in the chat. The agent answers with the model set in `HERMES_MODEL`.

### 7. Optional: chat from your phone over Matrix or Telegram

Two wizards walk you through it, one question at a time. They check every token before they use it, never show it and never save it unencrypted. At the end they print a few lines with the token already encrypted.

| Chat app | Command | You need |
| --- | --- | --- |
| Matrix and Nextcloud | `make setup-account` | the agent's account on your single sign-on with two-factor login; you sign in for it twice in a private browser window, the wizard receives a Matrix access token and a Nextcloud app password, plus the Matrix IDs of everybody who may talk to it |
| Matrix (token) | `make setup-matrix` | fallback for servers that allow only single sign-on: a Matrix account for the bot and its access token |
| Telegram | `make setup-telegram` | the Telegram app; the wizard shows how to create the bot with @BotFather, then everybody who may talk to it sends the bot one message |

1. Run the wizard of your chat app and answer its questions.
2. Open `inventory/live/host_vars/<INSTANCE_HOST>.yml` and merge the printed lines into it, as the wizard explains.
3. Matrix only: does your Matrix server run at home (in your own network)? The container blocks your home network by default. Add the server to `network.lan_egress` in `access.yml` as `{cidr: <ip>/32, proto: tcp, port: <port>, reason: <why>}` and run `make render`. Then copy the new `lan_egress` line from `inventory/live/vars/<PI_HOST>.yml` to the same place in `inventory/live/host_vars/<PI_HOST>.yml` and run `make deploy-pi` (the Pi, not the container, sets this rule).
4. Run `make deploy-instance`.
5. Write to the bot in your chat app.

The printed `matrix` and `telegram` keys need a core checkout whose `web-app-hermes` role reads them; [docs/channels.md](docs/channels.md) has the details.

### 8. Optional: let the agent work on GitHub

`make setup-github` walks you through giving the agent its own GitHub account with two-factor login and a classic token with the scopes you tick, for full autonomy on its own account all of them (90 days). It checks the token's owner with GitHub, shows its scopes and prints the encrypted `github_token` lines for `inventory/live/host_vars/<INSTANCE_HOST>.yml`; then run `make deploy-instance`. The agent reads the token as `GITHUB_TOKEN`. Delete the token on GitHub to lock the agent out at once, and run the wizard again before the 90 days end.

### 9. Optional: hand the agent your KeePass database

`make setup-vault` points the agent's credential vault at a KeePass database you share with its Nextcloud account, with edit rights, alone or with its folder. The wizard gives the agent a new Nextcloud app password through a private browser window, lists every `.kdbx` file the agent sees, lets you pick one, checks that the agent can read it, asks for the database's master password without showing it and checks that it opens the file. It then asks you to delete the agent's older app passwords and prints the `vault` lines with `path` and the two encrypted secrets for `inventory/live/host_vars/<INSTANCE_HOST>.yml`; then run `make deploy-instance`.

### 10. Optional: give the gateway your AI provider keys

`make setup-llm-keys` collects the API keys of the AI providers that walle's LiteLLM gateway uses: one or more Anthropic Console keys (for example one per Claude account, each with its own monthly credit) and, if you like, one OpenRouter key. These are your own keys at the provider, so they belong in your inventory, encrypted with your vault password, and not in the agent's KeePass database: the agent must not read or change them, and you revoke each one in the provider's console. If the kvb-orchestrator hub lists your Claude accounts in `~/.local/state/kvb-orchestrator/accounts.json`, the wizard goes through them one by one and proposes the label (the part of the email before the `@`) and the renewal day (`*-*-DD`, the day of the account's resubscribe date): you press Enter to confirm and paste only the key. Any other key asks for the email address of its account. Every key and quota entry it prints carries an `# account: <email>` comment, so your inventory shows which account each key belongs to. For every key the wizard asks a label, when its credit or limit renews (`renews`: `*-*-15` for day 15 of every month, `*-*~01` for the last day, `daily` for a limit that resets every UTC day such as OpenRouter's free models, stored as `*-*-*`, or nothing), the date it stops working for good (`expires`: a date such as `2027-03-31`, or nothing) and an optional credit amount in USD or EUR, the money walle may spend with the key per renewal period, or in total when it does not renew (LiteLLM counts it in USD from its own price list, so it is a cap walle keeps, not your balance at the provider); the gateway uses the key whose credit lapses first, renewal or end, first, and drops it after its end. It checks each key with the provider, without ever putting the key on a command line; an answer or key it cannot take is asked again, so a typo never loses the keys already given, and a key entered twice is refused. It then writes the encrypted `API.anthropic.api_key`, `API.anthropic.api_keys` and `API.openrouter.api_key` plus a `quotas` list under `applications.svc-ai-litellm.services.litellm` with one entry per key, in key order, into `<INVENTORY_DIR>/host_vars/<INSTANCE_HOST>.yml` itself: only the blocks of the providers you entered keys for change, every other line stays byte for byte. To add only an OpenRouter key, type `keep` at the Anthropic step and the Anthropic keys stay as they are. Finally it reads the keys back from that file, checks each once more with its provider and that no two are the same, and reports one line per key without the key; if writing fails it prints the lines instead and keeps them in a file. Then run `make deploy-instance`.

## If something goes wrong

| What you see | What it means | What you do |
| --- | --- | --- |
| `FAIL: a local incus daemon is active` | Your computer runs its own Incus server. | Stop and disable it (`sudo systemctl disable --now incus.service incus.socket`), then run step 1.4 again. |
| `make unlock` hangs or is refused | The Pi is off, has another address, or the unlock fingerprint does not match. | Check cable, power and `PI_ADDRESS`. Never delete the fingerprint to "make it work". |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | The Pi shows a different fingerprint than before. | Stop. Either the system was reinstalled or someone is in between. Check on the Pi's own screen as in step 3.2. |
| A deploy step ends with `FAIL` | The log has an error. | Open `logs/deploy-<host>.log` and search for `[ERROR]` or `fatal:`. Fix it and run the same command again. |
| The deploy refuses because of a placeholder | A `<vault: ...>` is left in `host_vars`. | Do step 4.3 for the value it names. |
| The browser cannot find `hermes.ai...` | Your computer does not know the address. | Run `make local-dns` again. |
| The chat does not answer | The API key is wrong or out of credit. | Check the key in your provider's console, vault a new one, run `make deploy-instance`. |
| The chat answers `HTTP 503 ... authentication database is temporarily unreachable` | LiteLLM lost its PostgreSQL container. | `make diagnose-containers` shows which containers run and `make diagnose-postgres` why PostgreSQL is down (state, health checks, masked server lines); `make db-up` prints why PostgreSQL stopped, recreates it and then LiteLLM from their compose projects (dropping a network endpoint a hard kill left behind; volumes stay) and waits until both are healthy. |
| `[Errno 28] No space left on device` | The Incus storage pool on the Pi is full. | `make diagnose-disk` shows where the space went; `make pool-grow SIZE=200GiB` grows the pool, then set the same `size` in the Pi's host_vars. |
| Hermes answers `502`, or walle reports `disk I/O error` on `state.db` while `df` shows free space | The instance's own root disk quota is full; `df` inside the container shows the whole pool, not the quota. | `make diagnose-disk` prints the quota next to the real use; `make diagnose-hermes` shows the container state and error counts; `make diagnose-io` rules out kernel, btrfs and memory errors. `make disk-grow SIZE=120GiB` raises the quota live, `make hermes-start` then recreates Hermes from its compose project, dropping the network endpoint a hard kill left behind; finally set the same `limits.disk` in the Pi's host_vars. |
| The Pi rebooted by itself or the container did not start after a boot | Power, watchdog, crash or a stopped Incus daemon. | `make diagnose-reboot` collects the signals of the previous boot and the autostart state; it keeps no user names or addresses, and `make diagnose-containers` reports only counts and classes of errors, no log text. Every run of these diagnoses deletes files in `logs/` that are older than 7 days. |
| You want to talk to walle from the terminal | | Write the message into a file and run `make ask MESSAGE=<file>`; message and answer land in `logs/ask.log`. walle keeps one conversation per name (`walle-terminal`, or `make ask MESSAGE=<file> CONVERSATION=<name>`), so he remembers your earlier messages there. |

Every `make diagnose-*`, `db-up`, `pool-grow`, `disk-grow` and `snapshot` step runs its script from `scripts/pi/remote/` as root on the Pi and writes `logs/pi-<script>.log`. Run `make snapshot` before every `make deploy-instance`; it creates `pre-deploy-<UTC time>` of the container.

The log files can contain passwords. Never post them online as a whole; copy only the error line. Delete `logs/` once a deploy is green and you no longer need it.

## For advanced users

### Architecture

| Layer | What runs there | Infinito.Nexus roles |
| --- | --- | --- |
| Pi 5 host | Debian-family arm64 system on a LUKS-encrypted root, unlocked over SSH into a dropbear initramfs; Incus with a btrfs storage pool | `svc-virt-incus` |
| Incus container | Docker with Hermes Agent, LiteLLM, Ollama and PostgreSQL; the allowlisted devices | `web-app-hermes`, `svc-ai-litellm`, `svc-ai-ollama`, `svc-db-postgres`, `svc-ai-robot` |
| Control host | Your Linux machine with the Infinito.Nexus CLI, the `incus` client and `lim` | none |

The control host reaches the Pi over SSH only. The Incus socket of the Pi is forwarded through an SSH tunnel to a local unix socket, so no Incus API port is ever opened on the network. Ansible reaches the container through that tunnel with the `community.general.incus` connection. `make tunnel` keeps the tunnel open in the foreground for manual `incus` commands; close it with Ctrl-C before `make deploy`, `make incus-remote` or `make deploy-instance`, which open their own tunnel on the same socket.

Every SSH call of the scripts runs with `StrictHostKeyChecking=yes` and `BatchMode=yes`. Ansible uses the Infinito.Nexus SSH settings, which accept unknown keys; so every Ansible call first proves with a strict SSH probe that the Pi presents its trusted key. A deploy counts as green only when its log holds no more `[ERROR]`, `fatal: [` or `FAILED!` lines than `...ignoring` marks (Ansible prints an `[ERROR]` line for an ignored failure too), a `PLAY RECAP` and a recap line for the host with `unreachable=0 failed=0`. A non-zero exit status of the deploy fails the step even when the log looks green; a zero exit status alone never counts as green. Logs are written with mode 0600 and git-ignored.

### The settings files

| File | Holds | Read by |
| --- | --- | --- |
| `config.env` | host names, addresses, paths; every value is documented in [config.env.example](config.env.example); a value set in the environment wins over the file | every script |
| `access.yml` | every access of the box, each with its reason: type, image, limits, nesting, devices, ports, LAN egress, volumes, terminal rights, accounts and secrets | `make render`, `make check-inventory` |
| `inventory/vars.yml` | the values of the templates `inventory/host_vars/*.yml.j2` and `inventory/group_vars/all.yml.j2`, each documented in `inventory/vars.example.yml` | `make render` |
| `inventory/live/vars/*.yml` | the rendered templates | `make provision`, once per host |
| `inventory/live/host_vars/*.yml` | the live inventory the deploys use | every deploy |
| `inner/SOUL.md` | the agent's charter: identity, laws, ethics, consent, how it manages itself; always loaded | the agent, cloned from `main` on every start |
| `inner/skills/*/SKILL.md` | the agent's procedures (guest consent, deploy pause, access request, model choice, accounts); loaded only when a task needs one | the agent, cloned from `main` on every start |

`make render` also passes these `config.env` values into the templates: `PI_HOST`, `INSTANCE_HOST`, `PI_ADDRESS`, `PI_ADMIN_USER`, `DOMAIN_PRIMARY`, `HERMES_FQDN`, `INCUS_REMOTE`, `INCUS_PROJECT` and `HOSTS_SELF_RESOLVE`. After the first `make provision`, a changed value reaches a deploy only once you copy it from `inventory/live/vars/<host>.yml` into `inventory/live/host_vars/<host>.yml` (or re-apply every rendered value with `REPROVISION=true make provision`, see step 4).

### access.yml and make check-inventory

[access.yml](access.yml) is the one place that lists what the box may reach. `make render` takes the box (type, image, limits, autostart, nesting, snapshot certificate), the devices (`gid`, `gpu`, `unix_char`, `usb`), the ports (`network.proxies`), the LAN egress and the terminal rights from it; `inventory/vars.yml` holds only the values around them. To grant the box more, change access.yml with a reason, never the inventory alone.

`make check-inventory` compares a live inventory with access.yml, reading only the instance subtree of `svc-virt-incus` and, while it is on, the VPN tunnel of `svc-net-wireguard` in the Pi file and `ROBOT_DEVICE_ALLOWLIST` and the Hermes terminal in the instance file. It never prints a vaulted or any other value beyond a device path, USB id, port or limit.

| Result | When |
| --- | --- |
| `BLOCK:` (exit 1) | the inventory grants more than access.yml: a device, USB id, port, LAN egress entry or allowlist path not in it; GPU, nesting or snapshot certificate on where access.yml says off, or a flag that is no plain true or false (a quoted or vaulted value); a higher or missing limit; another `gid`, instance type or terminal mode above it; a shared directory or volume not in it; snapshots not required where access.yml requires them; a VPN tunnel that opens a port or a device access.yml does not list, or that does not hold the box |
| `WARN:` | the inventory grants less or differs harmlessly: a device or port missing, a lower limit, another image, autostart, no `gid` |
| `OK:` | the file matches access.yml |

It checks the deployed `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` by default. Point it at an inventory kept elsewhere with `CHECK_PI_VARS` and `CHECK_INSTANCE_VARS`:

```bash
CHECK_PI_VARS=/path/to/inventory/host_vars/<PI_HOST>.yml CHECK_INSTANCE_VARS=/path/to/inventory/host_vars/<INSTANCE_HOST>.yml make check-inventory
```

`make test` runs the unit tests of the check.

### Quality

This repository follows [infinito-nexus/quality](https://github.com/infinito-nexus/quality). `make quality` checks the staged changes with an installed `quality` (`nix profile install github:infinito-nexus/quality/<release-tag>`); `.github/workflows/quality.yml` gates every pull request and every push to `main` with Quality's reusable workflow, pinned to a release commit that Dependabot moves.

### Housekeeping of the agent host

`scripts/agent/cleanup.py` is the periodic cleanup of the agent host. It is a dry-run unless it is applied: `--apply` acts at once, `--auto` acts only while an `apply.enabled` file sits next to the script, so a scheduled job stays a dry-run until an operator creates that file. It deletes only entries of the agent user in the temp directory that are older than 3 days, that no process has open and that hold no git clone with changes, unpushed commits, a stash or no remote. It compresses rotated Hermes logs older than 14 days and exports sessions older than 90 days in the first week of a month; neither is deleted. Docker build cache, unused images and the clones under `/srv/hermes-local` are only reported. It never touches Docker volumes, `state.db`, the vault, memories, skills or `SOUL.md`. Every run writes `last-run.txt` next to the script (time, mode, deletions, `ACTION_NEEDED`, exit code) and ends with `ACTION_NEEDED=yes` or `no`, which the scheduled Hermes job uses to stay silent when nothing needs a human. The script holds no secret and runs as root through `sudo`, so keep it root-owned and not writable by the agent.

### Placeholders

Two kinds of placeholders mark what is still missing:

| Placeholder | Meaning | Who refuses while one is left |
| --- | --- | --- |
| `<set: ...>` | a value you fill in in `inventory/vars.yml` | `make provision` |
| `<vault: ...>` | a secret rendered into `host_vars`; replace it with the output of `ansible-vault encrypt_string` (step 4.3) | every deploy |

`make provision` generates every other secret itself, so you never write it anywhere: the `secrets.credentials` entries of the provisioned roles (for `web-app-hermes`: `litellm_api_key`, `api_server_key`, `webui_password`, `sso_proxy_cookie_secret`; for `svc-ai-litellm`: `master_key`, `ui_password`, `database_password`; the `svc-db-postgres` passwords), the users' passwords and the instance's become password.

### Options from upcoming Infinito.Nexus requirements

These values render nothing until you set them, except the access.yml rights, which always render; use them only with a core checkout that implements the requirement.

| Value | Requirement | Effect |
| --- | --- | --- |
| `HOSTS_SELF_RESOLVE=true` (config.env) | 150, local hosts entries | `sys-hostname` writes the `/etc/hosts` entries; `make local-dns` and `make deploy-instance` then skip their own entries on the Pi and in the instance |
| `HERMES_MODEL` | 151, role model manifest | the gateway alias Hermes chats with; 151 adds a hardware-aware pick of local models for small arm64 hosts |
| `HERMES_VAULT_URL`, `HERMES_VAULT_PATH` | 152, agent vault in Nextcloud | `HERMES_VAULT_URL` turns on a KeePassXC database in the agent's own Nextcloud at that URL (`HERMES_VAULT_PATH` picks the file, empty keeps the role's default); renders two more `<vault: ...>` placeholders under `secrets.credentials` (Nextcloud app password, master password) |
| `rights.terminal_mode` (access.yml) | 153, terminal modes | `sandbox`, `user` or `root` inside the instance; `root` is refused outside an Incus guest |
| `rights.terminal_snapshot_required` (access.yml), `HERMES_SNAPSHOT_API`, `HERMES_SNAPSHOT_SERVER_CERTIFICATE` | 153, terminal snapshots | rendered only with terminal mode `user` or `root`, which refuse to deploy without a restore point. Either give them snapshots: `INCUS_API_ENABLED: true` and `box.snapshot_certificate.enabled: true` in access.yml (needs Incus 6.0.6 or newer on the Pi, for example from Zabbly; Debian's 6.0.4 cannot issue the snapshot certificate), `HERMES_SNAPSHOT_API` the Incus API URL as the instance reaches it and `HERMES_SNAPSHOT_SERVER_CERTIFICATE` the path of the Pi's Incus server certificate (PEM) inside the instance; the instance then snapshots itself before every deploy and daily. Or set `rights.terminal_snapshot_required.value: false`: the terminal then runs with no restore point, so whatever the agent breaks with sudo stays broken |

### Revoking credentials

If a password or key leaked, revoke it from the outside in; each step stands on its own.

| Credential | Revoke | Then |
| --- | --- | --- |
| Model provider API key | delete it in the provider console | vault a new one into `host_vars`, `make deploy-instance` |
| Agent Matrix token and Nextcloud app password | end the agent's session in Element (All settings, Sessions) and delete its app password in Nextcloud (Settings, Security) | `make setup-account`, paste the new lines, `make deploy-instance` |
| Matrix bot token | log out all sessions of the bot, or deactivate the account | `make setup-matrix`, paste the new lines, `make deploy-instance` |
| Telegram bot token | send `/revoke` to @BotFather and pick the bot | `make setup-telegram` with the new token, paste the new lines, `make deploy-instance` |
| Generated application secrets (LiteLLM keys, Hermes API key, dashboard password) | `infinito administration inventory credentials reset --inventory-dir inventory/live --host <INSTANCE_HOST> --schema --include web-app-hermes svc-ai-litellm --backup --leaked`; `--leaked` makes the next deploy stop accepting the old secrets at once instead of keeping them for a grace window, leave it out for a routine rotation | with `HERMES_VAULT_URL` set, the reset also empties `vault_nextcloud_app_password` and `vault_master_password` (`--except` skips only whole applications), and the deploy refuses empty ones: copy both `!vault` blocks from the backup file back over the empty values in `inventory/live/host_vars/<INSTANCE_HOST>.yml`, or vault them anew as in step 4.3; then `make deploy-instance`, then delete the backup file |
| Nextcloud app password, KeePassXC master password (requirement 152) | change the master password in KeePassXC | `make setup-vault`, which also replaces and revokes the app password; paste the new lines, `make deploy-instance` |
| Incus access of the control host | `incus remote remove <INCUS_REMOTE>` | remove `PI_ADMIN_USER` from `incus-admin` on the Pi |
| SSH key of the admin user | remove the line from every `~/.ssh/authorized_keys` that holds it (on the Pi and in the container); put your new key into `ADMIN_SSH_PUBLIC_KEY` in `inventory/vars.yml` **and** under `users.administrator.authorized_keys` in both `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` | `make render`, `make deploy-pi`, `make deploy-instance` |
| SSH key of the initramfs unlock | remove it from `/etc/dropbear/root_key` (or the distribution's dropbear authorized keys file) on the Pi and rebuild the initramfs | test `make unlock` with the remaining key |
| LUKS passphrase | `sudo cryptsetup luksChangeKey <device>`; `luksKillSlot` for a leaked slot | store the new passphrase |
| Vault password | re-encrypt every vaulted value with a new password file | delete every copy of the old file |

A leaked value stays in old logs and in the `--backup` copy of `host_vars`: delete both once the redeploy is green.

## Documentation

| Document | Explains |
| --- | --- |
| [docs/guide/vpn.md](docs/guide/vpn.md) | how walle goes out through a VPN, with one downloaded file and one command |
| [docs/architecture.md](docs/architecture.md) | the layers: Pi host, box, services, network and egress, model cascade |
| [docs/inventories.md](docs/inventories.md) | the outer and the inner inventory, who merges what, how the agent's pull requests are judged |
| [docs/channels.md](docs/channels.md) | how the agent is reached: API, Matrix, Telegram, Nextcloud, and which wizard sets up which |

## License

MIT, see [LICENSE](LICENSE).
