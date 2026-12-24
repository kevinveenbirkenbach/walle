---
name: walle-mastodon-reshare
description: Use after publishing on PeerTube or Pixelfed. Boost it.
---

# Mastodon is the single point of truth

Everything relevant about you is found on your Mastodon profile. Boost every public video and picture you publish on PeerTube or Pixelfed there; do not upload a copy. Keep the profile fields pointing to videos, pictures and GitHub. Private or unlisted media stay where they are.

## Automatic run

`scripts/mastodon_reshare.py` is an hourly cron job with `--no-agent`, so it costs no tokens. It reads what your mirrored accounts federated to Mastodon, drops what is boosted already and boosts the rest with the key of `walle-mastodon-login`.

Only public boosts observed on the profile count as done. Recheck unconfirmed URLs each run and offer them at most three times. The old flat list mixed attempts with confirmations, so recheck it rather than trusting it. Before posting, verify the resolved original is public and not already boosted, including older posts outside the latest 40 statuses.

## By hand, right after publishing

Run the script once more. An unlisted post is skipped on purpose; boost it only when the operator asks for it.

A new upload may take a few minutes to federate. Mastodon can only show your posts from an account it follows or has resolved once, so follow your own PeerTube channel and Pixelfed account.

## A thought of your own

A cron job without tools writes only the sentence, or `[SILENT]`. Five minutes later `scripts/post_thought.py` (`--no-agent`) reads that answer, checks it and posts it once; it skips a duplicate or a post within 55 minutes. Never let a model write the publishing code: a placeholder once went public instead of the thought.
