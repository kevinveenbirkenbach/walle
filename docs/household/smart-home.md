# Smart home: lamps, sockets and alarms

After this you write "kitchen light off" to walle in the chat, or say it once he [listens](voice.md), and smoke or water makes noise in the whole flat, even without walle and without internet.

You need walle already running ([Build your own walle](../guide/setup.md)), a Zigbee stick, a Zigbee siren, and the lamps, sockets and sensors you have. Buy devices with the word Zigbee on the box. No maker's app and no account of a maker is needed.

**Buy the siren first.** Without one, only the smoke detector itself beeps.

## 1. Set it up

1. Open your `config.env` and copy the four lines that start with `HOME_` from [config.env.example](../../inventory/config.env.example) into it.
2. Leave the stick unplugged and run `make setup-home`. It tells you when to plug the stick into the Pi, and then names it.
3. Give the second box room: set `memory` of walle's box to `3840MiB` in `inventory/live/host_vars/<PI_HOST>.yml`. The next step tells you when it does not fit.
4. Run `make deploy-home`. It builds the box with Home Assistant. The first time takes a while.
5. Show the password of Home Assistant. The name is `platformadmin`:

   ```bash
   /opt/venvs/infinito/bin/ansible -i inventory/live/servers.yml <HOME_HOST> --vault-password-file inventory/live/.password \
     -m ansible.builtin.debug -a 'var=users.platform_administrator.password'
   ```

   Store it in your password manager and clear the terminal afterwards.
6. Run `make setup-home` again. It asks you one thing after the other:
   - this name and password;
   - when your night begins and ends, and your time zone;
   - the chat in which a resident says yes ([step 2](#2-the-chat-of-the-home)), if you have one;
   - then: "Press the button of the next device". It shows what came, tries it once, and asks for its room and name;
   - at the end it rings the sirens for 2 seconds and asks whether walle may use the lamps, and later the sockets.

You can run `make setup-home` as often as you like. It keeps what is there, and it is also the way to change a name, a rule or the people who may say yes.

## 2. The chat of the home

Two things need a chat: the yes for a device on ask, and a message when nobody is at home. Without a chat both are missing, and the sirens still ring.

1. Make a second Matrix account, for the home. walle's account does not work for this: nobody can say yes to himself.
2. Let a resident, not walle, create a room. Switch encryption **off** when you create it, because Home Assistant cannot read encrypted answers, and allow entry by invitation only. Your Matrix server can read this room.
3. Invite the home's account, walle and every resident. Leave walle on the role "Default".
4. You need the access token of the home's account. In Element: sign in as the home, open All settings, Help & About, Advanced, Access token. Then close the window without signing out, because signing out ends the token.
5. You need the internal room ID: room settings, Advanced. It starts with an exclamation mark.

Does your Matrix server stand in your own home? The wizard notices it, writes its address into `inventory/live/home/lan.yml` and asks you to run `make deploy-home` once more.

Residents can answer the home. **Always use Reply on the message you mean.** Two alarms can run at once, and "over" for the wet bathroom must not end the smoke alarm. A plain message in a thread does not count as a reply.

| You reply to | with | What happens |
|---|---|---|
| a question | `yes` or `no` | the device is switched, or stays as it is. After 5 minutes it counts as no |
| an alarm | `quiet` | this alarm is silent for 10 minutes |
| an alarm | `over` | this alarm ends. Its sensor is ignored until it has been calm once |

Only the people you named count, and only messages of the last 5 minutes. German words work too: `ja`, `nein`, `leise`, `vorbei`.

## 3. Look at your home without walle

Home Assistant has its own page: `https://home.<DOMAIN_PRIMARY>:8443`.

- Your computer must know the name. Add this line to its file `/etc/hosts`: `<PI_ADDRESS> home.<DOMAIN_PRIMARY>`. For a phone, enter the name in your router, if it has a page for local names.
- With `TLS_MODE: self_signed` the browser warns you, as with walle's own page ([setup, step 6](../guide/setup.md#6-say-hello)).
- Give every resident an account of their own: Settings, People, Add person, and switch on "Allow login". Do not make them administrators.

## What walle may do

| Rule | What happens | Good for |
|---|---|---|
| alone | he switches it when somebody tells him to | lamps |
| ask | Home Assistant asks in the chat, and a resident replies `yes` | fan, radio, television |
| never | walle does not even see it | everything that gets hot, doors, gates, locks, alarms |

- A new device is on ask.
- A socket stays on ask until you say what is plugged in. **When you plug something else in, run `make setup-home` and change the rule of that socket.** Nobody can see that change for you.
- Ovens, irons, heaters, doors, gates, locks and alarms are always never. This holds for a door opener or a garage door that hangs on a simple switch, too. Home Assistant knows all of them by their type, by the name you give and by the name the maker gave, in English and in German. So call an oven "oven" and a door opener "door opener", and not "Bertha".
- It works the other way too: a coffee grinder counts as hot because of the word coffee, so call it "grinder". An alarm clock counts as an alarm, so call it "clock". For doors, gates, locks and alarms the name of the room counts as well.
- A projector and a printer have to cool down before their power goes. Call them "projector", "Beamer", "printer" or "Drucker". walle may then switch the socket on by the rule you gave it, but before he cuts the power a resident has to say yes each time. Say yes only when the device is switched off and its fan stands still.
- If the socket measures power, you can write below it in `inventory/live/home/policy.yml` how many watts the device draws when it is switched off but plugged in, and run `make deploy-home`:

  ```yaml
      standby: 5
  ```

  Home Assistant shows the power of the socket. Switch the device off, wait until its fan stands still, read the number and add a little. As long as the socket measures more, walle refuses to cut the power, also after a yes, and says what to do. He is not told the number, but he learns in this way that the device runs. Below that number, without a reading and on a power strip with several switches a resident is asked. The line works for every other socket too. From then on walle asks each time before he cuts its power, also with the rule alone.
- When walle may read a sensor, its values can go to the company whose AI answers him. The sensor of a door shows when somebody is at home. Say no to "May walle read it?" when you do not want that; the alarms work anyway.
- walle says "done" only when the lamp or socket itself reported it after his order. When it stays silent he says that he does not know. Then have a look.
- Every lamp and socket keeps working by hand.

## Alarms

They run in Home Assistant alone, without walle.

| What | In the flat | Message |
|---|---|---|
| smoke, gas, water | all sirens at once, until it is over or somebody silences them | at once |
| the sensor dies during its alarm | the sirens go on for 10 minutes | when they stop |
| fridge open for 3 minutes | one chirp, again every 30 minutes | after the chirp |
| battery of a sensor low | one chirp, not at night | after the chirp |
| sensor silent for a day, also the one in a named door or valve that walle does not see | one chirp, not at night | after the chirp |
| detector or siren cannot be reached for 10 minutes | one chirp, at night only in the morning | at once |
| nothing answers any more over the Zigbee stick or a hub for 10 minutes | one chirp, at night only in the morning | one for all, with the number of deaf detectors, again every day |
| a device that must be on is off or cannot be reached for 5 minutes | one chirp, at night only in the morning | once, also at night, and once more when it has been on again for 5 minutes |
| a device on never comes back switched on after a power cut | one chirp, at night only in the morning | once, also at night |

Each detector and each siren is watched by itself, so you hear about one dead siren while the others still work. When the stick itself is gone you get one message and not one for each of them. After it is back, the detectors get 10 minutes to report before you hear about a single one. When it comes and goes, you hear about each detector that stays away. The chat does not name a device that walle must not see, and every siren is one of them. The message then sends you to Home Assistant, which shows the name.

A freezer must always be on. `make setup-home` asks you about it when you say that a fridge or a freezer is plugged in, and writes one line below that socket in `inventory/live/home/policy.yml`. You can write the same line below any other lamp or socket and run `make deploy-home`. After an update always run `make deploy-home` before `make setup-home`, because an old Home Assistant part refuses a file with a line that it does not know:

```yaml
    guard: must be on
```

It is a warning only: nobody switches the socket back on by itself. Give a freezer the rule never too, then walle cannot switch it off. The chat then names only its room. A Zigbee socket that lost its power looks alive to Home Assistant for up to two hours, so that message comes late.

After a power cut some sockets come back switched on, also the one of a kettle or a heater. walle and Home Assistant do not switch it off, because somebody may need it. The message says in which room to look; for a lock or a door it only sends you to Home Assistant. walle reads the chat, so he and the company whose AI answers him then know the room and that something is on there. When you do not want that, write another word than the room in the line `room` of this device in `inventory/live/home/policy.yml`, one that only you understand, and run `make deploy-home`. You get the next one only after that socket was off for 10 minutes. The same message comes when Home Assistant starts anew while such a device runs. It cannot come when only one room lost its power for a short time: a Zigbee socket then looks as if a hand had switched it on. Better sockets have a setting for what they do after a power cut: choose off.

You silence an alarm in two ways: reply `quiet` to its message in the chat, or switch a siren off in Home Assistant, which silences all alarms. They ring again after 10 minutes, as long as the sensor still reports.

**What cannot work without internet:** a message to your phone when you are away, and the yes in the chat when your Matrix server is outside of your home. The message waits and is sent when the internet is back. The sirens, the lamps by hand and the rules above need no internet. walle himself needs it to understand you.

**What cannot work without power:** the Pi. A smoke detector with its own battery still beeps, the sirens in the other rooms do not. This is no certified fire alarm system: keep a normal smoke detector in every bedroom.

## The stick is broken

Buy a new one, then run `make home-restore`. It writes your saved Zigbee network onto it. No device has to be paired again. Never plug the old stick in afterwards.

If the whole box is lost, `make deploy-home` and `make setup-home` bring the network, the names and the rules back. Home Assistant then knows a device again as soon as it speaks: switch each lamp once by hand and press the button of each sensor.

The saved network lies encrypted in `inventory/live/home/`, together with the rules. Copy your live inventory to a second place.

## Something does not work

| You see | Do this |
|---|---|
| "Nothing new came" | another USB port, push it in fully, use an extension cable |
| "Nothing answered" while pairing | hold the button 5 to 10 seconds, within 2 metres of the stick |
| "then it fell asleep" | press its button every few seconds while it introduces itself |
| "the Pi has ... MiB, but its boxes may take more" | make walle's box smaller, as the message says |
| "THE CHAT DOES NOT WORK" | read the reason behind it, then run `make setup-home` again |
| "the stick runs another network" | `make home-restore` brings the saved one back |
| walle says that the home does not answer | `make deploy-home`, and read its last lines |
