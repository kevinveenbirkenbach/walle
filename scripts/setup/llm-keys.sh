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
DATE_PATTERN='^$|^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$'
RENEWS_PATTERN='^$|^never$|^daily$|^\*-\*-\*$|^\*-\*-(0[1-9]|[12][0-9]|3[01])$|^\*-\*~01$'
AMOUNT_PATTERN='^$|^[0-9]{1,9}([.,][0-9]{1,2})?$'
CURRENCY_PATTERN='^(USD|EUR|usd|eur)$'
KEY_PATTERN='^[A-Za-z0-9_-]{20,300}$'
EMAIL_PATTERN='^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'

KEY_DIGESTS=()
anthropic_vaults=()
anthropic_quotas=()
openrouter_vaults=()
openrouter_quotas=()

# Param: $1 - why the answer was refused, told before the question comes again
refuse() {
  printf 'Not taken: %s\n' "$1" >&2
}

# Param: $1 - provider, anthropic or openrouter; the key to check is WIZARD_SECRET
check_key() {
  local provider="$1" code
  if [[ ! "$WIZARD_SECRET" =~ $KEY_PATTERN ]]; then
    refuse "this does not look like an API key (letters, digits, - and _ only); copy it again"
    return 1
  fi
  if [ "$provider" = anthropic ]; then
    code="$(printf 'url = "https://api.anthropic.com/v1/models"\nheader = "x-api-key: %s"\nheader = "anthropic-version: 2023-06-01"\noutput = "/dev/null"\nwrite-out = "%%{http_code}"\n' \
      "$WIZARD_SECRET" | secret_request)" || code="unreachable"
  else
    code="$(printf 'url = "https://openrouter.ai/api/v1/key"\nheader = "Authorization: Bearer %s"\noutput = "/dev/null"\nwrite-out = "%%{http_code}"\n' \
      "$WIZARD_SECRET" | secret_request)" || code="unreachable"
  fi
  case "$code" in
    200) return 0 ;;
    unreachable) refuse "could not reach $provider; check your internet connection" ;;
    *) refuse "$provider answered $code to this key; 401 means the key is wrong or deleted, 403 means it may not be used, 429 means wait a minute; check it in the provider's console" ;;
  esac
  return 1
}

# Param: $1 - question, without the closing colon
# Param: $2 - pattern a valid answer matches; ^$ in it lets an empty answer through
# Param: $3 - what a valid answer looks like, told after an invalid one
# Param: $4 - proposed answer taken when Enter is pressed, or empty for none
ask_valid() {
  local reply prompt="$1: "
  [ -z "$4" ] || prompt="$1 [$4]: "
  while :; do
    reply="$(ask "$prompt")"
    [ -n "$reply" ] || reply="$4"
    if [[ "$reply" =~ $2 ]]; then
      printf '%s' "$reply"
      return 0
    fi
    refuse "'$reply' is not $3"
  done
}

key_digest() {
  printf '%s' "$WIZARD_SECRET" | sha256sum | cut -d' ' -f1
}

# Param: $1 - sha256 of the pasted key; KEY_DIGESTS holds those of the keys taken so far
fresh_key() {
  local seen
  for seen in "${KEY_DIGESTS[@]}"; do
    if [ "$seen" = "$1" ]; then
      refuse "this key was entered before; paste the key of this account"
      return 1
    fi
  done
}

# Param: $1 - email address of the account
label_of() {
  local local_part="${1%@*}"
  printf '%s' "${local_part//[^A-Za-z0-9._ -]/-}" | cut -c1-40
}

ask_account() {
  ACCOUNT_EMAIL="$(ask_valid "Email address of the account this key belongs to" "$EMAIL_PATTERN" "an email address like name@example.org" "")"
}

# Param: $1 - provider, anthropic or openrouter
# Param: $2 - number of keys of that provider collected so far; sets NEW_VAULT and NEW_QUOTA
# Param: $3 - email address of the account the key belongs to
# Param: $4 - proposed renewal, *-*-DD from the hub, or empty to ask without a proposal
collect_key() {
  local provider="$1" email="$3" proposed="$4" label renews expires budget currency="" digest
  label="$(ask_valid "Label for this key" "$LABEL_PATTERN" "a label of up to 40 letters, digits, spaces and . _ -" "$(label_of "$email")")"
  renews="$(ask_valid "When does this key's credit or limit renew? *-*-15 for day 15 of every month, *-*~01 for the last day, daily for every day (OpenRouter free models reset at 00:00 UTC), never or Enter if it does not renew" \
    "$RENEWS_PATTERN" "*-*-DD, *-*~01, daily or never" "$proposed")"
  [ "$renews" != never ] || renews=""
  [ "$renews" != daily ] || renews="*-*-*"
  expires="$(ask_valid "On which date does this key stop working for good? A date like 2027-03-31, or Enter if it has no end" \
    "$DATE_PATTERN" "a date YYYY-MM-DD" "")"
  until [ -z "$expires" ] || date -d "$expires" >/dev/null 2>&1; do
    tell "'$expires' is no day of the calendar."
    expires="$(ask_valid "On which date does this key stop working for good? A date like 2027-03-31, or Enter if it has no end" \
      "$DATE_PATTERN" "a date YYYY-MM-DD" "")"
  done
  budget="$(ask_valid "Money walle may spend with this key per renewal period (in total, if it does not renew), a number such as 50, the currency comes next, or Enter for no limit" \
    "$AMOUNT_PATTERN" "a number such as 50 or 12.5" "")"
  budget="${budget/,/.}"
  if [ -n "$budget" ]; then
    currency="$(ask_valid "Currency of that amount, USD or EUR" "$CURRENCY_PATTERN" "USD or EUR" "")"
    currency="${currency^^}"
  fi
  until ask_secret "API key (you will not see it while you paste): " && digest="$(key_digest)" &&
    fresh_key "$digest" && check_key "$provider"; do
    tell "Paste the key again, or press Ctrl+C to stop the wizard."
  done
  KEY_DIGESTS+=("$digest")
  say "OK: $provider accepts the key '$label' of $email"
  if [ "$2" -eq 0 ]; then
    NEW_VAULT="# account: $email"$'\n'"$(vault_secret api_key)"
  else
    NEW_VAULT="# account: $email"$'\n'"$(vault_secret api_keys_item | sed '1s/^api_keys_item: /- /')"
  fi
  NEW_QUOTA="# account: $email"$'\n'"- label: \"$label\""
  [ -z "$renews" ] || NEW_QUOTA+=$'\n'"  renews: \"$renews\""
  [ -z "$expires" ] || NEW_QUOTA+=$'\n'"  expires: \"$expires\""
  [ -z "$budget" ] || NEW_QUOTA+=$'\n'"  budget:"$'\n'"    amount: $budget"$'\n'"    currency: $currency"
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
TARGET="$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml"
[ -f "$TARGET" ] || fail "$TARGET is missing; run make render and make provision first"
"$PYTHON_BIN" -c 'import ruamel.yaml' 2>/dev/null || fail "$PYTHON_BIN has no ruamel.yaml to write $TARGET; install Infinito.Nexus as step 1 of docs/guide/setup.md describes"

step "1 of 4: what this wizard collects"
tell "walle's LiteLLM gateway forwards the agent's questions to AI providers, and it needs your own API keys for that." \
  "These keys belong in your inventory, encrypted with your vault password, and not in the agent's KeePass database:" \
  "they are your keys at the provider, the agent must not read or change them, and you can revoke each one in the provider's console." \
  "For every key the wizard asks a label, when its credit renews (a day of the month or daily), the date it stops working for good, and an optional spending cap (Enter for no limit)." \
  "The gateway uses these to spread the work over your keys and to skip a key that is used up or expired." \
  "At the end the wizard writes the keys and quotas into $TARGET itself."
pause

step "2 of 4: Anthropic keys"
tell "Open https://console.anthropic.com/settings/keys in each of your accounts, click Create Key and copy the key that starts with sk-ant-." \
  "You can add as many accounts as you have, one key per account." \
  "Every proposal in [brackets] is taken when you press Enter."
hub_accounts=()
keep_anthropic=""
if [ "$(ask "Enter Anthropic keys now? Press Enter for yes, or type keep to leave the Anthropic keys in $TARGET as they are: ")" = keep ]; then
  keep_anthropic=yes
  tell "The Anthropic keys in $TARGET stay as they are."
elif [ -s "$ACCOUNTS_FILE" ]; then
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
while [ -z "$keep_anthropic" ] && { [ "${#anthropic_vaults[@]}" -eq 0 ] ||
  [ "$(ask "Add a key of an Anthropic account not listed above? Type yes to add one, or press Enter to go on: ")" = yes ]; }; do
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

step "4 of 4: writing the inventory"
[ "$((${#anthropic_vaults[@]} + ${#openrouter_vaults[@]}))" -gt 0 ] || fail "no key entered; $TARGET stays as it was"
FRAGMENT="$(mktemp --suffix=.yml)"
{
  tell "API:"
  if [ "${#anthropic_vaults[@]}" -gt 0 ]; then
    print_provider anthropic "${anthropic_vaults[@]}"
  fi
  if [ "${#openrouter_vaults[@]}" -gt 0 ]; then
    print_provider openrouter "${openrouter_vaults[@]}"
  fi
  tell "applications:" "  svc-ai-litellm:" "    services:" "      litellm:" "        quotas:"
  if [ "${#anthropic_quotas[@]}" -gt 0 ]; then
    print_quotas anthropic "${anthropic_quotas[@]}"
  fi
  if [ "${#openrouter_quotas[@]}" -gt 0 ]; then
    print_quotas openrouter "${openrouter_quotas[@]}"
  fi
} >"$FRAGMENT"
if ! "$PYTHON_BIN" "$(dirname "${BASH_SOURCE[0]}")/inventory_put.py" "$TARGET" "$FRAGMENT"; then
  show_inventory_lines <"$FRAGMENT"
  fail "could not write $TARGET; the lines above, also kept in $FRAGMENT, hold everything you entered"
fi
rm -f "$FRAGMENT"
say "checking every key in $TARGET once more: it must work at its provider and differ from all others"
"$PYTHON_BIN" "$(dirname "${BASH_SOURCE[0]}")/verify_keys.py" "$TARGET" "$VAULT_PASSWORD_FILE" ||
  fail "a key in $TARGET does not work or repeats (FAIL lines above); run the wizard again for it"
tell "The keys you entered replace that provider's keys in $TARGET; every other line, kept providers included, stays as it was." \
  "The quota lists have one entry per key, in the same order as the keys." \
  "To stop a key at once, delete it in the provider's console. Then install the change with: make deploy-instance"
say "OK: ${#anthropic_vaults[@]} Anthropic key(s) and ${#openrouter_vaults[@]} OpenRouter key(s) checked and encrypted"
