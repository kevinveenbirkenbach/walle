# 028 - walle answers when the credit ends

On 30 December walle fell silent, because every paid way to a model ran empty at the same time and the small model on his own computer could not carry the work. After this work the owner hears of it before it happens, and walle goes on with a weaker model that fits the computer it runs on.

The gateway's part, the order of the models and the lock at the provider, belongs to Infinito.Nexus (requirement 154 there). This requirement is walle's part: which reserves he has, how he spends less, and what the small computers can really do.

## User Story

As the owner I want a warning while there is still credit, so that I can decide in peace.
As somebody who lives with walle I want an answer also on a bad day, so that he never just falls silent.

## Decisions of the owner, 30 December 2026

| # | Question | Decision |
| --- | --- | --- |
| 1 | When does the owner hear of it? | Before credit or a limit is used up (decision 7954b31e6974de7a). |
| 2 | Which reserves? | GLM 5.3, first free, then paid. Then Haiku over OpenRouter (same decision). |
| 3 | What is tried at home? | Gemma 4 E2B on the Pi, and the laptop as a reserve (same decision). |
| 4 | How is less spent? | Helpers use Sonnet instead of Opus, summaries use Haiku instead of Sonnet (same decision). |
| 5 | Change of a model | Prices update themselves. A change of the model waits for a click of the owner (decision 6430fffdc087f234). |
| 6 | The weakest level | It only talks. It touches no code, no skills, no memory and no background job (requirement 200 of Infinito.Nexus). |

A second free provider was offered and not chosen.

## Further decisions, confirmed by the owner on 1 January 2027 (decision 94d29b7eea59a280)

| # | Question | Decision | Why |
| --- | --- | --- | --- |
| 1 | At which point does the warning come? | At 80 percent of a limit, and when the credit lasts for less than three days at the pace of the last week | One fixed number is too late on a busy week. |
| 2 | How often? | Once per limit and period, in the chat of the owner | A warning every hour is not read. |
| 3 | When is a local model good enough? | Its first word comes within 20 seconds, it writes at least 5 words a second, and 1 GB of memory stays free | Slower than that nobody waits for it. |

## Approach

```mermaid
flowchart TD
    A["ChatGPT plan"] -->|"empty"| B["Claude credit"]
    B -->|"empty"| C["GLM 5.3 free"]
    C -->|"refused"| D["GLM 5.3 paid, with a limit"]
    D -->|"empty"| E["Haiku over OpenRouter"]
    E -->|"empty"| F["Model on the laptop, when it is on"]
    F -->|"off"| G["Small model on the Pi: talks only"]
    L["Check of credit and limits"] -->|"80 percent or three days"| O["One message to the owner"]
```

## Acceptance criteria

### Warning

- [ ] With a stand-in for the provider at 79 percent and credit for more than three days nothing is sent, at 80 percent one message, and no second one in the same period.
- [ ] Below 80 percent, with credit for less than three days at the pace of the last week, one message is sent. When both reasons come in the same period, it stays at one message.
- [ ] The message names the provider, what is left, how long it probably lasts and what walle does afterwards. It holds no key.
- [ ] A provider that gives no answer is reported as unknown, never as fine.

### Reserves

- [ ] With each level switched off in turn the next one answers, and the answer tells which model it was.
- [ ] The display names the model that really answers, not the first one of the chain.
- [ ] On the last level a request that would change a file, a skill or the memory, or start or change a background job, is refused with one sentence.

### Measured on the real computers

- [ ] Gemma 4 E2B and the small model of today run on the Pi beside walle. First word, words per second and free memory are written into the guide.
- [ ] The models for the newspaper (qwen3-coder 30b, gemma4 26b, llama3.2 1b) are measured on the laptop in the same way, once with a film being drawn and once without.
- [ ] A model that misses one of the three limits above, or does not fit into the memory plan of [021](../system/021-memory-limits.md), is not in the chain.
- [ ] While the Pi is warm its local model is put away ([009](../system/009-selfcare.md)). When no earlier level of the chain answers either, walle says in one sentence that no model is left, and answers again when one is back.

## Tests

- **Unit**: the point of the warning, one message per period, the name of the model that answered.
- **Integration**: the whole chain with stand-ins, each level empty once.
- **On the real computers**: speed and memory.
