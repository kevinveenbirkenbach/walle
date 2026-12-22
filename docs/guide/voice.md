# Voice: talk to walle in the room

Say "Hey walle, what is for dinner?" and walle answers aloud, in German or in English, whatever you spoke.

## What you need

- walle runs and answers in the chat.
- A microphone and a speaker on his computer. The conference camera of this build has both.
- The core role `svc-ai-speech` on walle's box, so that speech stays in your flat.

## 1. Install it

Inside walle's box, in a checkout of this repository:

```bash
sudo make voice-install
```

It downloads about 200 MB, starts the service and ends with `OK: walle listens`. When it prints `NEXT:`, write the named line and run it again.

Is your sound card not the camera? Look up its name with `cat /proc/asound/cards` and put it into `microphone` and `speaker` in `/etc/walle/voice/voice.toml`. Use the name, not the number: the number changes after a restart. Then run `sudo systemctl restart walle-voice`.

## 2. Try it

1. Run `sudo make voice-check`. It ends with `OK`.
2. Say "Hey walle, what time is it?" and keep talking without a pause, or wait up to four seconds after his name.
3. He shows that he listens, thinks and speaks. Say "Hey walle, stop" when he talks too long.

## Make him deaf

| How | What happens |
| --- | --- |
| Say "walle, mute" | his microphone closes within a second |
| Press the button | the same; press again and he hears again |
| `sudo walle-voice mute` in the box, or ask him in the chat | the same |
| Pull or switch off the camera cable | the surest way: no microphone, no camera. He says so once and hears again when it comes back |

> [!IMPORTANT]
> A muted walle cannot hear "unmute". Press the button, write to him in the chat, or run `sudo walle-voice unmute` in the box. He also stays muted after a restart.

## The button and the light

Without them, the screen shows whether he hears. With them you need no screen:

1. Connect a push button between a free GPIO pin and ground.
2. Connect an LED with a resistor of 330 ohm between another free GPIO pin and ground.
3. Write the pin numbers into the table `[panel]` of `/etc/walle/voice/voice.toml`, for example `chip = "gpiochip0"`, `button = 17`, `light = 27`.
4. Run `sudo systemctl restart walle-voice`.

The light burns as long as any program holds the microphone open. When the light fails, walle closes the microphone.

## Quiet hours

The table `[quiet]` sets when he is quiet. `mode = "soft"` makes him speak softly. `mode = "text"` keeps him silent and shows the answer on his screen; set `command = ["/usr/local/bin/walle-screen", "say"]` in the table `[screen]` for it.

## What happens to your voice

- Before "Hey walle" the box keeps at most two seconds of sound, in memory only. Nothing is stored and nothing is sent.
- After it, the question goes to the speech service in the same box and is thrown away when the text is there. If the text does not start with his name, he throws it away too.
- The text of your question goes to walle like a chat message. So the model that answers him reads it, and that can be a cloud model.
- walle does not know who speaks. Things only the owner may decide still need the owner's chat account.

## When something is wrong

| You see | Do this |
| --- | --- |
| He never reacts | `sudo make voice-check`, then `sudo walle-voice status` |
| `no sound card is named ...` | plug the camera in, or correct the name in the settings |
| He listens, but never answers | read `journalctl -u walle-voice -n 20`; the last line names the service that did not answer |
| `the gateway would send whisper-1 to a service outside` | your model gateway uses a cloud recogniser. Deploy `svc-ai-speech`. Only if you want your voice to leave the flat, set `cloud = true` in the table `[speech]` |
| He reacts to other words | nothing is sent to the agent then; tell the developers which words |
