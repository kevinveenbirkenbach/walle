# Architecture

walle stacks four layers. Each layer trusts the one below it and nothing above it.

| Layer | Runs | Set up by |
| --- | --- | --- |
| Control host | the operator's Linux machine: this repository, the Infinito.Nexus CLI, the `incus` client, `lim` | [setup guide, step 1](../guide/setup.md#1-prepare-your-computer) |
| Pi host | Raspberry Pi 5 on a LUKS-encrypted disk; only Incus, WireGuard and nftables | `make deploy-pi`, role `svc-virt-incus` |
| Box | one unprivileged Incus system container | `make deploy-pi`, from the outer inventory |
| Services | the agent and its helpers inside the box, as Docker services | `make deploy-instance` today, the inner inventory later (see [inventories.md](inventories.md)) |

## Pi host

- The root disk is encrypted. After every power-on, `make unlock` sends the passphrase into a small SSH server in the initramfs whose host key `lim` pinned.
- The host stays lean: it runs Incus, the WireGuard tunnels and the nftables rules, and no applications. Everything else lives in the box.
- The control host reaches the Pi over SSH only. The Incus socket is forwarded through an SSH tunnel, so no Incus API port is open on the network.

## Box

- An unprivileged Incus system container with its own network namespace. Root inside the box is an unprivileged user on the host.
- Every access of the box is listed in [access.yml](../../access.yml), each with its reason: hardware reaches the box only through its `devices` allowlist (`unix_char`, `gpu`, `usb`, `hotplug`, `wifi`, `gid`), and reaches Hermes only through `agent.allowlist` and `agent.hotplug`.
- Docker inside the box needs `security.nesting` (`box.nesting` in access.yml).
- Snapshots of the box are the rollback point before a change the agent makes to itself, once they are switched on (`box.snapshot_certificate` and `rights.terminal_snapshot_required` in access.yml, `HERMES_SNAPSHOT_*` in the template values).

## Services

| Service | Role |
| --- | --- |
| Hermes Agent | the agent; OpenAI-compatible API, web dashboard, chat bridges |
| LiteLLM | the model gateway inside the box; the agent only talks to it |
| Ollama | small local models, the offline fallback |
| PostgreSQL | the database of LiteLLM |
| Robot devices | `svc-ai-robot` hands the allowlisted devices to the agent |

### Model cascade

The agent asks the gateway inside the box, never a provider directly. The gateway tries, in order:

1. local models (Ollama) and the agent's own accounts with free or cheap providers;
2. the operator's central LiteLLM, which holds the operator's provider keys and budget.

Several cloud keys (for example Anthropic, OpenAI, OpenRouter) can sit behind either step. The agent maintains the first step in its own inner inventory; the operator controls the second.

## Network

| Direction | Allowed |
| --- | --- |
| LAN to box | only the ports in `network.proxies` of access.yml (80 and 443: web UI and API) |
| Box to Pi host | nothing; the box reaches no service of the host |
| Box to LAN | only the entries of `network.lan_egress` in access.yml, for example a home Matrix server |
| Box to internet | without a VPN: any; with one ([guide](../household/vpn.md)): only through the provider's WireGuard tunnel, and core's nftables kill switch drops everything else |

The tunnel to the VPN provider ends on the Pi, outside the box ([requirement 011](../requirements/system/011-vpn.md)). Planned is a second one to the operator's own server (central LiteLLM, Matrix, Nextcloud, Gitea).

## Channels

How people reach the agent is described in [channels.md](channels.md).
