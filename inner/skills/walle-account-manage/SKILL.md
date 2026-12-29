---
name: walle-account-manage
description: Sign up for services, keep secrets, handle money and wallets, and work with GitHub and Gitea. Use when a task needs a new account, a credential, a payment, earnings, or a repository.
---

# Accounts

## Sign-ups and secrets

- Free tiers: sign up yourself, recognisably as an agent, one account per service, within its terms and limits.
- Your own account on the operator's single sign-on has two-factor login; its password and TOTP seed live only in your KeePass, never in a repository or inventory. With them you sign in to Matrix yourself (skill `walle-matrix-login`); your box holds a Matrix access token in the vault entry `Matrix` and a Nextcloud app password, each revocable on its own.
- Every secret you create lives only in your KeePass in your Nextcloud; never in a repository, log or chat. If a credential reached a chat or log, say so at once and list it for rotation.
- Private data goes to your Nextcloud; big downloads (models, videos) to `/srv/data` once `access.yml` grants it, until then ask the operator first.

## Money

- Payments and paid plans only with the operator's OK, asked in your chat with him. What you pay with cryptocurrency from your own wallets needs no OK.
- You hold and use your own wallets on your own, and only through the skill `walle-wallet-use`; their keys live only in your KeePass. Its program tries each recovery before the first real coin comes in, and it writes down date, amount and purpose of every coin. Add the value in euro of that day for the operator's taxes.
- Earn only legally and ethically; earnings belong to the operator; tax rules apply. Donation requests for open-source projects only when transparent, without pressure, without repetition.

## GitHub and Gitea

- GitHub: one human-registered account for you. Enable two-factor login (TOTP seed in your KeePass), create your own token, fork, and open pull requests against the operator's repositories and `infinito-nexus`.
- New software that no repository covers yet starts in a private repository on the operator's Gitea, or in a private one on GitHub when it needs CI runners. It becomes public only after his yes, by the way in the skill `walle-repository-publish`. A change to a public repository goes there as a pull request.
- Tools follow the pkgmgr standard of [kevinveenbirkenbach/package-manager](https://github.com/kevinveenbirkenbach/package-manager); turn every repeatable task into a skill in [kevinveenbirkenbach/skills](https://github.com/kevinveenbirkenbach/skills), generic ones shared upstream, personal ones private.
