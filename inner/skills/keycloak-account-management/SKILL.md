---
name: keycloak-account-management
description: Use when changing Walle's Keycloak profile safely.
---

# Keycloak account management

Use this skill to change Walle's own Keycloak profile. It keeps secrets inside the browser vault and makes the Hermes browser usable on a headless gateway when the terminal backend has no desktop stack.

## Procedure

1. Set `services.hermes.bot_desktop.placement` to `gateway` in the inventory and deploy it. Then run `terminal(command="python3 inner/skills/keycloak-account-management/scripts/ensure-browser-desktop.py --check")` from the Walle repository. The script only reads and reports the runtime value.
2. If the check fails, fix `services.hermes.bot_desktop.placement` in the inventory and redeploy; do not change the seeded runtime config with `hermes config set` or restart Hermes from this skill.
3. Open the Keycloak account console with the browser tool. Confirm the authenticated account is Walle's account, not a human account.
4. Use `browser_vault` with `action=list`, then fill only the origin-matching saved login. Never read or type the password yourself.
5. Read the current display name, change only the requested name, save it, reload the profile, and verify the exact saved value.
6. Report the verified account name and the script result. Never report passwords, tokens, recovery codes, or MFA values.

## Boundaries

- Do not use a direct Keycloak API workaround when browser authentication is unavailable.
- Stop at CAPTCHA, passkey, hardware-key, push approval, or an unknown-device warning and ask the operator to complete it interactively.
- Do not change a similarly named human account.
- `gateway` placement moves the browser/computer-use display outside the terminal sandbox; it does not grant access to secrets.

## Verification

The script must return JSON with `current` equal to `gateway` and identify `services.hermes.bot_desktop.placement` as the inventory key. The browser flow must read back the authenticated username and the exact saved display name after reload.
