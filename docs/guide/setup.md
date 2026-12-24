# Build your own walle

Plan about two hours for the first build. Every command runs on your own computer, never on the Pi, except one in step 3.2. The [glossary](glossary.md) explains many of the words, [If something goes wrong](troubleshooting.md) the error messages.

## What you need

Tick each box before you start. Plan about two hours for the first build.

**Hardware**

- [ ] Raspberry Pi 5 with 8 GB RAM (16 GB if you want to run AI models on the Pi itself)
- [ ] The official 27 W USB-C power supply and the active cooler
- [ ] An SSD with at least 256 GB, on an M.2 HAT (NVMe) or over USB. **Not** an SD card: it is too slow and wears out.
- [ ] A network cable from the Pi to your router
- [ ] A screen with a micro HDMI cable and a USB keyboard for the Pi, only once, in step 3.2
- [ ] Optional: sensors, servos or a camera for the agent

**Your own computer** (this guide calls it the *control host*)

- [ ] A Linux computer (Arch, Manjaro, Debian or Ubuntu) on the same network as the Pi, with a few programs (Debian, Ubuntu: `sudo apt install git make python3-pip python3-venv python3-yaml cryptsetup-bin`; Arch, Manjaro: `sudo pacman -S git make python-pip python-yaml`)
- [ ] An SSH key (`ls ~/.ssh/*.pub` shows one; if not, run `ssh-keygen -t ed25519`)

**Accounts**

- [ ] An API key from an AI provider (for example OpenAI or Anthropic). Create a **separate** workspace with a spending limit, so a mistake can never cost you much. Everything you write in the chat goes to that provider; Anthropic, OpenAI and OpenRouter process it in the USA, outside the EU.
- [ ] Optional: a Matrix account for the bot, or a Telegram account to create a bot with

**A password manager**

- [ ] You will create three passwords you must never lose: the disk passphrase, the sudo password of the admin user and the vault password. Store each in a password manager right away.

## The whole set-up at a glance

| # | You do | Command |
| --- | --- | --- |
| 1 | Prepare your computer | `make install-incus-client` |
| 2 | Write the encrypted system onto the SSD | `lim --type guided` |
| 3 | Unlock the Pi and check its fingerprint | `make unlock` |
| 4 | Create the configuration | `make render`, then `make provision` |
| 5 | Install everything | `make deploy` |
| 6 | Say hello in the browser | open `https://hermes.ai.<DOMAIN_PRIMARY>` |
| 7 | [Optional: chat from your phone over Matrix or Telegram](extras.md#7-optional-chat-from-your-phone-over-matrix-or-telegram) | `make setup-account` (or `make setup-matrix`) or `make setup-telegram` |
| 8 | [Optional: let the agent work on GitHub](extras.md#8-optional-let-the-agent-work-on-github) | `make setup-github` |
| 9 | [Optional: hand the agent your KeePass database](extras.md#9-optional-hand-the-agent-your-keepass-database) | `make setup-vault` |
| 10 | [Optional: give the gateway your AI provider keys](extras.md#10-optional-give-the-gateway-your-ai-provider-keys) | `make setup-llm-keys` |

Every script prints `OK: ...` when a step worked and `FAIL: ...` with the reason when it did not. A `FAIL` never leaves things half-done in a dangerous way: fix the reason and run the same command again.

## 1. Prepare your computer

1. Install [Infinito.Nexus](https://github.com/infinito-nexus/core), which sets up the Pi. These two lines put it where walle's scripts look for it (`INFINITO_DIR` and `INFINITO_BIN` in `config.env`):

   ```bash
   git clone https://github.com/infinito-nexus/core.git ~/Repositories/github.com/infinito-nexus/core
   INFINITO_VENV_DIR=/opt/venvs/infinito make -C ~/Repositories/github.com/infinito-nexus/core install
   ```

   Its own [installation guide](https://github.com/infinito-nexus/core/blob/main/docs/administration/installation.md) also has the step `environment-bootstrap`; leave that out, it is for developers and switches off AppArmor and IPv6 on your computer. The part that creates walle's box on the Pi (`services.incus.instances` of the role `svc-virt-incus`) is not in Infinito.Nexus' branch `main` yet: until it is, you can follow this guide up to step 4, and step 5 stops.
2. Install [Linux Image Manager](https://github.com/kevinveenbirkenbach/linux-image-manager) (`lim`), the tool that writes the encrypted system onto the SSD:

   ```bash
   git clone https://github.com/kevinveenbirkenbach/linux-image-manager.git ~/Repositories/github.com/kevinveenbirkenbach/linux-image-manager
   make -C ~/Repositories/github.com/kevinveenbirkenbach/linux-image-manager install
   ```

   If the terminal does not know the command `lim` afterwards, type `~/.local/bin/lim` instead.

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
   cp inventory/config.env.example config.env
   cp inventory/vars.example.yml inventory/vars.yml
   ```

6. Open both files in a text editor and fill in every value. `inventory/vars.yml` explains each value right next to it; [config.env.example](../../inventory/config.env.example) explains every value of `config.env` and holds a working value for each; every script stops with the name of a missing one. Git ignores both files, so your values never end up online.

   What the box may reach (its size, devices, ports, LAN access and terminal rights) is not in these files: [access.yml](../../access.yml) lists it, each access with its reason. Change it only to grant or take away an access.

   For a first walle you change one value only, because every other one works as it stands: run `cat ~/.ssh/id_ed25519.pub` (or the `.pub` file you have) and put the line it prints between the quotes behind `ADMIN_SSH_PUBLIC_KEY:` in `inventory/vars.yml`, in the place of `<set: ...>`. The Pi's address follows in step 2.5, your API key in step 4.3.

   walle talks to Anthropic by default. To use another provider instead, set in `inventory/vars.yml`: `API_ANTHROPIC: false`, `API_OPENAI: true` (or `API_OPENROUTER: true`) and a `HERMES_MODEL` of that provider, for example `openai/gpt-5.4-mini` or `openrouter/auto`.

## 2. Write the encrypted system onto the SSD

1. Connect the SSD to your computer and run:

   ```bash
   lim --type guided
   ```

   The wizard encrypts the disk (LUKS), sets up the remote unlock over a Tor onion service and creates your admin user. You do not choose any of this: it always does all three.
2. Answer the questions in this order. Read each one before you type: those marked *only if* may not come. Before them `sudo` asks for the password of your own computer. lim writes to no disk before the last answer; after it, everything on the SSD is gone, even if you stop then.

   | lim asks | You answer |
   | --- | --- |
   | `Press Enter to execute or Ctrl+C to cancel...` | Enter |
   | `Continue?` | `y` |
   | `Which distribution`, then `Pick a number or name:` | `raspios` |
   | `Which Raspberry Pi OS image`, then `Pick a number or name:` | `lite64` (arm64, runs on the Raspberry Pi 5) |
   | `Continue WITHOUT verification?` (only if lim knows no checksum for the image and cannot check it) | `N`: lim knows the checksum of `lite64`, so you picked another image or your lim is old |
   | `Please type in the name of the device: /dev/` | the SSD's name from the list lim shows, for example `sda`. The list also shows the disks inside your computer, and lim refuses only those in use. Not sure? Press Ctrl+C, unplug the SSD, run `lsblk`, plug it in and run it again: the new name is the SSD |
   | `Type the device name ... to continue:` | the same name again; everything on the SSD is erased |
   | `Hostname for the system:` | exactly your `PI_HOST` from `config.env` |
   | `Login username to create on the system (default pi):` | your `PI_ADMIN_USER` from `config.env` |
   | `Password for ... (used for sudo; SSH login stays key-only):`, then `Repeat the password ...` | a strong sudo password; save it in your password manager, `make provision` asks for it in step 4 |
   | `Path to the SSH PUBLIC key (unlocks AND logs in):` | the full path of your public key, for example `/home/<your user>/.ssh/id_ed25519.pub`; not `~/...`, because lim runs as root and would read root's home |
   | `Install qemu-user-static and register binfmt now?` (only if your computer cannot run arm64 programs yet) | `y` |

   Then the build runs on its own, except for the disk encryption: answer `Are you sure? (Type 'yes' in capital letters):` with `YES`, then type the disk passphrase at `Enter passphrase for ...`, again at `Verify passphrase:`, and a third time when lim opens the new disk (`Enter passphrase for ...`). Save it in your password manager **now**.
3. At the end lim prints the onion address and `Pinned the initramfs host key as boot.<PI_HOST> in ~/.ssh/config.` It stored the fingerprint of the small unlock system as `boot.<PI_HOST>` in `~/.config/lim/known_hosts` and wrote a `Host boot.<PI_HOST>` block into `~/.ssh/config` with the onion address as `HostName` and your private key as `IdentityFile`. `make unlock` only talks to exactly this fingerprint, but over your home network: it uses that block with `PI_ADDRESS` instead of the onion address. `lim --type remote-unlock` unlocks over Tor from anywhere. If that line is missing, `make unlock` refuses to start: build the SSD again.
4. Put the SSD into the Pi, plug in the network cable, then the power.
5. In your router, give the Pi a fixed address by its MAC address (so the unlock system gets the same one) and write it into `PI_ADDRESS`.

## 3. Unlock the Pi and check its fingerprint

The Pi's disk is locked after every power-on. You unlock it from your computer.

1. Run:

   ```bash
   make unlock
   ```

   Type the disk passphrase when asked. You see nothing while typing; that is normal. Nothing is saved or logged.

   You should see `OK: <PI_HOST> booted; its sshd presents the trusted key`.

2. **Only the very first time:** the unlocked Pi shows a new fingerprint that your computer does not know yet. `make unlock` then ends with `OK: the disk of <PI_HOST> is unlocked ...` and prints the new fingerprint as `new key: SHA256:...`. It never trusts that key for you. Check it is really yours:
   1. On the Pi itself (screen and keyboard attached) sign in as `PI_ADMIN_USER` with the sudo password from step 2.2 and run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. It prints a `SHA256:...` fingerprint.
   2. On your computer run `ssh PI_ADMIN_USER@PI_ADDRESS` (with your values). It shows a fingerprint and asks whether to continue.
   3. Answer `yes` **only** if all three fingerprints (`make unlock`, the Pi's screen, the `ssh` question) are identical. Otherwise answer `no` and stop. After `yes` your terminal is on the Pi (it shows `<PI_ADMIN_USER>@<PI_HOST>`): type `exit` to come back to your own computer.

3. From then on, `make hostkey-verify` checks the fingerprint on every run. It never accepts a changed fingerprint. A changed fingerprint means: stop and find out why.
4. The Pi needs at least `MIN_FREE_GB` (default 150 GB) of free disk space; step 5 checks it for you. `make deploy-pi` checks it again every time. Once walle's own storage takes up that room, write a smaller number into `config.env`.

## 4. Create the configuration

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

   At `Variable name (enter for no name):` type the name in front of the placeholder's colon on its line, for example `api_key` for `api_key: "<vault: ...>"` or `vault_master_password` for `vault_master_password: "<vault: ...>"`. At `String to encrypt (hidden):` paste the secret and press Enter; you see nothing while typing, and the Enter does not become part of the secret. The command prints `<key name>: !vault |` and an indented block: replace the **whole** placeholder line with it, keep the line's indentation and indent the block below it the same amount more. In short: as many spaces as stood in front of the placeholder's line go in front of **every** line you paste, four for an `api_key`. Run the command once for each placeholder; a first walle has only one, in `inventory/live/host_vars/<INSTANCE_HOST>.yml`.

The install refuses to start while a `<vault: ...>` placeholder is left, so you cannot forget one. `make provision` never overwrites files you already have: it skips a host whose file exists, so after a `FAIL` you can simply run it again. `REPROVISION=true make provision` re-applies the rendered values over the existing files: it merges them in, so values you vaulted come back as placeholders, while keys you removed from the templates since (for example after turning an option off) stay until you delete them by hand.

## 5. Install everything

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

## 6. Say hello

1. Open `https://hermes.ai.<DOMAIN_PRIMARY>` (or your `HERMES_FQDN`, if you set one) in the browser on your computer. With `TLS_MODE: self_signed`, the default, the browser warns you first, because your walle signs its certificate itself: import the instance's CA certificate into your browser to make the warning go away, but only into a browser profile you use for nothing but walle, because whoever controls walle could sign for any other website with it. To fetch it, open a second terminal, enter the folder `walle` there and run `make tunnel`; then run this in the first one (with the example's values, `--project home-walle-robot walle:walle-robot/etc/...`):

   ```bash
   incus file pull --project <INCUS_PROJECT> <INCUS_REMOTE>:<INSTANCE_HOST>/etc/infinito.nexus/ca/root-ca.crt ~/walle-ca.crt
   ```

   It prints nothing. Choose the file `walle-ca.crt` from your home folder in the browser's settings under certificates, authorities, import.

2. Sign in as `administrator`. Show the generated password with:

   ```bash
   /opt/venvs/infinito/bin/ansible -i inventory/live/servers.yml <INSTANCE_HOST> --vault-password-file inventory/live/.password \
     -m ansible.builtin.debug -a 'var=applications["web-app-hermes"].secrets.credentials.webui_password'
   ```

   Store it in your password manager and clear the terminal afterwards.

3. Write "Hello" in the chat. The agent answers with the model set in `HERMES_MODEL`.
