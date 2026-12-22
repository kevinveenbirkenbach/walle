# Smart home: lamps, sockets and alarms

You need three things: a Zigbee stick, a Zigbee siren, and the lamps, sockets and sensors you have. Buy devices with the word Zigbee on the box. No maker's app and no account is needed.

**Buy the siren first.** Without one, only the smoke detector itself beeps.

## Set it up

1. Leave the stick unplugged and run `make setup-home`. It tells you when to plug it in, and then names it.
2. Give the second box room: set `memory` of walle's box to `5GiB` in `inventory/live/host_vars/<your Pi>.yml`. The next step tells you when it does not fit.
3. Run `make deploy-home`. It builds the box with Home Assistant.
4. Run `make setup-home` again. It asks you one thing after the other:
   - your login for Home Assistant (name `administrator`, the password lies in your vault);
   - when your night begins and ends;
   - the Matrix room in which a resident says yes, if you have one;
   - then: "press the button of the next device". It shows what came, tries it once, and asks for its room and name;
   - at the end it rings the sirens for 2 seconds and asks whether walle may use the lamps, and later the sockets.

You can run `make setup-home` as often as you like. It keeps what is there.

## What walle may do

| Rule | What happens | Good for |
|---|---|---|
| alone | he switches it when somebody tells him to | lamps |
| ask | Home Assistant asks in the chat, a resident answers `yes` and the number | fan, radio, coffee grinder |
| never | walle does not even see it | everything that gets hot |

- A new device is on ask.
- A socket stays on ask until you say what is plugged in. **When you plug something else in, run `make setup-home` again and pair the socket once more.** Nobody can see that change for you.
- Ovens, irons, heaters, door locks and alarms are always never.
- Every lamp and socket keeps working by hand.

## Alarms

They run in Home Assistant alone, without walle.

| What | In the flat | Message |
|---|---|---|
| smoke, gas, water | all sirens at once, until it is over or somebody silences them in Home Assistant (then 10 minutes of peace) | at once |
| fridge open for 3 minutes | one chirp, again every 30 minutes | after the chirp |
| battery of a sensor low | one chirp, not at night | after the chirp |
| sensor silent for a day | one chirp, not at night | after the chirp |
| smoke detector cannot be reached, or no siren | one chirp if there is a siren | after 10 minutes |

**What cannot work without internet:** a message to your phone when you are away, and the yes in the chat when your Matrix server is outside of your home. The message waits and is sent when the internet is back. The sirens, the lamps and the rules on alone need no internet.

**What cannot work without power:** the Pi. A smoke detector with its own battery still beeps, the sirens in the other rooms do not. This is no certified fire alarm system: keep a normal smoke detector in every bedroom.

## The stick is broken

Buy a new one, then run `make home-restore`. It writes your saved Zigbee network onto it. No device has to be paired again. Never plug the old stick in afterwards.

The saved network lies encrypted in `inventory/live/home/`, together with the rules. Copy your live inventory to a second place.

## Something does not work

| You see | Do this |
|---|---|
| "Nothing new came" | another USB port, push it in fully, use an extension cable |
| "Nothing answered" while pairing | hold the button 5 to 10 seconds, within 2 metres of the stick |
| "It fell asleep" | press its button every few seconds while it introduces itself |
| "the Pi has ... MiB, but its boxes may take more" | make walle's box smaller, as the message says |
| walle says that the home does not answer | `make deploy-home`, and read its last lines |
