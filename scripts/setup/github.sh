#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

wizard_require

step "1 of 4: give the agent its own GitHub account"
tell "The agent needs its own GitHub account, separate from yours, so everything it does shows its name and you can lock it out alone." \
  "  1. Open a private browser window and go to https://github.com/signup" \
  "  2. Sign up with an e-mail address the agent owns (for example its mailbox on your server), not with yours." \
  "  3. Pick a name that shows it is a bot, for example walle-bot." \
  "  4. Turn on two-factor login: click the round picture at the top right, then Settings, then Password and authentication." \
  "     Keep its recovery codes in your password manager." \
  "Stay signed in to that account in the private window for the next step."
pause

step "2 of 4: create the token"
tell "The token lets the agent fork repositories and open pull requests in its own name. It gets no right on your repositories." \
  "  1. In the private window open https://github.com/settings/tokens/new (Settings, Developer settings, Personal access tokens, Tokens (classic))." \
  "  2. Note: walle. Expiration: 90 days." \
  "  3. Tick ONLY the box public_repo (inside repo). Leave every other box empty." \
  "  4. Click Generate token and copy the token that starts with ghp_." \
  "  5. Sign out of the private window and close it." \
  "The token is the agent's password on GitHub. Never send it to anybody and never paste it into a chat, also not into the agent's chat."
pause

step "3 of 4: check the token"
tell "Paste the token. You will not see it while you paste; that is normal."
ask_secret "GitHub token: "
[[ "$WIZARD_SECRET" =~ ^ghp_[A-Za-z0-9]{36,}$ ]] ||
  fail "this does not look like a classic token (ghp_...); create it under Tokens (classic) as step 2 shows and run the wizard again"
reply="$(printf 'url = "https://api.github.com/user"\nheader = "Authorization: Bearer %s"\nheader = "Accept: application/vnd.github+json"\ninclude\n' \
  "$WIZARD_SECRET" | secret_request)" || fail "could not reach api.github.com; check your internet connection"
scopes="$(printf '%s' "$reply" | tr -d '\r' | awk 'tolower($0) ~ /^x-oauth-scopes:/ { sub(/^[^:]*: */, ""); print; exit }')"
login="$(printf '%s' "$reply" | tr -d '\r' | awk 'f { print } /^$/ { f = 1 }' | jq -r '.login // empty' 2>/dev/null)" || login=""
[ -n "$login" ] || fail "GitHub refused the token; copy it again, check that it has not expired, and run the wizard again"
[ "$scopes" = public_repo ] ||
  fail "the token has the scopes '$scopes', but the agent gets public_repo only; delete it at https://github.com/settings/tokens and create a new one as step 2 shows"
say "OK: the token works, belongs to $login and has only the scope public_repo"
confirm="$(ask "Is $login the agent's account and not your own? Type yes to go on: ")"
[ "$confirm" = yes ] ||
  fail "stopped. If you pasted a token of your own account, delete it at https://github.com/settings/tokens, then run the wizard again as the agent"

step "4 of 4: encrypt the token"
vaulted="$(vault_secret github_token)"
{
  tell "applications:" "  web-app-hermes:" "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted" | indent 8
} | show_inventory_lines
tell "The token expires in 90 days. Run make setup-github again before that and replace the github_token lines." \
  "To lock the agent out of GitHub at once, delete the token at https://github.com/settings/tokens while signed in as $login."
say "OK: GitHub set up for $login"
