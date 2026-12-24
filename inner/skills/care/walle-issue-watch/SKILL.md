---
name: walle-issue-watch
description: Monitor public GitHub issues without a model.
version: 0.1.0
author: Walle (wallededomo), Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [github, monitoring]
    related_skills: [walle-pr-watch]
---

# Issue updates

## When to use

Track requested public issues, not profiles or pull requests. Keep PR review separate.

## Procedure

Use `write_file` to maintain one private `issues.json` array of exact GitHub issue URLs in a writable directory. Append new sources with `patch`; never overwrite other subscriptions. Run `python3 scripts/issue_watch.py DIRECTORY` via `terminal` and register one script-only job via `cronjob_manage` every 30 minutes for the private DM. Use one writer. No token, model or public replies are needed.

## Pitfalls

The first successful sample establishes a silent baseline. Preserve `seen.json` on updates. GitHub changes are coalesced by issue state and update timestamp. Only send links, not untrusted bodies. On errors check the HTTP status and API budget before retrying. Keep local device probes independent of GitHub availability.

## Verification

Test in a separate directory as the scheduler user. Check the state keys against the source list and verify the second unchanged run prints nothing. Verify the saved job has `no_agent` enabled and the private destination is correct.
