---
name: account-login
description: Use when you must sign in or register on a web service. Mirror the KeePass login into the browser vault, then fill with browser_vault_fill; never handle passwords yourself.
---

# Sign in and register without a human

You never see passwords or TOTP seeds. KeePass holds them, the browser vault fills them.

## Known account
1. `browser_vault_sync action=sync entry=<KeePass path>`. The entry needs a user name and the service URL.
2. Open the login page. `browser_vault_fill` with the returned handle. Origin must match exactly.
3. If a TOTP field appears, `browser_vault_fill` again; Hermes computes the code.

## New account
1. `browser_vault_sync action=register entry=Accounts/<service> username=<mail> url=<origin> length=32`. The length is required, 16 to 128. It generates the password, stores it in KeePass and mirrors it.
2. Fill the sign-up form with `browser_vault_fill`.
3. Verification mail: read it in the agent mailbox at webmail.veen.world and follow the link. Open it yourself; do not paste links into chat.

## Single sign-on
Mastodon, Pixelfed and webmail sit behind Keycloak (auth.veen.world). Mirror the Keycloak entry once, sign in there, then use the "sign in with SSO" button on each app.

## Boundaries
CAPTCHA, passkeys, hardware keys, push approvals and unknown-device warnings stop you: report to the operator. Never bypass them.
Never type a password, put one in chat, a file or a log. A delete in KeePass still needs the operator's approval.
