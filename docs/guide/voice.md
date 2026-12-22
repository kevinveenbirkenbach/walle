# Voice: talk to walle in the room

Say "Hey walle, what is for dinner?" and walle answers aloud, in German or in English, whatever you spoke.

## What you need

- walle runs and answers in the chat, as the setup guide shows.
- A microphone and a speaker on his computer. The conference camera of this build has both.
- A sign that everybody sees: [a light](#the-button-and-the-light) or walle's screen. Without one of them he does not listen.
- The core role `svc-ai-speech` in his box, so that your voice stays there. For a new build, add `svc-ai-speech` to `INSTANCE_APPS` in `config.env` before `make provision`. For a running build, put his host into the group `svc-ai-speech` in `inventory/live/servers.yml`, as it stands in the group `web-app-hermes`, and run `make deploy-instance`.

## 1. Give him the microphone

The number of a sound card changes when his computer restarts, so his box may use the microphone under every number. `access.yml` lists them. Is your box older than this page? Then tell it once, on your computer:

1. Run `make render`.
2. Copy the line `unix_char` from `inventory/live/vars/<PI_HOST>.yml` to the same place in `inventory/live/host_vars/<PI_HOST>.yml`.
3. Run `make deploy-pi`.

## 2. Install the voice

On your computer:

```bash
make deploy-voice
```

It downloads about 200 MB and starts the service. At the end you should see `OK: walle-voice.service runs`. When you see `NEXT:` or `FAIL:`, do what the line says and run it again. The first run without a screen always stops, because you have to name the light.

The settings are in his box in `/etc/walle-voice/voice.toml`. To change them, run `make tunnel` and leave it open. Then open a shell in his box from a second terminal:

```bash
. scripts/config.sh
incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" -- bash
```

In the box you are root. After a change run `systemctl restart walle-voice`, then `walle-voice check`.

Is your sound card not the camera? Look up its name with `cat /proc/asound/cards` and put it into `microphone` and `speaker`. Use the name, not the number.

## 3. Try it

1. Say "Hey walle, what time is it?" in one go. Or say only "Hey walle" and ask within four seconds.
2. He shows that he listens, thinks and speaks.
3. Say "Hey walle, stop" when he talks too long.

## Make him deaf

| How | What happens |
| --- | --- |
| Say "walle, mute" | his microphone closes within a second, and he stops talking |
| Press the button | the same, but he ends his sentence; press again and he hears again |
| Ask him in the chat | the same as the button |
| Pull or switch off the camera cable | the surest way: no microphone, no camera. He says so once and hears again when it comes back |

> [!IMPORTANT]
> A muted walle cannot hear "unmute". Press the button or write to him in the chat. He also stays muted after a restart. While guest mode is on, the button does not make him hear; end guest mode first.

Watch the light or the screen after "walle, mute". When he missed it, press the button.

## The button and the light

1. Connect a push button between a free GPIO pin and ground.
2. Connect an LED with a resistor of 330 ohm between another free GPIO pin and ground.
3. Write the numbers of the pins into the table `[panel]` of the settings, for example `chip = "gpiochip0"`, `button = 17`, `light = 27`. The names of the chips come from `gpiodetect`; take the one called `pinctrl-rp1`.
4. Restart the service.

The light burns as long as any program holds the microphone open. When walle cannot switch the light, he keeps the microphone closed.

With a screen alone you see his face follow what he does. After ten minutes without news the screen can go dark while he still waits for his name. If you want a lasting sign, use the light. Did you install the screen after the voice? Set `command` in the table `[screen]` of the settings and run `make deploy-voice` again.

## Quiet hours

The table `[quiet]` sets when he is quiet. `mode = "soft"` makes him speak softly. `mode = "text"` keeps him silent and shows the answer on his screen. While the screen is off or a film runs, it takes no answer, so the answer is lost then.

## What happens to your voice

- Before "Hey walle" the box keeps at most two seconds of sound, in memory only. Nothing is stored and nothing is sent.
- After it, the question goes to the speech service in the same box. That service writes it into a temporary file and deletes the file when the text is there. If the text does not start with his name, walle throws it away too.
- The text of your question goes to walle like a chat message. So the model that answers him reads it, and that can be a cloud model.
- walle does not know who speaks. Things only the owner may decide still need the owner's chat account. What is said in the room does not go into his memory.

## When something is wrong

Type these commands in his box.

| You see | Do this |
| --- | --- |
| He never reacts | `walle-voice check`, then `walle-voice status` |
| He reacts to some people only | write down who and how often; the developers page says how to add a spelling of his name |
| `no sound card is named ...` | plug the camera in, or correct the name in the settings |
| He listens, but never answers | `journalctl -u walle-voice -n 20`; the last line names the service that did not answer |
| `the gateway may send whisper-1 to a service that is not in speech.containers` | your model gateway uses a recogniser outside his box. Deploy `svc-ai-speech`. Only if you want your voice to leave the flat, set `cloud = true` in the table `[speech]` |
| `the light ... cannot be switched` | check chip and pin in `[panel]`; another program may use the same pin |
