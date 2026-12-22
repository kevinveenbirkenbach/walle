# Revoking credentials

What to do when a password or key leaked.


If a password or key leaked, revoke it from the outside in; each step stands on its own.

| Credential | Revoke | Then |
| --- | --- | --- |
| Model provider API key | delete it in the provider console | vault a new one into `host_vars`, `make deploy-instance` |
| Agent Matrix token and Nextcloud app password | end the agent's session in Element (All settings, Sessions) and delete its app password in Nextcloud (Settings, Security); the agent may sign in to Matrix again by itself | `make setup-account`, paste the new lines, `make deploy-instance` |
| Agent single sign-on password or one-time code | steps 1 to 3 of [Cut the agent off](#cut-the-agent-off) | put the new password and code into its vault entry, `make setup-account`, paste the new lines, `make deploy-instance` |
| Matrix bot token | log out all sessions of the bot, or deactivate the account | `make setup-matrix`, paste the new lines, `make deploy-instance` |
| Telegram bot token | send `/revoke` to @BotFather and pick the bot | `make setup-telegram` with the new token, paste the new lines, `make deploy-instance` |
| Generated application secrets (LiteLLM keys, Hermes API key, dashboard password) | `infinito administration inventory credentials reset --inventory-dir inventory/live --host <INSTANCE_HOST> --schema --include web-app-hermes svc-ai-litellm --backup --leaked`; `--leaked` makes the next deploy stop accepting the old secrets at once instead of keeping them for a grace window, leave it out for a routine rotation | with `HERMES_VAULT_URL` set, the reset also empties `vault_nextcloud_app_password` and `vault_master_password` (`--except` skips only whole applications), and the deploy refuses empty ones: copy both `!vault` blocks from the backup file back over the empty values in `inventory/live/host_vars/<INSTANCE_HOST>.yml`, or vault them anew as in [step 4.3](setup.md#4-create-the-configuration); then `make deploy-instance`, then delete the backup file |
| Nextcloud app password, KeePassXC master password (requirement 152) | change the master password in KeePassXC | `make setup-vault`, which also replaces and revokes the app password; paste the new lines, `make deploy-instance` |
| Incus access of the control host | `incus remote remove <INCUS_REMOTE>` | remove `PI_ADMIN_USER` from `incus-admin` on the Pi |
| SSH key of the admin user | remove the line from every `~/.ssh/authorized_keys` that holds it (on the Pi and in the container); put your new key into `ADMIN_SSH_PUBLIC_KEY` in `inventory/vars.yml` **and** under `users.administrator.authorized_keys` in both `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` | `make render`, `make deploy-pi`, `make deploy-instance` |
| SSH key of the initramfs unlock | remove it from `/etc/dropbear/root_key` (or the distribution's dropbear authorized keys file) on the Pi and rebuild the initramfs | test `make unlock` with the remaining key |
| LUKS passphrase | `sudo cryptsetup luksChangeKey <device>`; `luksKillSlot` for a leaked slot | store the new passphrase |
| Vault password | re-encrypt every vaulted value with a new password file | delete every copy of the old file |

A leaked value stays in old logs and in the `--backup` copy of `host_vars`: delete both once the redeploy is green.

## Cut the agent off

The agent signs in to Matrix by itself, so ending its session alone does not keep it out. Take its sign-in away first, in this order:

1. Keycloak admin console, Users, the agent's account: set a new password and delete the one-time code (OTP) under Credentials, then sign out its sessions under Sessions. The password and code in the agent's vault are now worthless.
2. Wait five minutes, so a sign-in that was already under way is over. Then sign in to Element as the agent with the new password, in a private browser window, and open All settings, Sessions. Sign out every other session, check that only yours is left, and sign out yourself.
3. Sign in to Nextcloud as the agent in the same window and delete every app password under Settings, Security. The agent can no longer read its vault.
4. Switch the account off in the Keycloak admin console (Enabled).

To let the agent back in, switch its account on, set up the one-time code again, put both into its vault entry and run `make setup-account`.
