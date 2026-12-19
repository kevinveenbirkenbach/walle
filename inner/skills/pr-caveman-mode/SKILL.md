---
name: pr-caveman-mode
description: Compact PR review state before model work.
version: 0.1.0
author: Kevin Veen-Birkenbach, Walle
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [github, pull-requests, token-saving, deterministic]
    related_skills: [pr-comment-loop]
---

# Compact pull-request mode

Use this skill for deterministic, token-saving PR work. A script reduces a monitor snapshot to one stable line per PR before the model reads comments, reviews, files, or CI logs. It does not decide whether a finding is correct and it never hides external comments.

## When to Use

- Before every PR comment-loop model run.
- When the operator asks for a compact PR status.
- Do not use the compact output as proof that a PR is green; read the exact checks for the current head before reporting success.

## Procedure

1. Run the deterministic formatter on the monitor JSON. Completion criterion: output is stable for identical input and contains every tracked PR.
2. If the formatter reports `NO_CHANGE`, return `[SILENT]` for scheduled work.
3. For each changed PR, read all external issue comments, reviews, and inline comments. Ignore only comments authored by Walle. Completion criterion: every external comment has a disposition.
4. Provide only the relevant file, line, finding, requested action, and current check state to the coding model. Do not paste unrelated history.
5. After a fix, report one compact line containing PR number, commit SHA, changed files, tests, and CI state. Expand only when the operator asks.

## Script

From the repository root, run:

```text
python3 inner/skills/pr-caveman-mode/scripts/compact_snapshot.py snapshot.json
```

The script emits `PR <repo>#<number> | <state> | head=<sha> | checks=<state> | comments=<n> | reviews=<n> | inline=<n>` and exits with code 0. Use `--previous previous.json` to emit `NO_CHANGE` when the canonical snapshot is identical.

## Verification

- JSON input is parsed strictly.
- PR keys are sorted.
- Output contains no comment bodies, tokens, secrets, or unrelated history.
- `NO_CHANGE` is emitted only when current and previous canonical JSON are equal.
