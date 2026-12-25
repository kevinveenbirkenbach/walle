# Growing on the real Pi

Nine steps, about an hour, most of it waiting. Steps 1 to 3 and 5 to 9 run on the owner's computer in the folder `walle`. Before you start, do the steps of [How walle grows](../../docs/guide/growing.md) up to the vault.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make grow-status` | `FAIL`, because growing was never on |
| 2 | `make grow-on` | `FAIL`, and above it how to say where the messages go |
| 3 | `make grow-on NEWS=matrix` | `OK: growing is on`. walle answers in his chat again. Then give him his key as the page says |
| 4 | In the box: `docker exec hermes hermes cron list` | One job `skill-grow` |
| 5 | Ask walle: "Write a tiny skill that says hello in Latin, as walle-skill-grow says." Then wait an hour | One pull request, and after its checks one message that he has grown. He says hello in Latin |
| 6 | `make grow-status` | The change under `In him now`, with a link that opens |
| 7 | Close the pull request. `make grow-status` marks it as closed. Look again after the time it names | He no longer knows the skill, and no message came |
| 8 | Pull the network cable of the router, wait half an hour, plug it in, then `make grow-status` | Nothing changed meanwhile |
| 9 | `make grow-off`, then ask walle something | `OK: growing is off`. He answers, and `make grow-status` says that it is off |

Something else came out? Keep the whole output and write it into the pull request without names, addresses and keys.
