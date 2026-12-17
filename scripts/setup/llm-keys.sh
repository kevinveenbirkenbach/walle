#!/usr/bin/env bash
set -euo pipefail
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

# Param: $1 - provider, anthropic or openrouter
# Param: $2 - number of keys of that provider collected so far; sets NEW_VAULT and NEW_QUOTA
collect_key() {
  local provider="$1" label expires budget currency=""
  label="$(ask "Label for this key, for example the account name: ")"
  [[ "$label" =~ $LABEL_PATTERN ]] || fail "'$label' is no label; use up to 40 letters, digits, spaces and . _ -"
  expires="$(ask "When does this key stop working? A date like 2027-03-31, or a monthly cycle end like *-*-15 (day 15 of every month) or *-*~01 (last day of every month), or Enter for never: ")"
  if [ -n "$expires" ] && [[ ! "$expires" =~ $CYCLE_PATTERN ]] && [ "$expires" != '*-*~01' ]; then
    if [[ ! "$expires" =~ $DATE_PATTERN ]] || ! date -d "$expires" >/dev/null 2>&1; then
      fail "'$expires' is neither a date YYYY-MM-DD nor *-*-DD nor *-*~01"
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
  say "OK: $provider accepts the key '$label'"
  if [ "$2" -eq 0 ]; then
    NEW_VAULT="$(vault_secret api_key)"
  else
    NEW_VAULT="$(vault_secret api_keys_item | sed '1s/^api_keys_item: /- /')"
  fi
  NEW_QUOTA="- label: \"$label\""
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
  "For every key the wizard asks a label, when it expires (a date, or a monthly cycle end), and an optional monthly credit amount." \
  "The gateway uses these to spread the work over your keys and to skip a key that is used up or expired."
pause

step "2 of 4: Anthropic keys"
tell "Open https://console.anthropic.com/settings/keys in each of your accounts, click Create Key and copy the key that starts with sk-ant-." \
  "You can add as many accounts as you have, one key per account."
while :; do
  collect_key anthropic "${#anthropic_vaults[@]}"
  anthropic_vaults+=("$NEW_VAULT")
  anthropic_quotas+=("$NEW_QUOTA")
  [ "$(ask "Add another Anthropic key? Type yes to add one, or press Enter to go on: ")" = yes ] || break
done

step "3 of 4: OpenRouter key"
tell "OpenRouter is optional: one key at https://openrouter.ai/settings/keys reaches many models, for example as a fallback."
if [ "$(ask "Add an OpenRouter key? Type yes to add one, or press Enter to skip: ")" = yes ]; then
  collect_key openrouter 0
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
