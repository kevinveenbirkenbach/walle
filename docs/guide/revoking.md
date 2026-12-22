# Revoking credentials

What to do when a password or key leaked.


If a password or key leaked, revoke it from the outside in; each step stands on its own.

| Credential | Revoke | Then |
| --- | --- | --- |
| Model provider API key | delete it in the provider console | vault a new one into `host_vars`, `make deploy-instance` |
| Agent Matrix token and Nextcloud app password | end the agent's session in Element (All settings, Sessions) and delete its app password in Nextcloud (Settings, Security) | `make setup-account`, paste the new lines, `make deploy-instance` |
| Matrix bot token | log out all sessions of the bot, or deactivate the account | `make setup-matrix`, paste the new lines, `make deploy-instance` |
| Telegram bot token | send `/revoke` to @BotFather and pick the bot | `make setup-telegram` with the new token, paste the new lines, `make deploy-instance` |
| Generated application secrets (LiteLLM keys, Hermes API key, dashboard password) | `infinito administration inventory credentials reset --inventory-dir inventory/live --host <INSTANCE_HOST> --schema --include web-app-hermes svc-ai-litellm --backup --leaked`; `--leaked` makes the next deploy stop accepting the old secrets at once instead of keeping them for a grace window, leave it out for a routine rotation | with `HERMES_VAULT_URL` set, the reset also empties `vault_nextcloud_app_password` and `vault_master_password` (`--except` skips only whole applications), and the deploy refuses empty ones: copy both `!vault` blocks from the backup file back over the empty values in `inventory/live/host_vars/<INSTANCE_HOST>.yml`, or vault them anew as in [step 4.3](setup.md#4-create-the-configuration); then `make deploy-instance`, then delete the backup file |
| Nextcloud app password, KeePassXC master password (requirement 152) | change the master password in KeePassXC | `make setup-vault`, which also replaces and revokes the app password; paste the new lines, `make deploy-instance` |
| Key of the [copies](backup.md), `BACKUP_KEY` | delete the copies it opens: the content of `BACKUP_DIR` on the Pi and the folder `walle-copies` on the server; copies somebody already took stay open to them | delete the lines of `BACKUP_KEY` in `inventory/live/host_vars/<PI_HOST>.yml`, then `make backup-key`, `make backup-install` and `make backup-now` |
| Key of the Pi for the second place of the copies | delete `.ssh/authorized_keys` of the user in `BACKUP_SECOND` on that server | delete `/etc/walle-backup/second_key` and `/etc/walle-backup/second_key.pub` on the Pi, then `make backup-install` and `make backup-second ADMIN=<your login>@<server>` |
| Token of the account that writes the [messages about the copies](backup.md), `BACKUP_NEWS_TOKEN` | Matrix: end all sessions of that account in Element (All settings, Sessions); Telegram: send `/revoke` to @BotFather and pick that bot | `make backup-account` with the new token, `make backup-install`, then `make backup-news` to see that it arrives |
| Incus access of the control host | `incus remote remove <INCUS_REMOTE>` | remove `PI_ADMIN_USER` from `incus-admin` on the Pi |
| SSH key of the admin user | remove the line from every `~/.ssh/authorized_keys` that holds it (on the Pi and in the container); put your new key into `ADMIN_SSH_PUBLIC_KEY` in `inventory/vars.yml` **and** under `users.administrator.authorized_keys` in both `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` | `make render`, `make deploy-pi`, `make deploy-instance` |
| SSH key of the initramfs unlock | remove it from `/etc/dropbear/root_key` (or the distribution's dropbear authorized keys file) on the Pi and rebuild the initramfs | test `make unlock` with the remaining key |
| LUKS passphrase | `sudo cryptsetup luksChangeKey <device>`; `luksKillSlot` for a leaked slot | store the new passphrase |
| Vault password | re-encrypt every vaulted value with a new password file | delete every copy of the old file |

A leaked value stays in old logs and in the `--backup` copy of `host_vars`: delete both once the redeploy is green.
