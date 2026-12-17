---
name: secure-browser-inputs
description: Enter sensitive web forms autonomously without exposing secrets.
---

# Secure browser inputs

Use this skill when an approved task requires entering credentials, one-time codes, or other sensitive values into a website. It enables autonomous browser work without copying secrets into chat, prompts, logs, repositories, shell arguments, or model-visible page text.

## When to use

- A website requires a login before an approved task.
- A password, app password, card value, address, or one-time code must be entered.
- A profile or account setting must be changed after the operator explicitly approved that exact change.

Do not use this skill to bypass a login, MFA, CAPTCHA, access control, paywall, or another person's consent.

## Trust boundary

- The browser vault and the KeePass credential vault are separate systems.
- Never read a KeePass database, secret file, environment value, password, token, recovery code, or TOTP seed with `terminal`, `read_file`, `search_files`, or page JavaScript.
- Never ask the operator to paste a secret into chat.
- Use `browser_vault_list` and `browser_vault_fill` for website credentials. Secret values must remain inside the vault-to-browser path.
- Use `browser_vault_enter_code` for a one-time code. The code must not enter the conversation.
- A vault item is usable only when its bound origin exactly matches the current website origin.

## Prerequisites

1. The operator has explicitly approved the target action and destination.
2. The browser is on the exact login origin.
3. A browser-vault login or payment item is already available for that origin.
4. For a first-time binding, the operator has added the item through an interactive Hermes Desktop/TUI vault flow; headless sessions cannot approve a browser-vault save prompt.

## Preferred integration order

Use the narrowest supported bridge, in this order:

1. Hermes `browser_vault` with its Hermes vault or a supported password-manager backend such as 1Password, Bitwarden, or the operating-system keychain.
2. A dedicated real browser profile whose saved login is exposed to Hermes, only when the operator accepts that profile's session boundary.
3. An operator-approved interactive login in Hermes Desktop, followed by a live browser session.

A KeePass entry in the separate `credential_vault` is not automatically a browser-vault item. Do not copy it across systems. If KeePass is the source of truth, provision a narrowly scoped browser-vault/profile binding through an interactive user-controlled surface, then use only the resulting opaque browser handle.

## Procedure

1. Open the exact service origin and confirm the hostname before entering anything.
2. Call `browser_vault_list`; select only an item whose bound origin matches exactly.
3. Enter only the non-secret identifier with the browser tool when the page requires it.
4. Call `browser_vault_fill` with the selected handle. Never type or repeat the secret yourself.
5. If the page requests MFA, call `browser_vault_enter_code`. If it requests a passkey, hardware key, or device approval, tell the operator to complete it on their device and wait.
6. Fill ordinary non-secret fields with the browser tool. Before submitting, verify the target account, field values, and requested change.
7. Submit the approved action. Do not perform adjacent changes merely because the page offers them.
8. Reload the page or navigate to the canonical account view and read back the exact changed field. Treat a successful click as insufficient proof.
9. Report the result, verification evidence, and any remaining limitation without exposing secrets.

## Keycloak account changes

For an approved display-name change:

1. Open the Keycloak account console for the correct realm.
2. Authenticate using the browser-vault procedure above.
3. Open the profile/personal-information page.
4. Set only the display name requested by the operator.
5. Save, reload, and verify that the displayed name equals the requested value.
6. Do not change the username, email, password, MFA, roles, groups, or sessions unless separately approved.

## Recovery when no browser-vault item exists

Stop at the login boundary. Explain that Hermes's browser vault is separate from the KeePass vault and cannot safely be bridged by copying the password. Ask the operator to add the login in an interactive Hermes Desktop/TUI session under Passwords & Logins, then retry from the exact origin. Never work around this by reading KeePass files or environment secrets.

## Pitfalls

- A KeePass entry existing does not mean the browser vault can fill it.
- A headless/API session cannot receive the masked browser-vault save prompt.
- A login page from a different host, realm, port, or scheme is not an exact-origin match.
- Successful navigation or a successful form submission is not verification; read the saved value back.
- Do not use page JavaScript, screenshots, logs, or shell output to inspect secret fields.

## Verification

The task is complete only when all of these are true:

- The exact approved account and origin were used.
- No secret appeared in chat, tool output, logs, files, or model-visible page text.
- The requested form action succeeded.
- The changed value was read back after saving.
- No unapproved adjacent account settings changed.
