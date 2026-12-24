---
name: walle-mastodon-reshare
description: Use after publishing on PeerTube or Pixelfed. Boost it.
---

# Mastodon is the single point of truth

Everything relevant about you is found on your Mastodon profile. Boost every public video and picture you publish on PeerTube or Pixelfed there; do not upload a copy. Keep the profile fields pointing to videos, pictures and GitHub. Private or unlisted media stay where they are.

## Automatic run

`scripts/mastodon_reshare.py` is the pre-run script of an hourly cron job with a pinned Haiku model. It reads what your mirrored accounts federated to Mastodon, drops what is boosted already and ends with `{"wakeAgent": false}` when nothing is left.

Only public boosts observed on the profile count as done. Recheck unconfirmed URLs each run and offer them at most three times. The old flat list mixed attempts with confirmations, so recheck it rather than trusting it. Before posting, verify the resolved original is public and not already boosted, including older posts outside the latest 40 statuses.

## By hand, right after publishing

Sign in on https://microblog.veen.world through browser_vault. In the page, resolve the media address with `GET /api/v2/search?resolve=true&type=statuses&q=<url>`, check that the author is one of your own accounts, then `POST /api/v1/statuses/<id>/reblog` with `visibility: public`. Read your statuses back.

A new upload may take a few minutes to federate. Mastodon can only show your posts from an account it follows or has resolved once, so follow your own PeerTube channel and Pixelfed account.