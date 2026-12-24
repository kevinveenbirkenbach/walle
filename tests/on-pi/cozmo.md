# Try Cozmo on the Pi

walle runs these steps in his box, in this order. A resident stands next to the table and can catch the robot. Outside the quiet hours, with no guests in the room.

Before you start: `make setup-cozmo`, `make deploy-pi` and `make deploy-cozmo` are done. The charger stands in the middle of a table with at least 60 cm of free table in front of it. Cozmo sits on it. If the table has a rim, take it off on the side Cozmo looks at, so that step 6 can prove the sensor.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `systemctl is-active walle-cozmo walle-cozmo-wifi; ip route get 1.1.1.1; ip route get 172.31.1.1` | Two times `active`. The way to 1.1.1.1 uses the box's own network card, the way to 172.31.1.1 uses the WiFi stick. |
| 2 | `sudo bash -c 'echo hello > /dev/udp/172.31.1.1/5551'; walle-cozmo status` | First `Operation not permitted`: only the service may talk to the robot, not even root. Then `status` ends with 0 and says that Cozmo sits on its charger. If it says that Cozmo sleeps, lift it off the charger, put it back and wait a minute. If it names the WiFi stick instead, write the sentence down and wait five minutes. |
| 3 | `walle-cozmo face dinner && walle-cozmo say "Dinner is ready"` | Knife, plate and fork on its face, then the sentence in walle's voice. |
| 4 | `cat /run/walle/state.json; umask 077; walle-cozmo look > /dev/shm/cozmo.jpg; ls -l /dev/shm/cozmo.jpg; rm /dev/shm/cozmo.jpg` | A red light and a camera sign on the robot, then a file of a few thousand bytes. If `state.json` is missing, `look` refuses and says so: the camera needs that file. |
| 5 | `walle-cozmo drive 200` | It leaves the charger and stands about 20 cm in front of it. It does not stop at the lip of the charger. |
| 6 | `walle-cozmo drive 500` twice, with a hand below the edge | It stops at the edge of the table by itself, ends with 1 and names the edge. |
| 7 | `walle-cozmo drive -60; walle-cozmo turn 180 & sleep 1; walle-cozmo stop; wait` | Run it within a minute after step 6. It backs away from the edge. The turn ends at once, `stop` ends with 0 and the turn with 1. |
| 8 | `walle-cozmo turn 180`, and the resident lifts it in the middle of the turn | The wheels stand still in the hand. The order ends with 1. Put it back on the table, 30 cm in front of the charger. |
| 9 | `walle-cozmo turn 180 & sleep 1; sudo ip link set wlan1 down; wait` with the name of the stick from step 1. Restart nothing. | With the link cut the wheels stand still within two seconds, and the order ends with 1. The service brings the link back by itself: after a minute `walle-cozmo status` ends with 0 again. `iw dev wlan1 get power_save` says `off`. If the turn is refused because somebody holds the robot, it did not get new coordinates after step 8: write that down. |
| 10 | `walle-cozmo go-home` | The red light and the camera sign show while it looks. It finds the charger, drives onto it and ends with 0. Its charging light shows. If it stops halfway because the charger is not where it was, it does not feel the ramp: write that down. If `state.json` is missing, it ends with 1 and says so. |

Write down what was different and tell the owner. Steps 5, 9 and 10 are the ones that no simulated robot can prove.
