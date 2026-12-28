# The daily look at the model strategy

`strategy/model_strategy.py` measures the last 24 hours: cost, speed, refusals of the main model and the mood of the operator. It prints `{"wakeAgent": false}` when nothing is new, and then no agent starts. The same finding wakes you once in seven days at most.

## Set up once

1. Write the private file `/opt/data/private/model-strategy/chat.toml`, folder `700`, file `600`. Both values belong to the household and never into a repository:

   ```toml
   room = "<ID of the private chat with the operator>"
   operator = "<his Matrix ID>"
   ```

2. Save this as `/opt/data/scripts/model-strategy.sh` with mode `600`, the only folder Hermes starts job scripts from:

   ```sh
   exec <route> 'sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/walle-model-choose/strategy/model_strategy.py run'
   ```

   `<route>` stands for the SSH command to the host of your container that the operator has already approved. The detour is needed: Hermes gives a job script neither the Matrix key nor the key of the models, and a new process in the container has both. Is there no approved route? Then ask with `walle-access-request` and build none.
3. Create one job with an agent: `10 5 * * *` in the zone `UTC`, script `model-strategy.sh`, skill `walle-model-choose`, prompt "Work through the findings of the script as references/strategy.md says."

An older job may run the single file `model-strategy.py`. Point that job to the new script with `hermes cron edit <job> --script model-strategy.sh` instead of adding a second one.

## Look without a change

```sh
sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/walle-model-choose/strategy/model_strategy.py show
```

It writes nothing, but it asks the small model once more.

## Read the history

`/opt/data/private/model-strategy/history.jsonl` holds one line a day:

| Key | Meaning |
|---|---|
| `usd_by_source`, `models`, `jobs` | List price in dollars, whatever the operator really pays. `jobs` names the dearest jobs. |
| `unpriced_calls` | Calls without a known price. They are missing in every sum, so more than a few make the sums too low. |
| `chat` | Calls in the chat of the operator and the median time of one. |
| `limited_hours`, `switches` | Hours in which the main model was refused, and changes of the model within a chat. |
| `mood` | Counts of praise and corrections by the model that had answered last. `unread` says why the small model could not read; the counts then come from a short word list and lead to no finding. |
| `thumbs` | His reactions to your messages. |
| `found` | What deserved a look that day, also when it was told before. |

## Who reads the messages

The small model in `settings.toml` puts one of three labels on each message. Only the counts are stored, no word of a message. It read 23 of 24 sample messages as a person did, a local model with 1.7 billion parameters only 10, and that one took longer and heated the Pi. Try a new model on invented messages before you change it here.

## Work through a finding

1. Look at the history of at least a week first. One day is a hint, and few cases prove nothing.
2. `mood`: a correction often concerns the task, not the model. Look at what was corrected before you blame a model.
3. `job:<name>`: ask in this order whether the job needs a model at all, whether a shorter prompt does, whether a smaller model does.
4. `limited`, `switches`, `slow-chat`: tell the operator what you measured and propose one step. These concern his chat, so he decides.
5. `mood-unread`, `thumbs-unread`: mend the access as in the set-up above. Until then the mood is unknown, not good.

Before you change a job, add a line to `/opt/data/private/model-strategy/changes.jsonl` with the day, the job, the old value and the new one. Look at it again on each of the next three days, together with `walle-error-recovery`: when errors or corrections rise, set the old value back and note that, too.

Answer the operator in at most three sentences. Found nothing worth a change? Answer `[SILENT]`.
