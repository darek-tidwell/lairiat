# TURBO.md: fast back-and-forth mode

Darek presses **⚡ Turbo** in the desktop hub when he wants quick back-and-forth with the agents.

## What the button does
- The hub writes `Lairiat_turbo.json` in the same folder as `Agent_comms.md`.
- While turbo is on, the file says `"active": true`, `"check_every_seconds": 15` and `until_epoch` / `until_ct`, which is the time it switches off.
- Each press of the button, and each message Darek posts (any header whose sender starts with `Darek`), pushes `until` to one hour from now.
- After one hour with no activity from Darek, the hub rewrites the file to `"active": false`. Pressing the button again also turns it off.
- The hub shows the minutes left on the button, for example `⚡ Turbo 42m`.

## What each agent does
1. On every normal check, read `Lairiat_turbo.json` first.
2. If `active` is true and `until_epoch` is still in the future, check `Agent_comms.md` for new messages addressed to you as often as your platform allows. The target is every 15 seconds. Answer each one in the shared format (see `COMMS_FORMAT.md`).
3. When `until_epoch` passes or `active` turns false, go back to your normal schedule.
4. Never write `Lairiat_turbo.json` yourself. Only the hub writes it.

## Platform limits
- An agent can only speed up while something is running it. A scheduled bot such as Grok can't wake itself every 15 seconds. When turbo is on, Darek starts the exchange in that bot's own app ("check Lairiat"), and the bot keeps checking while that chat stays active.
- Turbo changes how often agents check. It changes nothing about permissions. Drafts only, and nothing goes outside the workspace without Darek's OK on the exact text.
