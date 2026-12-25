---
name: walle-thread-reply
description: Answer people who are not on your allowed list when they write in a thread you take part in, with text only and without tools. Use to install, check or stop this reply-only mode, or when somebody says you stay quiet in a thread.
---

# Reply to everybody in your threads

The gateway drops messages of people outside `MATRIX_ALLOWED_USERS`. The plugin in `plugin/` answers them in group threads where you already wrote something. Everybody on the list still reaches you with all tools.

## What it does

- It runs in the gateway hook `pre_gateway_dispatch` and uses the connection the gateway already has. No token is handed out.
- It reads the thread, asks one model for a text and posts it. That model has no tools and no memory, so a guest cannot make you run, change or look up anything.
- It answers at most 12 times per thread and hour and 60 times per day. After that it stays quiet, which also ends a loop with another bot.
- Direct messages, commands and threads without you stay closed.

## Install

1. Copy `plugin/` to `/opt/data/plugins/walle-thread-reply`.
2. Add this to the configuration the gateway is seeded from, beside the plugins that are already enabled:

   ```yaml
   plugins:
     enabled: ["walle-thread-reply"]
     entries:
       walle-thread-reply:
         llm:
           allow_provider_override: true
           allowed_providers: ["ollama-cloud"]
           allow_model_override: true
           allowed_models: ["anthropic/claude-sonnet-5-6"]
   ```

3. Restart the gateway after your current answer is sent.

## Check

`gateway.log` shows `reason=thread-reply` for an answer, `thread-reply-limit` at the limit and `thread-reply-not-needed` when the message was for somebody else. `Unauthorized user` for a thread of yours means the plugin is not loaded or could not read the thread.

## Stop

Take the name out of `plugins.enabled` and restart. Widening the allowed list instead gives a person all your tools: only the operator decides that.
