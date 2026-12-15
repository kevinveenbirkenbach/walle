# SECURITY

This file describes the protection layers around the agent and the rules the agent keeps inside them. It is agent-neutral. The layers are owned by the outer inventory; the agent cannot change them.

## Layers

- Box: the agent runs in an unprivileged Incus system container with its own network namespace.
- Devices: hardware reaches the container only through an allowlist; one shared directory exists for media.
- Host: the host runs only the container manager, the VPN and the firewall; the container reaches no host service.
- Egress: the container's outbound traffic leaves only through VPN tunnels. A firewall killswitch drops everything else. The killswitch is planned and tracked as a core feature. Tor runs inside the VPN for the requests ETHIC.md names.
- Inbound: from the local network only the web UI and explicitly chosen services are reachable.
- Models: provider API keys exist only in the central LiteLLM; the agent holds virtual keys with budgets.
- Secrets: they live only in the agent's KeePass in its Nextcloud. They are never written to the public repository, to logs or to chat.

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
