# Voice: talk to walle in the room

Say "Hey walle, what is for dinner?" and walle answers aloud, in German or in English, whatever you spoke.

## What you need

- walle runs and answers in the chat, as the setup guide shows.
- A microphone and a speaker on his computer. The conference camera of this build has both.
- A sign that everybody sees: [a light](#the-button-and-the-light) or walle's screen. He listens only while one of them shows it.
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

It downloads about 200 MB and starts the service. At the end you should see `OK: walle-voice.service runs`. When you see `NEXT:` or `FAIL:`, do what the line says and run it again. Until then he does not listen, also not with the version from before. Only when your computer does not reach his box at all, everything stays as it was. The first run without a screen always stops, because you have to name the light.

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

Ask in full sentences. He does not remember the question before, because somebody else may have asked it.

## What he can do by voice

He talks and searches the web. He does not switch, order, save or send anything by voice, because he cannot know who speaks. For that, write to him.

There are two exceptions. Each is a fixed sentence that does exactly one thing:

| Say | What happens |
| --- | --- |
| "Hey walle, Privatmodus" or "Hey walle, privacy mode" | He closes his microphone and switches guest mode on. Then he says that camera and microphone are off. |
| "Hey walle, Milch auf die Einkaufsliste" or "Hey walle, put milk on the shopping list" | He notes milk for the shopping list and repeats what he understood. While the list is offline, the milk waits in his box and gets there later. |

- Both need the part for daily life in his box. `walle-voice check` tells you when it is missing.
- Anybody may say them, also a guest. No AI model gets these sentences.
- Name one thing in one short sentence. "Can you put milk on the list?" is a question. It goes to his model, and that cannot write on the list.
- He takes five things in ten minutes. After that he says "Das ging nicht" and asks you to write to him.
- Does he say that he is not sure whether it worked? Then look at the list before you say it again. The thing may still get there.
- Does he say that he is muted, but does not know whether guest mode is on? Then write to him in the chat. Press the button when he may hear again.
- Only the chat ends guest mode, reads the list out and takes things off.

The sentences are in the table `[orders]` of the settings. You can change them there. An empty list `[]` turns an order off.

Two more things you can change:

- **What he knows.** Ask him in your chat to write it into his notes for the room, for example the dinner plan. Everybody in the room can ask for it.
- **What he may use.** In his box, `docker exec hermes hermes -p room config set platform_toolsets.api_server '["web","no_mcp"]'` sets the list of tool groups. Then name every tool of these groups in `tools` in the table `[agent]` of the settings, and run `make deploy-voice`. `no_mcp` has to stay in the list. The names are those of `hermes tools list`; groups of groups such as `all` are refused. Anybody who talks in the room can use them then, also a guest or a film.

Did you change his model or its key? Run `make deploy-voice` again.

## Make him deaf

| How | What happens |
| --- | --- |
| Say "walle, mute" or "Hey walle, mute" | his microphone closes within a second, and he stops talking |
| Press the button | the same, but an answer he has begun goes on to its end; press again and he hears again |
| Ask him in the chat | the same as the button |
| Say "Hey walle, Privatmodus" | guest mode: he is muted and also saves nothing new about anybody. This takes a few seconds |
| Pull or switch off the camera cable | the surest way: no microphone, no camera. He says so once and hears again when it comes back |

Did you just ask something? Every mute drops a question he has not begun to answer, and so does guest mode. No answer comes then. When the model has not got the question yet, it never gets it. Only the wish for guest mode still counts.

While he is muted, no other program in his box can use a microphone or the camera either. A program that still records is ended after a second.

> [!IMPORTANT]
> A muted walle cannot hear "unmute". Press the button or write to him in the chat. He also stays muted after a restart. While guest mode is on, the button does not make him hear; end guest mode first.

Watch the light or the screen after "walle, mute". When he missed it, press the button. Other words, such as "Hey walle, stumm", need a few seconds, because the speech service has to write them down first.

Does the speech service fail after "Hey walle"? Then he cannot know whether you said "mute". So he mutes himself to be safe, and his screen says so. When the service hangs, this can take a minute. Press the button when he may hear again.

## The button and the light

1. Connect a push button between a free GPIO pin and ground.
2. Connect an LED with a resistor of 330 ohm between another free GPIO pin and ground.
3. Write the numbers of the pins into the table `[panel]` of the settings, for example `chip = "gpiochip0"`, `button = 17`, `light = 27`. The names of the chips come from `gpiodetect`; take the one called `pinctrl-rp1`.
4. Restart the service.

The light burns as long as any program holds the microphone open. When walle cannot switch the light, he keeps the microphone closed.

Without a light his face on the screen is the sign, so he hears only while the screen shows his face or photos. During a film or a game, or when the screen is off, he is deaf. He keeps the face lit while he waits. When you switch off a projector with its own button, his box may not notice it. If you want a sure sign, use the light.

Did you install the screen after the voice? Set `command` and `seen` in the table `[screen]` of the settings as the comments there say. Then run `make deploy-voice` again.

## Quiet hours

The table `[quiet]` sets when he is quiet. `mode = "soft"` makes him speak softly. `mode = "text"` keeps him silent and shows the answer on his screen. While the screen is off or a film runs, it takes no answer, so the answer is lost then.

## What happens to your voice

- Before "Hey walle" the box keeps at most two seconds of sound, in memory only. Nothing is stored and nothing is sent.
- What was said before "Hey walle" is cut off. When somebody talks right into it without a pause, a piece of up to half a second can stay.
- After it, the question goes to the speech service in the same box. That service writes it into a temporary file and deletes the file when the text is there. If the text does not start with his name, walle throws it away too.
- The text of your question goes to walle like a chat message. So the model that answers him reads it, and that can be a cloud model.
- walle does not know who speaks. Things only the owner may decide still need the owner's chat account. What is said in the room does not go into his memory.
- Hermes, the program behind walle, first keeps the text of each question, also when a guest asked it. The room cannot read these texts.
- Every night his box deletes all of them that are older than one day. So a text is normally gone within two days. When the deletion fails, the box writes it into its log.
- This deletes only what is in his box. The company that runs the model may keep the question on its side, as its own rules say. A backup or a snapshot from before keeps the texts as long as you keep it.

## When something is wrong

Type these commands in his box.

| You see | Do this |
| --- | --- |
| He never reacts | `walle-voice check`, then `walle-voice status` |
| He reacts to some people only | write down who and how often; the developers page says how to add a spelling of his name |
| `no sound card is named ...` | plug the camera in, or correct the name in the settings |
| He listens, but never answers | `journalctl -u walle-voice -n 20`; the last line names the service that did not answer |
| He is deaf after "Hey walle", and nobody muted him | the speech service failed. `journalctl -u walle-voice -n 20` names it. When it runs again, press the button or type `walle-voice unmute` |
| One of the two fixed sentences does not work | `journalctl -u walle-voice -n 5` names the reason. When it names `/run/walle-orders.sock`, the part for daily life is missing or does not run |
| `questions are older than a day and Hermes could not delete them` | nothing yet: the next night tries again |
| `questions are older than two days and still there` | the nightly deletion failed. Type `systemctl start walle-forget`, then `journalctl -u walle-forget -n 5`. When the line comes again, restart Hermes and try once more |
| `the gateway may send whisper-1 to a service that is not in speech.containers` | your model gateway uses a recogniser outside his box. Deploy `svc-ai-speech`. Only if you want your voice to leave the flat, set `cloud = true` in the table `[speech]`. Then type `walle-voice unmute` |
| `no screen shows when he hears` | fit a light, or let the screen show his face: `walle-screen show face` |
| `... may use ..., which agent.tools does not name` | the profile `room` has more tools than the settings allow. Take them away, or name them in `tools` in the table `[agent]` |
| `nobody may open the microphone although he is not muted` | `systemctl status walle-mute`; this service opens the microphone again after a mute |
| `the light ... cannot be switched` | check chip and pin in `[panel]`; another program may use the same pin |
