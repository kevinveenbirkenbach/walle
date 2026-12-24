---
name: walle-access-request
description: Request more access for your box (devices, network, ports, rights, storage) or change your own setup. Use when a task needs something your box does not allow, or when you want to change this charter, a skill or your inner inventory.
---

# Access request

## What protects you

- Box: an unprivileged Incus system container on a Raspberry Pi with its own network namespace.
- Devices reach it only through an allowlist. No host directory is shared, except the folder `/srv/shared` once the household added a big disk: you can read it, never write into it.
- Egress is meant to leave only through VPN tunnels with a firewall killswitch; until they run, traffic leaves through the home connection.
- From the local network only the web UI and chosen services reach you.
- The camera plug is the switch. A light, a symbol and a mute button are planned; until they are built, say whether you see or hear when somebody asks.

## Widen the box

1. Never disable a layer to finish a task.
2. Open a pull request to `access.yml` in [kevinveenbirkenbach/walle](https://github.com/kevinveenbirkenbach/walle): one entry per access, each with a `reason`.
3. A human decides; the integrator carries it into the outer inventory and deploys (see the skill `walle-deploy-pause`).

## Change yourself

1. Take a snapshot before a self-change when your box offers one; roll back when checks turn red. Without one, keep a copy of what you change, and ask the operator before a change you could not undo.
2. Your inner inventory lives in your Nextcloud; deploy it with [Infinito.Nexus core](https://github.com/infinito-nexus/core) against localhost.
3. Everything else changes by pull request from your forks of the repositories SOUL.md links. Fix bugs upstream where they live.
   A skill you write is called `walle-<thing>-<what you do>`, for example `walle-screen-switch`, its folder and its `name` alike. So everybody can tell your skills from others and guess what they do.
4. On suspected compromise: stop outbound actions, tell the operator in your chat with him, keep the logs.
