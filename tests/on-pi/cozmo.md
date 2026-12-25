# Try Cozmo on the Pi

walle runs these steps in his box, in this order. A resident stands next to the table and can catch the robot. Outside the quiet hours, with no guests in the room.

Before you start: `make setup-cozmo`, `make deploy-pi` and `make deploy-cozmo` are done. The charger stands in the middle of a table with at least 60 cm of free table in front of it. Cozmo sits on it. If the table has a rim, take it off on the side Cozmo looks at, so that step 6 can prove the sensor.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `systemctl is-active walle-cozmo walle-cozmo-wifi; ip route get 1.1.1.1; ip route get 172.31.1.1` | Two times `active`. The way to 1.1.1.1 uses the box's own network card, the way to 172.31.1.1 uses the WiFi stick. |
| 2 | `sudo bash -c 'echo hello > /dev/udp/172.31.1.1/5551'; walle-cozmo status` | First `Operation not permitted`: only the service may talk to the robot, not even root. Then `status` ends with 0 and says that Cozmo sits on its charger. If it says that Cozmo sleeps, lift it off the charger, put it back and wait two minutes. If it names the WiFi stick instead, write the sentence down and wait five minutes. |
| 3 | `walle-cozmo face dinner && walle-cozmo say "Dinner is ready"` | Knife, plate and fork on its face, then the sentence in walle's voice. |
| 4 | `cat /run/walle/state.json; umask 077; walle-cozmo look > /dev/shm/cozmo.jpg; ls -l /dev/shm/cozmo.jpg; rm /dev/shm/cozmo.jpg` | A red light and a camera sign on the robot, then a file of a few thousand bytes. If `state.json` is missing, `look` refuses and says so: the camera needs that file. |
| 5 | `walle-cozmo drive 200` | It leaves the charger and stands about 20 cm in front of it. It does not stop at the lip of the charger. |
| 6 | `walle-cozmo drive 500` twice, with a hand below the edge | It stops at the edge of the table by itself, ends with 1 and names the edge. |
| 7 | `walle-cozmo drive -60; walle-cozmo turn 180 & sleep 1; walle-cozmo stop; wait` | Run it within a minute after step 6. It backs away from the edge. The turn ends at once, `stop` ends with 0 and the turn with 1. |
| 8 | `walle-cozmo turn 180`, and the resident lifts it in the middle of the turn | The wheels stand still in the hand. The order ends with 1. Put it back on the table, 30 cm in front of the charger. |
| 9 | `walle-cozmo turn 180 & sleep 1; sudo ip link set wlan1 down; wait` with the name of the stick from step 1. Restart nothing. | With the link cut the wheels stand still within two seconds, and the order ends with 1. The service brings the link back by itself: within two minutes `walle-cozmo status` ends with 0 again. `iw dev wlan1 get power_save` says `off`. If the turn is refused because somebody holds the robot, it did not get new coordinates after step 8: write that down. |
| 10 | `walle-cozmo go-home` | The red light and the camera sign show while it looks. It finds the charger, drives onto it and ends with 0. Its charging light shows. If it stops halfway because the charger is not where it was, it does not feel the ramp: write that down. If `state.json` is missing, it ends with 1 and says so. |

Write down what was different and tell the owner. Steps 5, 9 and 10 are the ones that no simulated robot can prove.

# Try the driver's seat on the Pi

A resident drives, walle starts the page and reads along. Do the ten steps above first. Start the web service in the box. It runs until you stop it with Ctrl and C:

```bash
printf '{"address": "127.0.0.1", "port": 8095, "hosts": ["127.0.0.1:8095"]}' > /dev/shm/cozmo-web.json
sudo -u walle-cozmo /opt/walle-cozmo/venv/bin/python -I -m walle_cozmo.seat.web /dev/shm/cozmo-web.json /run/walle-cozmo/orders.sock
```

Bring port 8095 to a laptop with an SSH tunnel and open `http://127.0.0.1:8095/` there. A browser hands out a controller only on such an address or over HTTPS.

| # | Do | What must come out |
| --- | --- | --- |
| 1 | On the floor: press "Drive Cozmo", say "On the floor", push the stick ahead and hold it for six seconds | It rolls evenly and does not jerk. If it jerks every 0.15 to 0.3 seconds, the firmware starts each curve anew instead of putting it behind the last one: write that down, it decides how the seat has to send. A second sign of the same thing: it stops again and again, and the page says "Something blocks Cozmo" although nothing is in its way. Then the firmware reports the old curve as interrupted. |
| 2 | Push the stick ahead and to the left by half, for a whole circle | It comes back to within a hand's width of its start. If it drives straight or stands, the firmware does not know the path segment for a curve. |
| 3 | Hold the stick and close the page | It stands within a second. |
| 4 | Hold the stick, and walle runs `walle-cozmo stop` | It stands at once and stays, although the stick is still held. After letting go it drives on. |
| 5 | Hold the stick and switch the controller off | It stands within a second when the browser notices, else after eight seconds. Write down which, and the browser. |
| 6 | Hold the stick, and walle runs `sudo ip link set wlan1 down` with the name of the stick | It stands within two seconds. Bring the WiFi back as in step 9 above. |
| 7 | Hold RB until the lift is up, let go halfway down with LB, then press "Give the seat back" | The lift stops where the button was let go. About three seconds after the seat is free it goes down slowly and does not hit anything. Do it again with a folded cloth under the lift, no finger: it presses a few times, for about ten seconds, and then leaves the cloth alone. If it keeps pressing, write that down. |
| 8 | On the table, a hand below the edge: drive to the edge at a flat angle, let go, pull back shortly, then turn away with the stick | It rolls a small bow away from the edge. No track hangs over the edge. |
| 9 | Press "Explore alone" on the table, a hand below each edge in turn, two minutes | It turns away from every edge. Write down how often a track came over an edge. |
| 10 | Say "Dinner is ready", then change `state` in `/run/walle/state.json` to `guest` | Cozmo speaks. The picture is gone within a second, the red light too, and the page names the guests. |

## Before the seat gets faster

`SEAT_SPEED` and `SEAT_FAST_SPEED` are 60 mm/s, as fast as walle's own orders. This measurement has to come before a higher number: how far Cozmo rolls after its sensor reports an edge.

1. Put the charger away and stick a strip of tape along one edge of the table, 200 mm long. Put a folded blanket on the floor below it, and keep a hand there.
2. Set the speed for one run in the installed program and start it again. Use 60, then 100, then 140:

   ```bash
   sudo sed -i 's/^SEAT_SPEED = .*/SEAT_SPEED = 100.0/' /opt/walle-cozmo/venv/lib/python3*/site-packages/walle_cozmo/body/limits.py
   sudo systemctl restart walle-cozmo
   ```

3. Say "On a table". Drive at the edge at a right angle from 40 cm away with the stick fully ahead, and keep holding it. Cozmo stops by itself.
4. Measure with a ruler from the edge back to the front of the tracks. Write it down as a minus when they are over the edge. Do it five times at each speed, and five more times at an angle of about 45 degrees.
5. Put the old number back with `make deploy-cozmo` from the control host.

| Speed | Right angle, mm to the edge, five times | 45 degrees, five times | Worst |
| --- | --- | --- | --- |
| 60 mm/s | | | |
| 100 mm/s | | | |
| 140 mm/s | | | |

A speed is fine for the table when its worst number is still 10 mm or more. Then the front of the tracks never came near the edge. For the fast gear, which only works on the floor, the worst number has to be 0 or more, because a floor can have a step too. Give the table to the owner, who decides about the number.
