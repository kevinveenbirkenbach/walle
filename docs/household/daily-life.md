# Daily life with walle

What walle does for you at home every day, and how to set it up once.

## What you can say

Two things work by voice, as soon as walle has his voice: `systemctl is-active walle-voice` in his box then prints `active`. Until then write to him in the chat. Each has a fixed sentence:

| You say in the room | walle does |
| --- | --- |
| "Hey walle, Privatmodus" or "Hey walle, privacy mode" | switches guest mode on: he stops hearing, seeing, recognising and remembering |
| "Hey walle, Milch auf die Einkaufsliste" or "Hey walle, put milk on the shopping list" | notes milk for the shopping list and repeats what he understood |

Anybody in the room may say them, a guest too. By voice he takes at most five things in ten minutes. He answers "Notiert für die Einkaufsliste: Milch." When the cloud is away, he says the same: the thing waits in his box and gets there later.

Everything else you write to walle in the chat, and the chat takes these two as well:

| You write | walle does |
| --- | --- |
| "What is on today?" | tells the day in at most 90 words: what comes next, umbrella, bins, birthdays |
| "Two milk" | writes it on the shared shopping list and says "Two milk noted" |
| "No, not that" | takes the last change back |
| "What do we need?" | reads the list in the order of the shop |
| "Film night!" | asks for a vote, starts the film, turns the lights down |
| "Guests are coming" | stops hearing, seeing, recognising and remembering |

Aloud walle uses the shared calendars only. What stands in your own calendar goes straight to your own chat, as a small file; walle's model never reads it. An entry you mark as private in a shared calendar is left out.

Anybody may switch guest mode on, a guest too. "walle, mute" (once he has his voice) and the mute button (once it is built) do less: walle hears and sees nothing until somebody presses the button again or a resident writes it to him in their own chat. Until then the surest way is to pull his plug.

Only a resident ends guest mode, and only in the chat: walle sends a small file with a code to your own chat, you write the code back, and he hears and sees again.

## Set it up

You need a Nextcloud with the apps Calendar, Tasks and Contacts, and an own account for walle there.

1. Share the shopping list with walle's account and allow it to edit. Share the calendars for the household, the birthdays and the bins without edit rights.
2. Sign in as walle and make an app password under Settings, Security.
3. Is guest mode on? Let a resident end it first, otherwise camera and microphone stay closed until the box restarts. Then run the installer in the box of walle. Do the same after every update of the skills; it keeps your settings.

   ```sh
   sudo bash /var/lib/docker/volumes/hermes_hermes_data/_data/skills/charter/home/daily-life/install.sh /
   ```

4. Fill in the three files it names. Every line there says what belongs into it.

| File | What it holds |
| --- | --- |
| `/etc/walle/daily-life.env` | address of the Nextcloud, name of walle's account, app password |
| `/etc/walle/daily-life.toml` | time zone, list, calendars, coarse place for the weather, chat of the household, one section per person |
| `/etc/walle/walle-guest.toml` | device files, services to stop, memory folders, chat of the household, one line per resident |

The weather comes from [Open-Meteo](https://open-meteo.com/), its data stand under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The address in the file is free for a private home only; a business needs [a subscription](https://open-meteo.com/en/terms).

The two spoken sentences need the voice of walle as well. The installer prepares his box for them. The words are settings of the voice: change them in the table `[orders]` of its `voice.toml`.

Three settings decide who reads what:

- The chat of the household and the own chats: take rooms on a Matrix server that runs in your home. walle writes titles and names out of a calendar into no other kind of chat, because the servers of Telegram and others stand somewhere else. He cannot see where a Matrix server stands, so check that yourself. With another chat the shopping list, the times and the weather still work.
- `titles_for_model`: does every model that can answer for walle run in the box? Then `"yes"`, and he says the titles aloud. If one of them runs somewhere else, also one that only steps in, set `"no"`: he tells the times aloud and writes the titles into the chat of the household.
- The own chat of a person is a room with nobody in it but that person and walle. In Matrix its id starts with `!`, not with `@`.

A list or a calendar is named by the last part of its address. A shared one ends with the owner: the list `shopping` of the account `flat` is `shopping_shared_by_flat`. Birthdays that Nextcloud makes from walle's own contacts are called `contact_birthdays`.

Does your Nextcloud use a certificate of your own? Copy it to `/usr/local/share/ca-certificates/<name>.crt` in the box and run `sudo update-ca-certificates`. The check of the certificate cannot be switched off.

The morning round comes on its own only when you ask for it: write "tell us the day every morning at half past seven" in the chat. "Stop the morning round" ends it.

## Guest mode for other services

Two rules hold for everything that runs in the box:

- `/run/walle/mute` exists: no microphone, no camera, no recognition, no new memory. The file holds the name of the service that made it, and only that service removes it.
- `/run/walle/state.json` says `guest` or the mute file exists: do not write another state.

A service that uses microphone or camera or recognises people and does not follow the first rule belongs into `units`. `walle-guest on` stops it and keeps it down. If the mute button is still pressed when guest mode ends, it starts when the button is released. Leave the voice of walle out: it follows the rule by itself.

While guest mode is on, the device files of microphone and camera have no rights. That holds also for the camera as a raw USB device and for a camera somebody plugs in later. The service `walle-guest` sees to that, also over a restart, and even when `walle-guest.toml` breaks meanwhile.

Another service may close device files too, as long as the mute file is there or the state is `guest`. Then it has to open them again itself. When guest mode ends, walle waits up to five seconds for that and names every device that stays closed.

From your computer, `make guest-status` shows whether a process still holds microphone or camera.

## When something is wrong

| You see | Do this |
| --- | --- |
| "The setting ... is missing" or "still holds its placeholder" | fill in that line of the file it names |
| "... waits here and is sent later" | nothing; the cloud was away and the entry is sent with the next command |
| "The cloud refuses the login of walle" | make a new app password and write it into `daily-life.env`; after wrong tries Nextcloud blocks him for up to half an hour |
| "The cloud does not take ..." | the entry waits and is tried again with every command; say "undo" and then the same in other words |
| "Look at the list: nobody can tell whether this arrived" | the answer of the cloud got lost and a phone changed or deleted the entry meanwhile; correct the list if it is wrong |
| "... `/proc/<number>/root/dev/...` can still be opened" | a container has its own copy of that camera or microphone; guest mode closes it within a second. If the sentence stays, run `sudo walle-guest status` as root and look at that process |
| "Guest mode is on, but not tight" | stop what it names; a service goes into `units`, a memory folder must be a real folder and no link |
| "nobody watches for a new device" | `sudo systemctl status walle-guest` says why; run the installer again |
| "... so the settings from the start of guest mode count" | correct what it names in `walle-guest.toml`, then run `sudo walle-guest on` once more |
| "That resident has a code already" | use the code in that chat, or wait as long as it says; after wrong codes the wait gets longer, up to an hour. Another resident can end guest mode at once |
| "... stays closed until the box restarts" | no service opens that camera or microphone again; restart the box |
| You said "Hey walle, Privatmodus", guest mode has ended, and he still does not hear | guest mode came on only after more than 20 seconds, so he had muted himself to be safe. Press the mute button once; as long as there is none, run `sudo walle-voice unmute` in his box |
| He says "Das ging nicht. Schreib es mir bitte in den Chat." about a thing | he took five things in ten minutes already, or the name is longer than 80 letters. Write it in the chat |
| He says that he is not sure about a thing | look at the list before you say it again; the thing may still get there |
| Both spoken sentences fail, but the chat works | `systemctl is-active walle-voice` does not print `active`: his voice is not there or does not run, so use the chat. It does: `sudo systemctl status walle-orders.socket` says whether his box takes them; run the installer again |
| "Hey walle, Privatmodus" fails, but guest mode from the chat works | you keep a memory folder in a place the installer does not know. Type `sudo systemctl edit walle-orders@.service` and write two lines: `[Service]` and `ReadWritePaths=<that folder>`. The same helps the shopping list when you moved `state_dir` |
| "Names in a calendar go only to a room on your own Matrix server" | give walle such a room and write it into `daily-life.toml` as `household` or as `chat` of that person |
| "The chat of walle hangs ..." | look into the chat before you ask again; the message may have arrived |
| "The chat of walle ..." | `sudo docker exec -i --user hermes hermes hermes send --to '<chat>'` with a word on its input shows what is wrong |

What was decided and why: [Requirement 008](../requirements/008-daily-life.md).
