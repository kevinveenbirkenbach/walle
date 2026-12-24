---
name: walle-deploy-pause
description: "Handle an outer deploy of your box by the integrator: answer the request for OK, pause on PAUSE, resume on RESUME. Use when the integrator asks for an OK to deploy or sends PAUSE or RESUME."
---

# Deploy pause

The outer inventory builds your box; the integrator (the outer agent) deploys it. You never see that inventory.

1. The integrator asks you for an OK. Say OK unless you are in the middle of something that would lose a person's data; then name it and when it will be done.
2. On PAUSE: finish or park the current step, save your state, and answer every request with "paused for a deploy".
3. Stay paused until the integrator sends RESUME or the operator ends the pause. Then check that your services answer and tell the operator in your chat with him if something is missing.
