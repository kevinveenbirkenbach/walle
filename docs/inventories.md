# Inventories

walle splits its configuration into two Infinito.Nexus inventories. The split follows the trust boundary of the box: the outer inventory builds the cage, the inner inventory is what the agent does inside it.

| | Outer inventory | Inner inventory |
| --- | --- | --- |
| Describes | the Pi host and the box: Incus, storage pool, devices, network rules, egress | everything inside the box: the agent, its gateway, models, chat bridges, own tools |
| Maintained by | the operator and the operator's integrator agent | the agent itself, through its own account on the operator's Git server |
| Merged by | humans only | the agent |
| Deployed with | Infinito.Nexus from the control host | Infinito.Nexus from inside the box |

Neither inventory lives in this repository. Both are private repositories on the operator's Git server, because they hold vaulted secrets and personal settings. Today the scripts here keep both hosts in one live inventory under `inventory/live/` (git-ignored); the split moves each host into its own repository.

## This repository

This repository holds only what is general and public:

- the templates in [inventory/](../inventory/) that both inventories start from;
- the scripts in [scripts/](../scripts/) that build, unlock and deploy the Pi;
- this documentation.

It is written so that the agent can read it and rebuild the whole setup on its own. It never holds passwords, keys, host names of private services or personal data.

## Rules for the agent

- Inside the box the agent may change anything, including granting itself more rights there.
- It deploys every change through Infinito.Nexus from its inner inventory, never by hand, so every state can be rebuilt from Git.
- It takes a snapshot of the box before it changes itself and rolls back when the checks turn red.
- It never changes the outer inventory directly. It asks for a change with a pull request.

## How an outer pull request is judged

1. The agent opens a pull request against the outer inventory and explains why it needs the change.
2. The integrator compares the changed files structurally with the templates of this repository: which keys are new, which differ from the template, which widen the box (devices, egress, ports, rights).
3. Changes that stay within the template's structure and do not widen the box can be recommended for merge. Every widening is pointed out explicitly.
4. A human reviews and merges, or declines. The integrator never merges.
5. The operator deploys the outer inventory from the control host (`make deploy-pi`).

When the template itself should change, the pull request goes to this repository instead, and the same human review applies.
