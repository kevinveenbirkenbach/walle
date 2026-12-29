SHELL := /bin/bash
CONVERSATION := walle-terminal
HUB_ACCOUNTS := $(HOME)/.local/state/kvb-orchestrator/accounts.json
override CONVERSATION := $(value CONVERSATION)
override HUB_ACCOUNTS := $(value HUB_ACCOUNTS)
override MESSAGE := $(value MESSAGE)
override SIZE := $(value SIZE)
override ACCEPT := $(value ACCEPT)
override COPIES := $(value COPIES)
override PRIVATE := $(value PRIVATE)
override REPO := $(value REPO)
export CONVERSATION HUB_ACCOUNTS MESSAGE SIZE ACCEPT COPIES PRIVATE REPO
.DEFAULT_GOAL := help
.PHONY: help install-incus-client unlock hostkey-verify render provision deploy-pi incus-remote local-dns deploy-instance deploy tunnel status setup-telegram setup-matrix setup-account setup-github setup-vault setup-llm-keys check-copies check-inventory check-settings guard-settings test quality diagnose-reboot diagnose-disk diagnose-containers diagnose-io diagnose-hermes diagnose-postgres diagnose-devices disk-grow hermes-start db-up pool-grow snapshot ask

ask:
	bash scripts/host/ask.sh "$$MESSAGE" "$$CONVERSATION"

check-copies:
	@python3 inner/skills/walle-account-manage/walle-repository-publish/scripts/check_copies.py --copies "$$COPIES" --accept "$$ACCEPT" --memory "$$HOME/.local/state/walle/copies.json" $${PRIVATE:+--private "$$PRIVATE"}

check-inventory:
	bash scripts/check/inventory.sh

check-settings:
	@bash scripts/check/settings/guard.sh check "$$REPO"

db-up:
	bash scripts/pi/run.sh container-start postgres litellm

deploy:
	bash scripts/deploy/all.sh

deploy-instance:
	bash scripts/deploy/instance.sh

deploy-pi:
	bash scripts/deploy/pi.sh

diagnose-containers:
	bash scripts/pi/run.sh containers

diagnose-devices:
	bash scripts/pi/run.sh devices

diagnose-disk:
	bash scripts/pi/run.sh disk

diagnose-hermes:
	bash scripts/pi/run.sh hermes

diagnose-io:
	bash scripts/pi/run.sh io

diagnose-postgres:
	bash scripts/pi/run.sh postgres

diagnose-reboot:
	bash scripts/pi/run.sh reboot-why

disk-grow:
	bash scripts/pi/run.sh disk-grow "$$SIZE"

guard-settings:
	@bash scripts/check/settings/guard.sh guard "$$REPO"

help:
	@grep -hE '^[a-z-]+:' $(MAKEFILE_LIST) | cut -d: -f1

hermes-start:
	bash scripts/pi/run.sh container-start hermes

hostkey-verify:
	bash scripts/pi/hostkey-verify.sh

incus-remote:
	bash scripts/host/incus-remote.sh

install-incus-client:
	bash scripts/host/install-incus-client.sh

local-dns:
	bash scripts/host/local-dns.sh

pool-grow:
	bash scripts/pi/run.sh pool-grow "$$SIZE"

provision:
	bash scripts/provision.sh

quality:
	quality check --staged

render:
	bash scripts/render.sh

setup-account:
	bash scripts/setup/account.sh

setup-github:
	bash scripts/setup/github.sh

setup-llm-keys:
	bash scripts/setup/llm-keys.sh "$$HUB_ACCOUNTS"

setup-matrix:
	bash scripts/setup/matrix.sh

setup-telegram:
	bash scripts/setup/telegram.sh

setup-vault:
	bash scripts/setup/vault.sh

snapshot:
	bash scripts/pi/run.sh snapshot "pre-deploy-$$(date -u +%Y%m%d-%H%M)"

status:
	bash scripts/status.sh

test:
	bash scripts/check/test.sh

tunnel:
	bash scripts/host/tunnel.sh

unlock:
	bash scripts/pi/unlock.sh

include $(wildcard make/*.mk make/*/*.mk)
