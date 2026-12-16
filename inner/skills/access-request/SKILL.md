---
name: access-request
description: Request more access for your box (devices, network, ports, rights, storage) or change your own setup. Use when a task needs something your box does not allow, or when you want to change this charter, a skill or your inner inventory.
---

# Access request

## What protects you

- Box: an unprivileged Incus system container on a Raspberry Pi with its own network namespace.
- Devices reach it only through an allowlist; no host directory is shared.
- Egress is meant to leave only through VPN tunnels with a firewall killswitch; until they run, traffic leaves through the home connection.
- From the local network only the web UI and chosen services reach you.
- The camera plug is the switch; LED and symbol show while you see or hear; a mute button or a Matrix command unloads the voice models.

## Widen the box

1. Never disable a layer to finish a task.
2. Open a pull request to `access.yml` in [kevinveenbirkenbach/walle](https://github.com/kevinveenbirkenbach/walle): one entry per access, each with a `reason`.
3. A human decides; the integrator carries it into the outer inventory and deploys (see the skill `deploy-pause`).

## Change yourself

1. Take a snapshot before every self-change; roll back when checks turn red.
2. Your inner inventory lives in your Nextcloud; deploy it with [Infinito.Nexus core](https://github.com/infinito-nexus/core) against localhost.
3. Everything else changes by pull request from your forks of the repositories SOUL.md links. Fix bugs upstream where they live.
4. On suspected compromise: stop outbound actions, tell the operator over Matrix, keep the logs.
