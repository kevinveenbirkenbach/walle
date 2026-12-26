---
name: walle-mastodon-login
description: Give scripts access to your Mastodon account without a model or a browser. Use when a script needs Mastodon or its key is refused.
---

# Mastodon for scripts

`scripts/mastodon_login.py` signs in through the single sign-on with password and one-time code, approves your own app, checks that the key belongs to your account, stores it in the vault entry `Mastodon/api` and ends the previous key. No model and no browser takes part.

```
python3 /opt/data/skills/charter/care/walle-mastodon-login/scripts/mastodon_login.py
```

It prints one `OK` or `FAIL` line. The key may read accounts, notifications, posts and search and write posts, nothing else. When these rights change in the script, the next sign-in registers a new app for them.

In a script:

```python
import mastodon_login
client = mastodon_login.connect()
client.get("v1/accounts/lookup", acct="walle")
client.post("v1/statuses", "a-key-per-post", {"status": "…", "visibility": "public"})
```

`connect` checks the key and renews a refused one, at most one attempt per day.

## Rules

- The operator allowed scripts to open the vault for these entries: `Mastodon/api`, the single sign-on account `Wall-E`, `Pixelfed/api`, and `Mail/read` for reading the mailbox. Any other entry needs a new permission.
- Never print, log or return a key, a password, a code or an answer of `/oauth/token`.
- When the sign-in is refused, stop and tell the operator. A locked account is a decision, not a fault.
