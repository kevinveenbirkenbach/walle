# Revoking credentials

What to do when a password or key leaked.

Do you really suspect that somebody else steers your walle? Then do this first, in this order:

1. Pull the power plug of the Pi. From that moment nobody can use it, and its encrypted disk stays locked until you run `make unlock`.
2. On another device, change every password that stood in the agent's password store (its KeePass database in Nextcloud): its own ones and also those you shared with it. Take all of them for copied.
3. Then follow the list below, and [Cut the agent off](#cut-the-agent-off). Plug the Pi in again only when a step needs it.

If a password or key leaked, revoke it from the outside in; each step stands on its own.

| Credential | Revoke | Then |
| --- | --- | --- |
| Model provider API key | delete it in the provider console | vault a new one into `host_vars`, `make deploy-instance` |
| Agent Matrix token and Nextcloud app password | end the agent's session in Element (All settings, Sessions) and delete its app password in Nextcloud (Settings, Security); the agent may sign in to Matrix again by itself | `make setup-account`, paste the new lines, `make deploy-instance` |
| Agent single sign-on password or one-time code | steps 2 and 3 of [Cut the agent off](#cut-the-agent-off), and from step 4 only the app passwords | put the new password and code into its vault entry, `make setup-account`, paste the new lines, `make deploy-instance` |
| Matrix bot token | log out all sessions of the bot, or deactivate the account | `make setup-matrix`, paste the new lines, `make deploy-instance` |
| Telegram bot token | send `/revoke` to @BotFather and pick the bot | `make setup-telegram` with the new token, paste the new lines, `make deploy-instance` |
| Generated application secrets (LiteLLM keys, Hermes API key, dashboard password) | `infinito administration inventory credentials reset --inventory-dir inventory/live --host <INSTANCE_HOST> --schema --include web-app-hermes svc-ai-litellm --backup --leaked`; `--leaked` makes the next deploy stop accepting the old secrets at once instead of keeping them for a grace window, leave it out for a routine rotation | with `HERMES_VAULT_URL` set, the reset also empties `vault_nextcloud_app_password` and `vault_master_password` (`--except` skips only whole applications), and the deploy refuses empty ones: copy both `!vault` blocks from the backup file back over the empty values in `inventory/live/host_vars/<INSTANCE_HOST>.yml`, or vault them anew as in [step 4.3](setup.md#4-create-the-configuration); then `make deploy-instance`, then delete the backup file |
| Keys of the voice service: a copy of the LiteLLM key, and a key of its own for the profile `room` | reset the LiteLLM key as in the line above | delete `/etc/walle-voice/speech.header` and `/etc/walle-voice/room.header` in his box, then `make deploy-voice` |
| Nextcloud app password, KeePassXC master password (requirement 152) | change the master password in KeePassXC | `make setup-vault`, which also replaces and revokes the app password; paste the new lines, `make deploy-instance` |
| walle's token for the smart home (`/etc/walle/home-token`) | delete `inventory/live/home/secrets.yml` | `make deploy-home` makes a new token, and the old one stops at once; then `make setup-home`, which asks for the chat again |
| Matrix token of the home's account | sign the home out of all sessions in Element | `make setup-home`; it sees that the chat does not work and asks for a new token |
| Incus access of the control host | `incus remote remove <INCUS_REMOTE>` | remove `PI_ADMIN_USER` from `incus-admin` on the Pi |
| Token of the account that writes the [selfcare](../household/selfcare.md) messages | log out all sessions of that account, or send `/revoke` to @BotFather | `make setup-selfcare` and `make setup-lookout LOOKOUT=user@second-machine`, each with the new token |
| Selfcare keys of the Pi for the second machine | remove their lines from `/var/lib/walle-lookout/.ssh/authorized_keys` on the second machine | delete `/etc/walle-selfcare/sign_key` and `/etc/walle-selfcare/locked/key` on the Pi, then `make setup-selfcare`, `make setup-lookout LOOKOUT=user@second-machine` and, if you use it, `make setup-lockedsign` |
| SSH key of the admin user | remove the line from every `~/.ssh/authorized_keys` that holds it (on the Pi and in the container); put your new key into `ADMIN_SSH_PUBLIC_KEY` in `inventory/vars.yml` **and** under `users.administrator.authorized_keys` in both `inventory/live/host_vars/<PI_HOST>.yml` and `inventory/live/host_vars/<INSTANCE_HOST>.yml` | `make render`, `make deploy-pi`, `make deploy-instance` |
| SSH key of the initramfs unlock | remove it from `/etc/dropbear/root_key` (or the distribution's dropbear authorized keys file) on the Pi and rebuild the initramfs | test `make unlock` with the remaining key |
| Key of the [copies](../household/backup.md), `BACKUP_KEY` | delete the copies it opens: the content of `BACKUP_DIR` on the Pi and the content of the folder `walle-copies` on the server; copies somebody already took stay open to them | delete the lines of `BACKUP_KEY` in `inventory/live/host_vars/<PI_HOST>.yml`, then `make backup-key`, `make backup-install` and `make backup-now` |
| Key of the Pi for the second place of the copies | delete `.ssh/authorized_keys` of the user in `BACKUP_SECOND` on that server | delete `/etc/walle-backup/second_key` and `/etc/walle-backup/second_key.pub` on the Pi, then `make backup-install` and `make backup-second ADMIN=<your login>@<server>` |
| Token of the account that writes the [messages about the copies](../household/backup.md), `BACKUP_NEWS_TOKEN` | Matrix: end all sessions of that account in Element (All settings, Sessions); Telegram: send `/revoke` to @BotFather and pick that bot | `make backup-account` with the new token, `make backup-install`, then `make backup-news` to see that it arrives |
| LUKS passphrase | `sudo cryptsetup luksChangeKey <device>`; `luksKillSlot` for a leaked slot | store the new passphrase |
| Vault password | re-encrypt every vaulted value with a new password file | delete every copy of the old file |
| Key of a helper | remove every line with this key and every line with the name of this helper from `inner/skills/care/walle-order-check/allowed_signers` in a pull request and merge it | `make hermes-start`; until then walle still trusts the key |

A leaked value stays in old logs and in the `--backup` copy of `host_vars`: delete both once the redeploy is green.

## Cut the agent off

Do this when you no longer trust the agent, or when somebody else may be telling it what to do.

Two things keep it out, and you need both: its box is off, and its accesses are gone. The box works without any account and holds a copy of the agent's files and passwords. After a hard stop the agent may also [go on with the work that was cut off](https://hermesagent.com/docs/user-guide/messaging) as soon as the box starts.

**Until step 7 is done, run no `make unlock` and no `make deploy`, also not `make deploy-pi` or `make deploy-instance`:** each of them can start the box again.

1. **Switch the box off.** Pull the plug of the Pi. Its disk stays locked until somebody types the passphrase. Must other things on the Pi go on? Then sign in with `ssh <PI_ADMIN_USER>@<PI_ADDRESS>` and stop only the box:

   ```bash
   sudo incus stop --force <INSTANCE_HOST> --project <INCUS_PROJECT>
   sudo incus config set <INSTANCE_HOST> boot.autostart=false --project <INCUS_PROJECT>
   ```

   The four names stand in your `config.env`; `INCUS_PROJECT` is `home-<INSTANCE_HOST>` unless you changed it.

2. **Take its sign-in away.** Keycloak admin console, Users, the agent's account: set a new password and delete the one-time code (OTP) under Credentials, then sign out its sessions under Sessions.
3. **End its chats.** Wait five minutes, so a sign-in that was already under way is over. Then sign in to Element as the agent with the new password, in a private browser window, and open All settings, Sessions. Sign out every other session, check that only yours is left, and sign out yourself.
4. **Close its files.** Sign in to Nextcloud as the agent in the same window.
   - Download its password database, the file that ends in `.kdbx`. You need it for the steps 6 and 7.
   - Delete every app password under Settings, Security.
   - Delete every link and share under Files, Shares. Did you share a password database of your own with the agent? End that share from your account.
5. **Switch the account off** in the Keycloak admin console (Enabled).
6. **Take away what does not hang on that account.** Do every line that fits your home:

   | Access | How to end it |
   | --- | --- |
   | Matrix bot of `make setup-matrix` | log out all its sessions and change its password |
   | Telegram bot | send `/revoke` to @BotFather and pick the bot |
   | GitHub | sign in to its account, change the password, and delete every token, SSH key and app under Settings |
   | Your own Git server | delete the tokens and SSH keys of its account |
   | AI services | in the console of each provider, delete the agent's keys and also the keys you put into your inventory; delete its key in your own LiteLLM |
   | Accounts it opened itself | its password database lists them: change each password and end its sessions there |
   | Money | move what its wallets hold to a new wallet of yours; a new password does not stop a copied key |

7. **Change every password in its database.** It could read them all. That includes your own ones if you shared a database with it; give that database a new master password first.

Does the agent have a database of its own? You have never seen its password. This command shows it, on your computer in the folder of this repository:

```bash
/opt/venvs/infinito/bin/ansible <INSTANCE_HOST> -i inventory/live/servers.yml --vault-password-file inventory/live/.password \
  -m debug -a "var=applications['web-app-hermes'].secrets.credentials.vault_master_password"
```

### Let the agent back in

The old box still holds whatever the agent wrote or started there. If somebody else gave it orders, build a new box with the [setup guide](setup.md) instead.

1. Switch its account on in Keycloak, set up the one-time code again, and put the new password and code into its password database.
2. Run `make setup-account` and paste the new lines. Do the same with the wizard of every other access you took away. If the agent used a database of yours, share it again and run `make setup-vault`: it asks for the new master password.
3. If you stopped only the box: `sudo incus config set <INSTANCE_HOST> boot.autostart=true --project <INCUS_PROJECT>` on the Pi. If you pulled the plug: put it back in and run `make unlock`.
4. Run `make deploy-instance`. It starts the box if it is still off.
