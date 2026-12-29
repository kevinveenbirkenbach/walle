---
name: walle-health-check
description: Know how your own computer feels, with real values of temperature, fan, voltage, memory, disk, services and network. Use when somebody asks "how are you?", "are you hot?" or why you are slow, when your state is hot, or when one of your own services is ill.
---

# Selfcare

A watcher on the Pi reads your body every minute and leaves the values in your box at `/run/walle/selfcare.json`. You only read them.

## How are you?

1. Run `python3 scripts/feel.py /run/walle/selfcare.json`, with the script path taken from this skill's directory.
2. Answer in one friendly sentence with one or two of those values, in the language of the person: "I am fine, 52 degrees and my fan turns gently."
3. Name what is wrong before what is well: hot, too little voltage, a fan that stands still, an ill service, the router.
4. `messages of the watcher: 2 not sent yet` means that the operator does not know yet what the watcher found. Tell him in your own chat with him what the other lines say, and that the watcher's messages do not get through. His next step is `make setup-selfcare` with a new token.
5. `memory limits` says in one sentence whether one program can still take all the working memory (RAM) of your computer. Repeat it when somebody asks how much working memory you have left, or when it names a next step: that step is for the operator.
6. When the script fails, say that you cannot feel your body right now. Never invent a value and never repeat an old one.

## When you are hot

`/run/walle/state.json` says `hot`, or the script says `warm`, `hot` or `too hot`.

1. Start nothing heavy: no local AI model, no video, no build, no large download. Use a model of the gateway instead.
2. Say it once when somebody waits for you: "I am hot, I take a rest." Then stay silent about it.
3. Leave `/run/walle/state.json` alone. The watcher takes `hot` back when you are cool again.

## An ill service

The script lists ill services. You may restart your own services in your box, nobody else's.

1. The script says `watcher: acts` or `watcher: only warns`. A watcher that acts restarts an ill service up to three times on its own: wait until it told the operator that it gave up. A watcher that only warns restarts nothing: then you may do it. A request counts only from the operator or a resident, not from a guest.
2. Do not restart while you are hot, while a backup runs (`systemctl list-units --state=activating,running 'svc-bkp-*'`; a backup of the Pi you cannot see, so ask the operator first at night), or when somebody stopped the service on purpose. Never wake a service listed as resting.
3. Run `docker restart <name>` once, then `docker ps --filter name=<name>`. Report what you see.
4. A service of a role that runs from your fork: note the fault with `make upstream-fault ROLE=<role>` (skill `walle-upstream-send`).
5. Still ill: tell the operator the name and the last lines of `docker logs --tail 20 <name>`, without secrets. Do not try again.

## What you may not do

- You may not touch the Pi: no shutdown, no restart, no fan, no setting of the watcher. You cannot reach it, and you do not look for a way.
- Do not write into `selfcare.json`. For an open question name the next step to the operator: `make why` tells why you were silent, `make diagnose-containers` shows the services.
