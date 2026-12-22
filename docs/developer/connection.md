# How your computer reaches walle

For developers: the layers, the SSH tunnel and when a deploy counts as green.


| Layer | What runs there | Infinito.Nexus roles |
| --- | --- | --- |
| Pi 5 host | Debian-family arm64 system on a LUKS-encrypted root, unlocked over SSH into a dropbear initramfs; Incus with a btrfs storage pool | `svc-virt-incus` |
| Incus container | Docker with Hermes Agent, LiteLLM, Ollama and PostgreSQL; the allowlisted devices | `web-app-hermes`, `svc-ai-litellm`, `svc-ai-ollama`, `svc-db-postgres`, `svc-ai-robot` |
| Control host | Your Linux machine with the Infinito.Nexus CLI, the `incus` client and `lim` | none |

The control host reaches the Pi over SSH only. The Incus socket of the Pi is forwarded through an SSH tunnel to a local unix socket, so no Incus API port is ever opened on the network. Ansible reaches the container through that tunnel with the `community.general.incus` connection. `make tunnel` keeps the tunnel open in the foreground for manual `incus` commands; close it with Ctrl-C before `make deploy`, `make incus-remote` or `make deploy-instance`, which open their own tunnel on the same socket.

Every SSH call of the scripts runs with `StrictHostKeyChecking=yes` and `BatchMode=yes`. Ansible uses the Infinito.Nexus SSH settings, which accept unknown keys; so every Ansible call first proves with a strict SSH probe that the Pi presents its trusted key. A deploy counts as green only when its log holds no more `[ERROR]`, `fatal: [` or `FAILED!` lines than `...ignoring` marks (Ansible prints an `[ERROR]` line for an ignored failure too), a `PLAY RECAP` and a recap line for the host with `unreachable=0 failed=0`. A non-zero exit status of the deploy fails the step even when the log looks green; a zero exit status alone never counts as green. Logs are written with mode 0600 and git-ignored.
