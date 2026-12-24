# Optional extras

Each extra is independent: do only the ones you want, after the main build in [Build your own walle](setup.md).

## 7. Optional: chat from your phone over Matrix or Telegram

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

The printed `matrix` and `telegram` keys need a core checkout whose `web-app-hermes` role reads them; [Channels](../developer/channels.md) has the details.

## 8. Optional: let the agent work on GitHub

`make setup-github` walks you through giving the agent its own GitHub account with two-factor login and a classic token with the scopes you tick, for full autonomy on its own account all of them (90 days). It checks the token's owner with GitHub, shows its scopes and prints the encrypted `github_token` lines for `inventory/live/host_vars/<INSTANCE_HOST>.yml`; then run `make deploy-instance`. The agent reads the token as `GITHUB_TOKEN`. Delete the token on GitHub to lock the agent out at once, and run the wizard again before the 90 days end.

## 9. Optional: hand the agent your KeePass database

Whoever has this database has every password in it, so make a separate one for the agent and put only the passwords it needs into it. The password of your home WiFi must not be in there: with it the agent could reach the other computers at home.

`make setup-vault` points the agent's credential vault at a KeePass database you share with its Nextcloud account, with edit rights, alone or with its folder. The wizard gives the agent a new Nextcloud app password through a private browser window, lists every `.kdbx` file the agent sees, lets you pick one, checks that the agent can read it, asks for the database's master password without showing it and checks that it opens the file. It then asks you to delete the agent's older app passwords and prints the `vault` lines with `path` and the two encrypted secrets for `inventory/live/host_vars/<INSTANCE_HOST>.yml`; then run `make deploy-instance`. A run that stops before it prints the lines takes the new app password back.

## 10. Optional: give the gateway your AI provider keys

`make setup-llm-keys` collects the API keys of the AI providers that walle's LiteLLM gateway uses: one or more Anthropic Console keys (for example one per Claude account, each with its own monthly credit) and, if you like, one OpenRouter key. These are your own keys at the provider, so they belong in your inventory, encrypted with your vault password, and not in the agent's KeePass database: the agent must not read or change them, and you revoke each one in the provider's console. If the kvb-orchestrator hub lists your Claude accounts in `~/.local/state/kvb-orchestrator/accounts.json`, the wizard goes through them one by one and proposes the label (the part of the email before the `@`) and the renewal day (`*-*-DD`, the day of the account's resubscribe date): you press Enter to confirm and paste only the key. Any other key asks for the email address of its account. Every key and quota entry it prints carries an `# account: <email>` comment, so your inventory shows which account each key belongs to. For every key the wizard asks a label, when its credit or limit renews (`renews`: `*-*-15` for day 15 of every month, `*-*~01` for the last day, `daily` for a limit that resets every UTC day such as OpenRouter's free models, stored as `*-*-*`, or nothing), the date it stops working for good (`expires`: a date such as `2027-03-31`, or nothing) and an optional credit amount in USD or EUR, the money walle may spend with the key per renewal period, or in total when it does not renew (LiteLLM counts it in USD from its own price list, so it is a cap walle keeps, not your balance at the provider); the gateway uses the key whose credit lapses first, renewal or end, first, and drops it after its end. It checks each key with the provider, without ever putting the key on a command line; an answer or key it cannot take is asked again, so a typo never loses the keys already given, and a key entered twice is refused. It then writes the encrypted `API.anthropic.api_key`, `API.anthropic.api_keys` and `API.openrouter.api_key` plus a `quotas` list under `applications.svc-ai-litellm.services.litellm` with one entry per key, in key order, into `<INVENTORY_DIR>/host_vars/<INSTANCE_HOST>.yml` itself: only the blocks of the providers you entered keys for change, every other line stays byte for byte. To add only an OpenRouter key, type `keep` at the Anthropic step and the Anthropic keys stay as they are. Finally it reads the keys back from that file, checks each once more with its provider and that no two are the same, and reports one line per key without the key; if writing fails it prints the lines instead and keeps them in a file. Then run `make deploy-instance`.

## Let a helper support walle

A helper is a program of yours that writes to walle, for example an agent on your laptop. Once walle can check that a message comes from it, he does what it asks inside his box without asking you. Money, accounts and passwords, deleting, publishing, and camera or microphone while guests are there stay with you.

**Every robot trusts the helpers on the list in the repository it reads.** So another household needs its own fork for its own helpers: set `charter.repository` in `inventory/live/host_vars/<INSTANCE_HOST>.yml` to your fork and run `make deploy-instance`, before you add a key.

1. Make a key for this helper alone, without a passphrase, because a program cannot type one: `ssh-keygen -t ed25519 -N "" -C "" -f ~/.ssh/walle-laptop`. Whoever has this file can give walle orders, so never copy it anywhere.
2. Add one line to `inner/skills/care/walle-order-check/allowed_signers` in a pull request inside your repository and merge it yourself: a name for the helper (at most 32 small letters, digits and `-`, and no `-` at the start), the purpose `walle-order`, the day on which the key stops at 00:00 UTC, and the content of `~/.ssh/walle-laptop.pub`. One wrong line blocks all helpers. The key in this example is invented:

   ```text
   laptop namespaces="walle-order",valid-before="20270331Z" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIThisKeyIsInventedAndBelongsToNobodyAtAll123
   ```

3. Run `make hermes-start`, because walle reads the list when he starts.
4. Ask walle in your chat: "What is the mark of your box?" He answers with 12 characters. An order counts only in the box whose mark it names. If he ever tells you a new mark, use that one.
5. Write the order into a file, here `text.txt`, with an editor, never on the command line, because copied text can start a command on your computer. Describe an error instead of copying it. walle carries out what you sign, so the text must be clear on its own.
6. Sign the file and send it, with the mark of your box after `--for`. An order counts once and for the minutes you give, at most 60. `make ask` needs two files in the folder `~/.config/walle-hermes` on your computer. `auth.header` holds one line, `Authorization: Bearer <api_server_key>`; [the page about the channels](../developer/channels.md) says how to read that key. Keep this file to yourself, because whoever has it can write to walle. `ca.crt` is a copy of the file `walle-ca.crt` from the [setup](setup.md). With `TLS_MODE: letsencrypt` there is no such file; then copy the list of authorities your computer trusts, on Debian, Ubuntu and Arch `/etc/ssl/certs/ca-certificates.crt`:

   ```bash
   python3 scripts/agent/sign_order.py --from laptop --for 0123456789ab --minutes 15 ~/.ssh/walle-laptop text.txt > order.txt
   make ask MESSAGE=order.txt
   ```

Your helper may sign the same order again when walle asks for that, but never something new that only his answer asks for. To stop a helper, follow the row "Key of a helper" in [Revoking credentials](revoking.md).
