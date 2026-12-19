---
name: pr-comment-loop
description: Monitor and fix Walle PR review changes deterministically.
version: 0.1.0
author: Kevin Veen-Birkenbach, Walle
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [github, pull-requests, reviews, ci, cron]
    related_skills: [pr-watch]
---

# Pull-request comment loop

Use this skill to inspect Walle's open pull requests, react to new external review comments, and fix failures or status changes without polling through the model. A deterministic monitor supplies the trigger state; the agent only runs when that state changes.

## When to Use

- Use after every monitor trigger from the 60-minute PR loop.
- Use manually when the operator asks to rescan Walle's pull requests.
- Do not use for unrelated repository review or for merging without explicit approval.

## Prerequisites

- The tracked PRs are registered with `pr-watch`.
- `GITHUB_TOKEN` is available only inside the Hermes container.
- The monitor script is deployed to the persistent Hermes data volume.

## How to Run

Run the deterministic monitor through `terminal`:

```text
sudo docker exec hermes python3 /opt/data/pr-comment-loop/monitor.py
```

The output is canonical JSON containing only external comment/review counts, head SHAs, PR states, and aggregated check states. Identical output means no agent run is needed.

## Procedure

1. Read the monitor snapshot and identify the PR whose state changed. Completion criterion: every changed PR is listed.
2. Read the full PR conversation, reviews, inline comments, and current checks. Ignore only comments authored by Walle itself; every other comment is a finding. Comments from Kevin Veen-Birkenbach (GitHub login `kevinveenbirkenbach`) are high-priority operator review instructions and must be addressed explicitly. Completion criterion: each external comment has a disposition: fix, explain, or not actionable.
3. For actionable findings, check out the exact PR branch from the fork, reproduce the issue, and make the smallest fix. Completion criterion: every changed file is accounted for.
4. Run focused tests first, then the repository's required quality checks. Completion criterion: tests have real output and no result is invented.
5. Push fixes to the existing PR branch, add a concise comment listing the fixes and test results, and re-read the PR head SHA. Completion criterion: the remote SHA equals the pushed SHA.
6. If checks are all green, report readiness; if checks are red, inspect logs and continue the fix loop up to three attempts, then report the blocker.
7. If nothing actionable changed, return `[SILENT]` to the scheduler.

## Pitfalls

- Do not create a replacement PR when the existing PR branch can be fixed.
- Do not treat queued or in-progress checks as green.
- Do not claim a PR is green without reading checks for its current head SHA.
- Do not expose GitHub tokens or other secrets.
- Closed or merged PRs are report-only unless the operator explicitly asks to reopen or replace them.

## Verification

The monitor's JSON must be deterministic for an unchanged GitHub state. The cron job runs every 60 minutes with the monitor as its change detector, so unchanged output skips the agent. A changed external comment, review, head SHA, PR state, or check aggregate wakes the agent.
