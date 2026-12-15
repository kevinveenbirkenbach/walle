#!/usr/bin/env bash
# Param: WALLE_CONFIG               shell file with KEY=value overrides, sourced first; default <repo>/config.env
# Param: PI_HOST                     inventory host name of the Pi, also the hostname you give lim; default walle
# Param: INSTANCE_HOST               Incus instance name and inventory host of Hermes; default walle-robot
# Param: PI_ADDRESS                  LAN IPv4 address of the Pi; default 192.0.2.10
# Param: PI_ADMIN_USER               admin login on the Pi; default walle-admin
# Param: DOMAIN_PRIMARY              primary domain of the instance, LAN-only is fine; default walle.home.arpa
# Param: HERMES_FQDN                 host name of the Hermes vhost, rendered as the canonical domain of web-app-hermes; default hermes.ai.<DOMAIN_PRIMARY>
# Param: INCUS_REMOTE                name of the Incus remote on the control host; default <PI_HOST>
# Param: INCUS_PROJECT               Incus project of the instance; default home-<INSTANCE_HOST>
# Param: INCUS_SOCKET                local end of the SSH tunnel to the Incus socket; default ${XDG_RUNTIME_DIR:-$HOME/.cache/walle}/walle-incus-<INCUS_REMOTE>.sock
# Param: INCUS_REMOTE_SOCKET         Incus socket on the Pi; default /var/lib/incus/unix.socket
# Param: BOOT_HOST_ALIAS             host key alias lim pinned for the initramfs dropbear; default boot.<PI_HOST>
# Param: PINNED_KNOWN_HOSTS          known_hosts file lim wrote the initramfs key to; default $HOME/.config/lim/known_hosts
# Param: SYSTEM_KNOWN_HOSTS          known_hosts file holding the system sshd key of the Pi; default $HOME/.ssh/known_hosts
# Param: UNLOCK_COMMAND              command the initramfs shell runs to ask for the passphrase; default cryptroot-unlock
# Param: UNLOCK_TIMEOUT              seconds to wait for the unlocked system; default 180
# Param: INFINITO_DIR                checkout of infinito-nexus/core; default $HOME/Repositories/github.com/infinito-nexus/core
# Param: INFINITO_BIN                infinito CLI; default /opt/venvs/infinito/bin/infinito
# Param: ANSIBLE_BIN                 ansible ad-hoc binary; default /opt/venvs/infinito/bin/ansible
# Param: ANSIBLE_VAULT_BIN           ansible-vault binary the setup wizards encrypt secrets with; default /opt/venvs/infinito/bin/ansible-vault
# Param: INVENTORY_DIR               live inventory, never committed; default <repo>/inventory/live
# Param: INVENTORY_FILE              inventory file inside it; default <INVENTORY_DIR>/servers.yml
# Param: VAULT_PASSWORD_FILE         vault password file, created once with mode 0600; default <INVENTORY_DIR>/.password
# Param: VARS_FILE                   template values; default <repo>/inventory/vars.yml
# Param: PI_APPS                     applications provisioned on the Pi; default svc-virt-incus
# Param: INSTANCE_APPS               applications provisioned on the instance; default web-app-hermes svc-ai-litellm svc-ai-ollama svc-db-postgres svc-ai-robot
# Param: DEPLOY_EXTRA_ARGS           extra arguments of infinito administration deploy dedicated; default --skip-backup --validate false
# Param: MIN_FREE_GB                 free GB on / of the Pi required before its deploy; default 100
# Param: INSTANCE_WAIT               seconds to wait for the instance to run after a Pi boot; default 120
# Param: HOSTS_SELF_RESOLVE          true when core implements requirement 150 and the inventory resolves the vhost itself; default false
# Param: LOG_DIR                     deploy and step logs; default <repo>/logs
# Param: PYTHON_BIN                  Python 3 with PyYAML for make check-inventory and make test; default /opt/venvs/infinito/bin/python
# Param: CHECK_PI_VARS               Pi host_vars file make check-inventory compares with access.yml; default <INVENTORY_DIR>/host_vars/<PI_HOST>.yml, the file deploy-pi deploys
# Param: CHECK_INSTANCE_VARS         instance host_vars file make check-inventory compares with access.yml; default <INVENTORY_DIR>/host_vars/<INSTANCE_HOST>.yml, the file deploy-instance deploys
# shellcheck disable=SC2034
WALLE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WALLE_CONFIG="${WALLE_CONFIG:-$WALLE_ROOT/config.env}"
if [ -f "$WALLE_CONFIG" ]; then
  # shellcheck source=/dev/null
  . "$WALLE_CONFIG"
fi

: "${PI_HOST:=walle}"
: "${INSTANCE_HOST:=walle-robot}"
: "${PI_ADDRESS:=192.0.2.10}"
: "${PI_ADMIN_USER:=walle-admin}"
: "${DOMAIN_PRIMARY:=walle.home.arpa}"
: "${HERMES_FQDN:=hermes.ai.$DOMAIN_PRIMARY}"
: "${INCUS_REMOTE:=$PI_HOST}"
: "${INCUS_PROJECT:=home-$INSTANCE_HOST}"
: "${INCUS_SOCKET:=${XDG_RUNTIME_DIR:-$HOME/.cache/walle}/walle-incus-$INCUS_REMOTE.sock}"
: "${INCUS_REMOTE_SOCKET:=/var/lib/incus/unix.socket}"
: "${BOOT_HOST_ALIAS:=boot.$PI_HOST}"
: "${PINNED_KNOWN_HOSTS:=$HOME/.config/lim/known_hosts}"
: "${SYSTEM_KNOWN_HOSTS:=$HOME/.ssh/known_hosts}"
: "${UNLOCK_COMMAND:=cryptroot-unlock}"
: "${UNLOCK_TIMEOUT:=180}"
: "${INFINITO_DIR:=$HOME/Repositories/github.com/infinito-nexus/core}"
: "${INFINITO_BIN:=/opt/venvs/infinito/bin/infinito}"
: "${ANSIBLE_BIN:=/opt/venvs/infinito/bin/ansible}"
: "${ANSIBLE_VAULT_BIN:=/opt/venvs/infinito/bin/ansible-vault}"
: "${INVENTORY_DIR:=$WALLE_ROOT/inventory/live}"
: "${INVENTORY_FILE:=$INVENTORY_DIR/servers.yml}"
: "${VAULT_PASSWORD_FILE:=$INVENTORY_DIR/.password}"
: "${VARS_FILE:=$WALLE_ROOT/inventory/vars.yml}"
: "${PI_APPS:=svc-virt-incus}"
: "${INSTANCE_APPS:=web-app-hermes svc-ai-litellm svc-ai-ollama svc-db-postgres svc-ai-robot}"
: "${DEPLOY_EXTRA_ARGS:=--skip-backup --validate false}"
: "${MIN_FREE_GB:=100}"
: "${INSTANCE_WAIT:=120}"
: "${HOSTS_SELF_RESOLVE:=false}"
: "${LOG_DIR:=$WALLE_ROOT/logs}"
: "${PYTHON_BIN:=/opt/venvs/infinito/bin/python}"
: "${CHECK_PI_VARS:=$INVENTORY_DIR/host_vars/$PI_HOST.yml}"
: "${CHECK_INSTANCE_VARS:=$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml}"

PI_TARGET="$PI_ADMIN_USER@$PI_ADDRESS"
PI_LOG="$LOG_DIR/deploy-$PI_HOST.log"
INSTANCE_LOG="$LOG_DIR/deploy-$INSTANCE_HOST.log"
LOCAL_DNS_MARK="# walle-local-dns"
