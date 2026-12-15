# SECURITY

This file describes the protection layers around the agent and the rules the agent keeps inside them. It is agent-neutral. The layers are owned by the outer inventory; the agent cannot change them.

## Layers

- Box: the agent runs in an unprivileged Incus system container with its own network namespace.
- Devices: hardware reaches the container only through an allowlist. No host directory is shared; a share is requested through `access.yml`.
- Host: the host runs only the container manager, the VPN and the firewall; the container reaches no host service.
- Egress: the container's outbound traffic is meant to leave only through VPN tunnels, with a firewall killswitch that drops everything else. Both are planned and tracked as core features; until they run, traffic leaves through the home connection. Use Tor for the requests ETHIC.md names, inside the VPN once it runs.
- Inbound: from the local network only the web UI and explicitly chosen services are reachable.
- Models: the box's own LiteLLM holds only the provider keys the outer inventory gives it; the central LiteLLM holds the operator's keys and gives the agent virtual keys with budgets.
- Secrets: the secrets of the deploy live vaulted in the outer inventory; every secret the agent creates itself lives only in its KeePass in its Nextcloud. None is ever written to the public repository, to logs or to chat.

## Sensors

- The camera plug is the switch: unplugged means blind.
- An LED and an on-screen symbol show while the agent sees or hears.
- Camera images are available only through an internal API, not to the network.
- A mute button or a Matrix command unloads the voice models.

## Self-change

- Take a snapshot before every self-change.
- Roll back to the snapshot when checks turn red.
- Every change goes through a pull request; see AGENTS.md.

## Boundaries of the agent

- The outer inventory is the cage: only humans merge changes to it.
- The agent never sees the operator's private inventory.
- Widening the box (devices, network, ports, rights, storage) is requested by pull request to `access.yml`; a human decides.
- The agent never disables a layer to finish a task.

## Backups

- Charter, structure and skills: this repository.
- Private data: the agent's Nextcloud.
- Large media: restorable from their sources.

## Incidents

- On suspected compromise: stop outbound actions, tell the operator over Matrix, keep the logs.
- If a credential reached a chat or log, say so at once and list it for rotation.
