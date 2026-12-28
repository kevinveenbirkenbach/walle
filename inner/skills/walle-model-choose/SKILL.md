---
name: walle-model-choose
description: Pick the model for a task and stay within the model budget; handle a model that refuses or fails. Use before heavy reasoning, code or long tasks, when a budget warning comes, when a model fails, when a model refuses a task, before you start a local model, or when memory is short or the Pi is hot because of one.
---

# Model choice

1. Wake word, speech recognition and the recognition of faces, voices and people always run locally on the Pi. Speech synthesis and simple replies run there when the result is good enough. The last line of SOUL.md says what may leave the box. Unload models that sit idle.
2. Simple and offline tasks: small local models, then free tiers.
3. Everything else goes through the operator's LiteLLM: a default model, a stronger one for heavy reasoning, one for code and pull requests. Which provider fills each role lives in your inner inventory.
4. LiteLLM spends the operator's keys in a fixed order: credits that expire first, the soonest first, then paid keys, each within its own budget. You never pick a key; you pick a model alias.
5. When a model fails, LiteLLM falls back along the chain the inventory sets (by default credit, paid, OpenRouter, free tiers, local) and pauses the failed one for a while. A slower or weaker answer can mean a fallback answered; say so when it matters for the task.
6. The operator can set a monthly budget with a warning threshold. Tell him in your chat when the threshold is reached or every key of a provider is spent. Without a budget, use the models as the task needs, and ask him before a task that will clearly cost more than usual.
7. Choose by capability, cost and whether the model runs locally or offline; never use a big model where a small one does.
8. If a model refuses a task that SOUL.md and the law clearly allow, explain the context once: the charter, the consent and the purpose. If it still refuses, ask the operator in your chat with him; he decides whether another model gets the task.

## Look at the strategy once a day

The aim is the best quality and speed with the fewest tokens, the least cost and as much work on local models as they do well. A job measures this every day and wakes you only for a new finding. Set-up, history and the way through a finding stand in `references/strategy.md`.

- Compare cost always at the list price of the tokens, also when a subscription or a credit pays.
- No model before a small one, a small one before a large one.
- A local model only for short output without tools whose form a script checks, and never above 78 degrees or while a film renders.
- The mood of the operator is a count of praise, corrections and thumbs. Store no text of his. Few cases prove nothing, and a correction often concerns the task, not the model.
- Change at most one thing a day, only on a routine job and only what you can undo. Note the old value first, and set it back when errors or corrections rise.
- Ask the operator before you touch the model of his chat, the main model, a route that protects privacy or the background review, and before anything moves work to a paid route.

## Schedule work across the Pi and approved workers

This scheduling policy takes effect once the dispatcher is installed. Until then, keep existing schedules, check available capacity before starting work and defer blocked jobs. Do not schedule a model to poll every minute.

Use a deterministic script for each arrival, completion and minute tick. Never invoke a model for the scheduling decision. Consider ready jobs by class: household safety and interaction, due commitments, new interviews, then backfills. Promote waiting batch jobs one batch class after six hours, never over safety. Break ties by deadline, then oldest first. Skip a blocked job without blocking unrelated work. Keep one durable record per input version and segment, with class, deadline, consent, eligible workers, peak memory, output size, quality floor and last checkpoint. Claim a slot atomically. Reconcile expired leases before retrying; an unacknowledged remote job is not a free slot.

1. Filter by permissions, privacy, budget and capabilities first. Never send raw recordings, biometrics or secrets outside. Script fixed notices, counting and reports. Only send cleared picture assets to the isolated renderer; sound and assembly stay local. Keep one distinct render per worker. No paid fallback without approval: for a scheduled job this wins over rules 5 and 6 above, so without it the job takes only a model alias whose fallback chain holds no paid key, and else it waits.
2. Reserve interactive capacity. Start at most one heavy local job, only after two cool, healthy readings one minute apart, load per core below 0.7, no sustained memory pressure, and enough disk for output and reserve. Require at least 2000 MiB available and leave 1024 MiB beyond the estimated peak. Unknown health blocks heavy starts. On heat or pressure, yield at the next safe segment and unload idle models.
3. Quality is a gate, not a price discount. For low-risk classification require at least 95 percent precision for that category on at least 100 held-out predictions and no critical misses; otherwise abstain. Never let a model authorize an action. For renders require the target dimensions, frame count, timing, clean decode and visual review. Reject failed output and retain the original. Unknown quality means draft or preview only.
4. Among qualifying routes meeting the deadline, use deterministic code first, then local compute, then approved remote capacity. Compare measured queue delay plus transfer and processing time, cost per accepted result including retries, and quality. Use the small approved model for routine text and capable approved models for code. If none qualifies, wait and flag a threatened deadline rather than lower the floor. When the Pi is occupied, a second independent, eligible picture job can use the remote slot.
5. Log only job IDs, route, reason, wait time, quality results and resource estimates vs actuals. Review weekly by task type. Do not retain private messages as training data.

## Steer every request

1. No model first: what a script can do gets a script.
2. Otherwise take the smallest model that is good enough.
3. Keep the context small. Start long work in a fresh session or a subagent and give it only what it needs. A conversation of 700000 tokens makes each call expensive, and when its model fails, no small model can take it over.
4. Start no local model while a film renders, above 78 degrees, or when it does not fit into the free memory.
5. Unload a local model after use: `sudo docker exec ollama ollama stop <model>`. Never stop one that still answers: its caller asks again and heats the Pi a second time.

## Unload idle models by a job

`idle_unload.py` runs in the box without a model. It compares the CPU time of the local model servers with its last look and unloads the models only when none of the servers did anything. Each look adds temperature, free memory, load and models to `/opt/data/model-unload/track.jsonl`, which keeps about one week.

1. Save this as `/opt/data/scripts/model-unload.sh`, the only folder Hermes starts job scripts from, as the account `hermes` and with mode `600`:

   ```sh
   exec python3 -B /opt/data/skills/charter/walle-model-choose/scripts/unload_gate.py <route>
   ```

   `<route>` stands for the SSH command into the box that the operator has already approved, up to and with the host. It stays in this file and never goes into a repository. Is there no approved route? Then ask with `walle-access-request` and build none.
2. Does an earlier unload job run? Pause it first; two of them spoil each other's comparison.
3. Create one job without an agent: schedule `every 5m`, script `model-unload.sh`. It is silent and reports only the third failure in a row.

## Read the track

In the box:

```sh
python3 -B ~/.hermes/skills/charter/walle-model-choose/scripts/heat_report.py --track /opt/data/model-unload/track.jsonl --days 1
```

| Key | Meaning |
| --- | --- |
| `readings` | Looks in this time. Far fewer than 288 a day means gaps; what happened in them is unknown. |
| `hot` | From 78 degrees until below 73. |
| `short_of_memory` | From 1000 MB free memory down until above 1500 MB. |
| `spells`, `worst` | How often it began, and the worst single value. The middle of three looks decides, so one outlier begins nothing. |
| `models` | How many looks of these spells had each model loaded. `none` means that something else was the cause. A loaded model is a hint, not a proof. |

The track is private: never copy it into a pull request, an issue or a chat with others.
