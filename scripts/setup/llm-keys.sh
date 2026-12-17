#!/usr/bin/env bash
# Param: $1 - accounts.json of the kvb-orchestrator hub; its Claude accounts are offered first, a missing file offers none
set -euo pipefail
ACCOUNTS_FILE="$1"
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

LABEL_PATTERN='^[A-Za-z0-9._ -]{1,40}$'
DATE_PATTERN='^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
CYCLE_PATTERN='^\*-\*-(0[1-9]|[12][0-9]|3[01])$'
AMOUNT_PATTERN='^[0-9]{1,9}([.][0-9]{1,2})?$'
CURRENCY_PATTERN='^(USD|EUR)$'
KEY_PATTERN='^[A-Za-z0-9_-]{20,300}$'
EMAIL_PATTERN='^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'

anthropic_vaults=()
anthropic_quotas=()
openrouter_vaults=()
openrouter_quotas=()

# Param: $1 - provider, anthropic or openrouter; the key to check is WIZARD_SECRET
check_key() {
  local provider="$1" code
  [[ "$WIZARD_SECRET" =~ $KEY_PATTERN ]] ||
    fail "this does not look like an API key (letters, digits, - and _ only); copy it again and run the wizard again"
  if [ "$provider" = anthropic ]; then
    code="$(printf 'url = "https://api.anthropic.com/v1/models"\nheader = "x-api-key: %s"\nheader = "anthropic-version: 2023-06-01"\noutput = "/dev/null"\nwrite-out = "%%{http_code}"\n' \
      "$WIZARD_SECRET" | secret_request)" || fail "could not reach api.anthropic.com; check your internet connection"
  else
    code="$(printf 'url = "https://openrouter.ai/api/v1/key"\nheader = "Authorization: Bearer %s"\noutput = "/dev/null"\nwrite-out = "%%{http_code}"\n' \
      "$WIZARD_SECRET" | secret_request)" || fail "could not reach openrouter.ai; check your internet connection"
  fi
  [ "$code" = 200 ] ||
    fail "$provider answered $code to this key; 401 means the key is wrong or deleted, 403 means it may not be used, 429 means wait a minute; check it in the provider's console and run the wizard again"
}

# Param: $1 - question
# Param: $2 - proposed answer, taken when Enter is pressed
ask_proposed() {
  local reply
  reply="$(ask "$1 [$2]: ")"
  [ -n "$reply" ] || reply="$2"
  printf '%s' "$reply"
}

# Param: $1 - email address of the account
label_of() {
  local local_part="${1%@*}"
  printf '%s' "${local_part//[^A-Za-z0-9._ -]/-}" | cut -c1-40
}

ask_account() {
  ACCOUNT_EMAIL="$(ask "Email address of the account this key belongs to: ")"
  [[ "$ACCOUNT_EMAIL" =~ $EMAIL_PATTERN ]] || fail "'$ACCOUNT_EMAIL' is no email address; it looks like name@example.org"
}

# Param: $1 - provider, anthropic or openrouter
# Param: $2 - number of keys of that provider collected so far; sets NEW_VAULT and NEW_QUOTA
# Param: $3 - email address of the account the key belongs to
# Param: $4 - proposed renewal, *-*-DD from the hub, or empty to ask without a proposal
collect_key() {
  local provider="$1" email="$3" proposed="$4" label renews expires budget currency=""
  label="$(ask_proposed "Label for this key" "$(label_of "$email")")"
  [[ "$label" =~ $LABEL_PATTERN ]] || fail "'$label' is no label; use up to 40 letters, digits, spaces and . _ -"
  if [ -n "$proposed" ]; then
    renews="$(ask_proposed "On which day does this key's monthly credit renew? Enter keeps the billing day from your hub, type never if it does not renew, or *-*-15 or *-*~01" "$proposed")"
    [ "$renews" != never ] || renews=""
  else
    renews="$(ask "On which day does this key's monthly credit renew? *-*-15 for day 15 of every month, *-*~01 for the last day, or Enter if it does not renew: ")"
  fi
  if [ -n "$renews" ] && [[ ! "$renews" =~ $CYCLE_PATTERN ]] && [ "$renews" != '*-*~01' ]; then
    fail "'$renews' is neither *-*-DD nor *-*~01"
  fi
  expires="$(ask "On which date does this key stop working for good? A date like 2027-03-31, or Enter if it has no end: ")"
  if [ -n "$expires" ]; then
    if [[ ! "$expires" =~ $DATE_PATTERN ]] || ! date -d "$expires" >/dev/null 2>&1; then
      fail "'$expires' is no date YYYY-MM-DD"
    fi
  fi
  budget="$(ask "Credit this key may spend per month, a number such as 50, or Enter for no limit: ")"
  if [ -n "$budget" ]; then
    [[ "$budget" =~ $AMOUNT_PATTERN ]] || fail "'$budget' is no amount; type a number such as 50 or 12.5"
    currency="$(ask "Currency of that amount, USD or EUR: ")"
    [[ "$currency" =~ $CURRENCY_PATTERN ]] || fail "'$currency' is not USD or EUR"
  fi
  ask_secret "API key (you will not see it while you paste): "
  check_key "$provider"
  say "OK: $provider accepts the key '$label' of $email"
  if [ "$2" -eq 0 ]; then
    NEW_VAULT="# account: $email"$'\n'"$(vault_secret api_key)"
  else
    NEW_VAULT="# account: $email"$'\n'"$(vault_secret api_keys_item | sed '1s/^api_keys_item: /- /')"
  fi
  NEW_QUOTA="# account: $email"$'\n'"- label: \"$label\""
  [ -z "$renews" ] || NEW_QUOTA+=$'\n'"  renews: \"$renews\""
  [ -z "$expires" ] || NEW_QUOTA+=$'\n'"  expires: \"$expires\""
  [ -z "$budget" ] || NEW_QUOTA+=$'\n'"  budget:"$'\n'"    amount: $budget"$'\n'"    currency: $currency"$'\n'"  per: 30d"
}

# Param: $1 - provider, anthropic or openrouter
# Param: $2... - the vaulted keys of that provider, the first as api_key, the rest as the api_keys list
print_provider() {
  local provider="$1" first="$2"
  shift 2
  printf '  %s:\n' "$provider"
  printf '%s\n' "$first" | indent 4
  if [ "$#" -gt 0 ]; then
    printf '    api_keys:\n'
    printf '%s\n' "$@" | indent 6
  fi
}

# Param: $1 - provider, anthropic or openrouter
# Param: $2... - the quota entries of that provider, in key order
print_quotas() {
  local provider="$1" quota
  shift
  printf '          %s:\n' "$provider"
  for quota in "$@"; do
    printf '%s\n' "$quota" | indent 12
  done
}

wizard_require

step "1 of 4: what this wizard collects"
tell "walle's LiteLLM gateway forwards the agent's questions to AI providers, and it needs your own API keys for that." \
  "These keys belong in your inventory, encrypted with your vault password, and not in the agent's KeePass database:" \
  "they are your keys at the provider, the agent must not read or change them, and you can revoke each one in the provider's console." \
  "For every key the wizard asks a label, the day its monthly credit renews, the date it stops working for good, and an optional monthly credit amount." \
  "The gateway uses these to spread the work over your keys and to skip a key that is used up or expired."
pause

step "2 of 4: Anthropic keys"
tell "Open https://console.anthropic.com/settings/keys in each of your accounts, click Create Key and copy the key that starts with sk-ant-." \
  "You can add as many accounts as you have, one key per account." \
  "Every proposal in [brackets] is taken when you press Enter."
hub_accounts=()
if [ -s "$ACCOUNTS_FILE" ]; then
  mapfile -t hub_accounts < <(jq -r '[.[] | select(.provider == "claude")] | sort_by(.created) | .[]
    | [.email, ((.resubscribe // "") | split("-") | .[2] // "")] | @tsv' "$ACCOUNTS_FILE")
  tell "Your hub lists ${#hub_accounts[@]} Claude account(s); the wizard goes through them one by one."
fi
for row in "${hub_accounts[@]}"; do
  IFS=$'\t' read -r email day <<<"$row"
  tell "" "Account $email"
  if [ "$(ask "Add a key for this account? Press Enter for yes, or type skip: ")" = skip ]; then
    continue
  fi
  proposed=""
  [ -z "$day" ] || proposed="*-*-$day"
  collect_key anthropic "${#anthropic_vaults[@]}" "$email" "$proposed"
  anthropic_vaults+=("$NEW_VAULT")
  anthropic_quotas+=("$NEW_QUOTA")
done
while [ "${#anthropic_vaults[@]}" -eq 0 ] ||
  [ "$(ask "Add a key of an Anthropic account not listed above? Type yes to add one, or press Enter to go on: ")" = yes ]; do
  ask_account
  collect_key anthropic "${#anthropic_vaults[@]}" "$ACCOUNT_EMAIL" ""
  anthropic_vaults+=("$NEW_VAULT")
  anthropic_quotas+=("$NEW_QUOTA")
done

step "3 of 4: OpenRouter key"
tell "OpenRouter is optional: one key at https://openrouter.ai/settings/keys reaches many models, for example as a fallback."
if [ "$(ask "Add an OpenRouter key? Type yes to add one, or press Enter to skip: ")" = yes ]; then
  ask_account
  collect_key openrouter 0 "$ACCOUNT_EMAIL" ""
  openrouter_vaults+=("$NEW_VAULT")
  openrouter_quotas+=("$NEW_QUOTA")
fi

step "4 of 4: the inventory lines"
{
  tell "API:"
  print_provider anthropic "${anthropic_vaults[@]}"
  if [ "${#openrouter_vaults[@]}" -gt 0 ]; then
    print_provider openrouter "${openrouter_vaults[@]}"
  fi
  tell "applications:" "  svc-ai-litellm:" "    services:" "      litellm:" "        quotas:"
  print_quotas anthropic "${anthropic_quotas[@]}"
  if [ "${#openrouter_quotas[@]}" -gt 0 ]; then
    print_quotas openrouter "${openrouter_quotas[@]}"
  fi
} | show_inventory_lines
tell "The quota lists have one entry per key, in the same order as the keys: the first entry belongs to api_key, the next ones to api_keys." \
  "A key you delete or replace later needs its quota entry removed or replaced as well." \
  "To stop a key at once, delete it in the provider's console."
say "OK: ${#anthropic_vaults[@]} Anthropic key(s) and ${#openrouter_vaults[@]} OpenRouter key(s) checked and encrypted"
