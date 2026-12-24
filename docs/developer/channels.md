# Channels

How people and programs reach the agent. Every channel ends at Hermes Agent inside the box; secrets are vaulted in the instance's `host_vars` under `applications.web-app-hermes.secrets.credentials`.

| Channel | For | Secret | Set up with |
| --- | --- | --- | --- |
| Web dashboard | people in the LAN | `webui_password` (generated) | `make provision`, see [setup guide, step 6](../guide/setup.md#6-say-hello) |
| OpenAI-compatible API | programs | `api_server_key` (generated) | `make provision` |
| Matrix | people, from any Matrix client | `matrix_access_token` | `make setup-account` ([scripts/setup/account.sh](../../scripts/setup/account.sh)); fallback `make setup-matrix` |
| Telegram | people, from the Telegram app | `telegram_bot_token` | `make setup-telegram` ([scripts/setup/telegram.sh](../../scripts/setup/telegram.sh)) |
| Nextcloud | files and the agent's KeePass vault | `vault_nextcloud_app_password`, `vault_master_password` | `make setup-account`; alternatively `HERMES_VAULT_URL` in `inventory/vars.yml` |

## OpenAI-compatible API

The API answers under `/v1/` on the agent's vhost (`https://<HERMES_FQDN>/v1/`). Every request needs the header `Authorization: Bearer <api_server_key>`; requests without it are rejected. Any OpenAI client works: set its base URL to the vhost's `/v1` and its API key to `api_server_key`. Read the key from the inventory the same way [setup guide, step 6](../guide/setup.md#6-say-hello) reads `webui_password`.

## Matrix

The agent gets its own account on the operator's single sign-on (Keycloak), with two-factor login. Its password and TOTP seed are entries of the agent's own KeePass in its Nextcloud, never in this repository or the inventory. The agent signs in to Matrix by itself with them, through the skill `walle-matrix-login` ([inner/skills/walle-matrix-login/login.py](../../inner/skills/walle-matrix-login/login.py)): it follows the Synapse single sign-on to Keycloak headlessly, answers the TOTP step from its seed, and writes the new access token to the vault entry `Matrix`, which Hermes reads at its next start. Password and code go only to the address in the URL field of the vault entry, so a homeserver that redirects elsewhere never gets them. The homeserver is the one the gateway uses (`MATRIX_HOMESERVER`, set by the deploy) and no option of the command, so the previous token, which the skill logs out, goes to no other server. Run it when Hermes logs `M_UNKNOWN_TOKEN` or the token is missing. `make setup-account` asks for the Matrix address, the Nextcloud address, the account's user name and its Matrix ID, then prints two links for a private browser window, where the operator signs in as the agent:

- Matrix single sign-on redirects back to a one-shot listener on `127.0.0.1`, which takes only an answer to the random address of this sign-in; the wizard trades the login token for an access token ([scripts/setup/sso_login.py](../../scripts/setup/sso_login.py)).
- Nextcloud Login Flow v2 grants an app password, which the wizard tests with WebDAV.

A sign-in as any other account is refused and its new token or app password revoked at once; a run that stops before it prints the lines revokes what it was granted, too. The wizard then generates the master password of the agent's KeePass vault, asks which Matrix IDs may talk to the agent and prints:

- `services.hermes.vault`: `enabled`, `url` (Nextcloud) and `user`;
- `services.hermes.matrix`: `enabled`, `homeserver`, `user` and `allowed_users`;
- `secrets.credentials.matrix_access_token`, `secrets.credentials.vault_nextcloud_app_password` and `secrets.credentials.vault_master_password`, encrypted with the vault password.

Fallback without a browser on this machine: `make setup-matrix` asks for the homeserver address and the bot's access token instead, checks the token with the homeserver's `whoami` call, asks which Matrix IDs may talk to the agent (for example the operator's accounts on several homeservers) and prints the lines for the inventory:

- `services.hermes.matrix`: `enabled`, `homeserver`, `user` (the bot's ID) and `allowed_users`;
- `secrets.credentials.matrix_access_token`, encrypted with the vault password.

A homeserver in the home network is blocked by default: add it to `network.lan_egress` in [access.yml](../../access.yml), run `make render`, copy the new `lan_egress` line from `inventory/live/vars/<PI_HOST>.yml` into `inventory/live/host_vars/<PI_HOST>.yml` and run `make deploy-pi`, as [extras, step 7](../guide/extras.md#7-optional-chat-from-your-phone-over-matrix-or-telegram) describes. The Pi, not the box, sets this rule.

## Telegram

The agent gets its own Telegram bot from @BotFather. `make setup-telegram` explains how to create it, checks the token with Telegram's `getMe` call, lets everybody who should talk to the bot send it a message, lists the senders with their numeric user IDs and lets the operator pick the allowed ones. It prints:

- `services.hermes.telegram`: `enabled` and `allowed_users` (numeric Telegram user IDs);
- `secrets.credentials.telegram_bot_token`, encrypted with the vault password.

Telegram bot chats are not end-to-end encrypted: Telegram's servers see every message. Everything written to the bot goes to Telegram, which processes it on its own servers, which can be outside the EU. Prefer Matrix for private matters; the program `daily-life` writes no name out of a calendar to Telegram, see [Daily life with walle](../household/daily-life.md#set-it-up).

## Nextcloud

The agent's own Nextcloud account holds its files and a KeePassXC database with the credentials it creates for itself. Setting `HERMES_VAULT_URL` renders two `<vault: ...>` placeholders: the account's Nextcloud app password and the database's master password. See the options table in [Configuration](configuration.md#options-from-upcoming-infinitonexus-requirements).

## Both wizards

- They read every secret without showing it and never write it unencrypted to disk; the token travels to `curl` and `ansible-vault` through a pipe, never as a command-line argument.
- They encrypt with the vault password file `VAULT_PASSWORD_FILE` and the `ansible-vault` binary `ANSIBLE_VAULT_BIN`, both documented in [config.env.example](../../inventory/config.env.example).
- They change no file. Paste the printed lines into `inventory/live/host_vars/<INSTANCE_HOST>.yml` and run `make deploy-instance`.
- The `matrix` and `telegram` keys take effect only with a `web-app-hermes` role that reads them.

To revoke a token, see [Revoking credentials](../guide/revoking.md); to keep the agent out for good, see [Cut the agent off](../guide/revoking.md#cut-the-agent-off).
