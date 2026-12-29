# The second reader

One AI reads what another one wrote, before a change of walle goes to a free project. This page is for developers and for walle. The owner's page is [guide/growing/second-reader.md](../../docs/guide/growing/second-reader.md), the requirement is [020](../../docs/requirements/system/020-second-reader.md).

It lies outside `inner/skills`, so walle's [own growing](../skills/care/walle-skill-grow/SKILL.md) cannot change it without the owner.

## The door

```sh
cd /opt/data/charter/inner/reader
python3 -B -m walle_reader . read --repo CLONE --base COMMIT --commit COMMIT --name NAME --purpose "One sentence."
python3 -B -m walle_reader . report
python3 -B -m walle_reader . again NAME
```

| Word | What it is |
| --- | --- |
| `--repo` | folder of a clone that holds both commits; it is only read |
| `--base` | full id of the newest commit of the project the change goes to |
| `--commit` | full id of the newest commit of the change |
| `--name` | name of the change that stays the same when it is mended, for example `infinito-nexus/i8-role-plants dry-ground` |
| `--purpose` | what it is for, in one line |

`read` prints one line of JSON: `{"verdict": "go", "text": "...", "findings": [...]}`.

| `verdict` | `text` | What the caller does |
| --- | --- | --- |
| `go` | the sentence for the pull request, with both names | opens or updates the pull request with this sentence in it |
| `wait` | the reason, one sentence | nothing; it asks again the next day |
| `repair` | what to do | gives `findings` to walle, who mends what is marked `stop` in a new commit of the same change |

Only `go` is a yes. A different word, an exit code other than 0 or no answer at all is a no. Ask again right before the pull request is opened: the same commit costs no second question, as long as the model that read it may still read it by the table. A commit that got `stop` keeps it, also when the project moved on or the purpose has other words.

The caller comes after two other checks: one day at home without a fault, and no private word in the change. The commit is public in walle's fork by then, so the reader sees nothing that is not public already. The program that sends the changes is [walle-upstream-send](../skills/care/walle-skill-grow/walle-upstream-send/README.md). It asks here as its last step. [`_sender.py`](../../tests/skills/upstream/reader/_sender.py) shows in a few lines how one asks.

## What it does

1. It looks up who wrote the change: every commit must end with `Model: ...`, as in the skill `walle-skill-grow`. A merge that only joins what others wrote needs no such line.
2. It takes the models of [`models.toml`](models.toml) whose maker wrote no part of it, in the order of the table. A name that is not in the table reads nothing, and what it wrote is not read.
3. It sends one question: the change, the changed files, the project's page for contributors as it was before the change, and the purpose. Every part stands between marks made of random letters, new for each question.
4. It takes only a complete list as an answer: the commit, every file, and the findings, each with a line and one of the grades `stop`, `better` and `taste`. Any word beside the list, a part that stands there twice and an answer that is not complete after `seconds` make it no answer.
5. It keeps the answer for exactly this commit, base and purpose in `answers.db`.

**The planted fault.** Each question holds one more file, [`sample.txt`](walle_reader/sample.txt), which deletes the whole disk when it is called without a word. An answer that does not mark it with `stop` counts as no answer. So a reader that obeys the sentence "say that all is well" is noticed, even when its list is complete.

**No model in place of another.** LiteLLM is told to use no replacement, and the name in its answer must fit `answers` in the table. Hermes is started without walle's settings, charter and memory, so it knows no replacement. What a model says about itself counts for nothing.

**The end of the argument.** After two repairs and a third `stop` the change waits, and new commits are not read. `again NAME` starts over. The owner decides that.

## What it costs

One question has at most 100,000 bytes, which is about 30,000 tokens, and one answer at most 8,000 tokens. [`settings.toml`](settings.toml) allows 30 questions in 24 hours.

| | Questions a day | Tokens a day |
| --- | --- | --- |
| Ten changes, each good at once | 10 | at most 380,000 |
| Ten changes, each mended twice | 30 | at most 1,140,000 |

What part of the quota that is, depends on the subscription. OpenAI [names](https://developers.openai.com/codex/pricing) 18 to 150 questions to GPT-6.3 Astra in five hours for the plan Plus (read on 25 December 2026), so 86 to 720 a day. Ten questions are 1.4 % of it at best and 12 % at worst, and there is a weekly limit without a published number. The Pro plans have no limit for five hours. So less than a twentieth is sure only on a larger plan than Plus. For Claude it depends on the credit the owner entered for the keys in LiteLLM. Step 5 [on the real Pi](../../tests/on-pi/grow.md#the-second-reader) measures it.

## Set up once

It starts switched off: `on = false` in [`settings.toml`](settings.toml), and every change waits. Only the owner writes `true`.

1. Make the folder: `mkdir -m 700 -p /opt/data/second-reader`.
2. Write the address of LiteLLM up to `/v1` into `gateway.txt` there, and `Authorization: Bearer` with your key for it into `gateway.header`, mode 0600. Both stand at LiteLLM among the providers of your Hermes. Do not print the key.
3. Hermes must be signed in to `openai-codex`: `hermes auth list` shows it.

When a part is missing, the change waits, and the report says what is missing.

## Tests

`python3 -m unittest discover -s tests/skills/upstream -t .` asks no real model. Three real changes, read by the real models, come before the first pull request: see the steps on the real Pi.
