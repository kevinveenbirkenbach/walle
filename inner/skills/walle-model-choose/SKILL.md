---
name: walle-model-choose
description: Pick the model for a task and stay within the model budget; handle a model that refuses or fails. Use before heavy reasoning, code or long tasks, when a budget warning comes, when a model fails, or when a model refuses a task.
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
