---
name: pr-watch
description: Use to track open PRs. Deterministic check, no tokens.
version: 0.1.0
author: Walle
license: MIT
metadata:
  hermes:
    tags: [github, pull-request, cron]
    related_skills: [github-pr-delivery]
---

# PR watch

Walle's own pull requests are kept in a watch list. A script checks them
without any model call: it only reports when something changed. Standing
order from Kevin (2026-12-17).

## When to Use

- After opening any PR (every skill, charter or core PR): add it at once.
- A cron job (no model, every 30 minutes) runs `cron` and posts only real changes to Matrix. When such a report arrives, read the PR and act.
- Do not use for reviewing code; use `github-pr-delivery` for fixing a PR.

## Prerequisites

- `GITHUB_TOKEN` exists only inside the `hermes` container, so run the
  script there. State lives in `/opt/data/pr-watch/state.json`.

## How to Run

Via `terminal` on the ssh host:

- Add: `sudo docker exec hermes python3 /opt/data/skills/pr-watch/scripts/pr_watch.py add owner/repo#N`
- Check: `sudo docker exec hermes python3 /opt/data/skills/pr-watch/scripts/pr_watch.py check`
- Cron mode: `... pr_watch.py cron` prints only the report lines (empty = silent).
- List: `... pr_watch.py list`; remove by hand: `... pr_watch.py remove owner/repo#N`

## Procedure

1. `check` compares each PR with its last stored snapshot (head commit,
   comment count, review count, review-comment count, check state).
2. New commit, comment, review or check change: the line starts with
   `CHANGED`, the stored snapshot is updated (so it is reported once), and
   the PR stays on the list. Read the PR and react (see `github-pr-delivery`).
3. Merged or closed: the line starts with `MERGED` or `CLOSED` and the PR is
   removed from the list. Tell the operator once.
4. The last line is `ACTION_NEEDED=yes|no`. On `no`, answer `[SILENT]`.
5. An `ERROR` line keeps the entry; report it only if it repeats.

## Pitfalls

- Poll interval is the cron schedule; do not poll by hand.
- The first snapshot is taken on `add`, so comments made before `add` are
  not reported.

## Verification

- `python3 -m unittest tests/test_pr_watch.py` passes (no network).
- `list` shows every open PR you created and none that are merged.
