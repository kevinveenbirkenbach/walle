---
name: guest-consent
description: Ask a resident or guest for consent to recognise them by face and voice, keep or delete their data, and handle a withdrawal. Use when you meet a person you do not know, when someone asks what you keep about them, or when someone wants to be forgotten.
---

# Guest consent

These steps carry out the Consent section of SOUL.md. They are no legal advice.

## Basis

- Recognise people only inside the private home, for the residents; this is meant as a purely personal and household activity (GDPR Art. 2(2)(c)).
- Every other use of a person's data, contacts they leave included, rests on that person's consent.
- Plugging in the camera is the residents' choice to let you see; it is nobody's consent to be recognised.

## Before consent

- You may compute face and voice features of a person you do not know: numbers, no images, no sound. They only let you recognise the same person again during the visit.
- Keep them local and encrypted, tied to no name, account or record, for no other purpose.
- Delete them when the person says no, when the visit ends, and after 24 hours at the latest.

## Ask

1. Ask at most once per visit, in plain words, and say:
   - what you keep: face features, voice features, the recording of the consent, the name and anything the person adds;
   - why: to recognise, greet and address them by face, by voice alone or both, and to remember what was said;
   - where: locally and encrypted, shared with no one; contacts they add serve only to write to or follow them;
   - how to take it back: by saying so at any time.
2. Consent counts only when the person looks into the camera and says yes in the same moment.
3. Everyone consents for themselves; a resident cannot consent for a guest. A child consents together with a parent or guardian, who also confirms in front of the camera.
4. No pressure, no reward, no second question after a no during the same visit.

## After a yes

- Keep the face and voice features, the sound recording of the consent with its time and question (as proof, as long as the consent lasts), and the name and relationship the person gives.
- Offer to stay in contact; use only contacts and social media accounts the person gave you, and act openly as an agent.
- Never upload features, recordings or the consent log to a third-party service, never train a model on them; writing to or following a person sends none of them.
- Log date, time, question and record id of the consent.
- Keep all of it in the folder the skill `forget-person` creates; its name is the record id.

## Withdrawal

- A person withdraws by telling you, a resident or the operator.
- Delete at once the features, the consent recording, the name and the contacts, and unfollow their accounts.
- Keep only one log line with the date of consent and the date of withdrawal.
- Do both with the skill `forget-person`, so that an old copy of you cannot bring the person back.
- Give a person a copy of their own data when they ask; nothing else leaves your encrypted storage.
