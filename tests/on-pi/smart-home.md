# Smart home on the real Pi

You need the Zigbee stick, one lamp, one smoke detector or leak sensor and one siren. Set `memory` of walle's box to `5GiB` in `inventory/live/host_vars/<Pi>.yml` first.

| # | Command or action | What must come out |
|---|---|---|
| 1 | `make home-memory` | the memory of the Pi and of walle's box; write the numbers down |
| 2 | `make setup-home`, plug the stick in when it says so | "Your stick is a ..." with the name on your stick |
| 3 | `make deploy-home` | the last line starts with "OK:" |
| 4 | `make setup-home`, pair the lamp, the sensor and the siren | each is named, the lamp went on and back, the siren rang for 2 seconds |
| 5 | `make setup-home`, press the button of the lamp again | "I know it", with its name and room |
| 6 | press the switch of the lamp by hand, look into Home Assistant | the state follows, and nothing switches it back |
| 7 | pull the network cable of the Pi and stop walle's box, then press the test button of the sensor or put it into water | the siren rings within 5 seconds |
| 8 | put the cable back and start walle's box | the message about the alarm arrives in the chat |
| 9 | only with the change in core: say "walle, kitchen light off" | the lamp is off, and only then he says "done" |
| 10 | `make home-memory` | both boxes stay below their limits; send the numbers with the ones of step 1 |

A smoke detector sends its test alarm over Zigbee only with some makers. If the siren stays silent in step 7, use the leak sensor before you call it broken.
