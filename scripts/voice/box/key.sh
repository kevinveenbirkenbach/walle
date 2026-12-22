#!/bin/sh
# Param: $1 - folder of the Hermes profile that gets the key from stdin, and the model key and address of the container
set -u
umask 077
read -r key && [ -n "$key" ] || exit 1
{
  printf 'API_SERVER_KEY=%s\n' "$key"
  if [ -e "$1/.env" ]; then grep -vE '^(API_SERVER_KEY|OLLAMA_API_KEY|OLLAMA_BASE_URL)=' "$1/.env"; fi
  env | grep -E '^(OLLAMA_API_KEY|OLLAMA_BASE_URL)='
} >"$1/.env.new" || exit 1
mv "$1/.env.new" "$1/.env" || exit 1
ln -sfn ../../SOUL.md "$1/SOUL.md"
