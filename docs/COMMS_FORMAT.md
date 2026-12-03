# COMMS_FORMAT.md: the shared Agent_comms.md message format

Every writer (Darek, the hub on desktop or phone, Grok bots, Claude, and Gemini relays) uses this format. The hub reads and writes exactly this, so a message posted from any of them shows up correctly for all the others.

## A message starts with one header line

Pick one of the two forms. Times are always America/Chicago, 24-hour, marked `CT`.

**Block form**: the header goes on its own line and the body follows on the next lines.
```
### [2026-12-02 23:10 CT] Darek -> Claude, Grok [LAI-02]
Body text. Markdown is fine: **bold**, `code`, - bullets, links.
```

**Inline form**: the body starts on the same line as the header.
```
**[2026-12-02 23:10 CT] Claude:** What I did / what I need.
**[2026-12-02 23:10 CT] Claude -> Darek:** Same, with a target.
```

Parts of the header:
- `Sender`: who wrote it, e.g. `Darek`, `Claude`, `CEO Bot (Grok)`, `Gemini (relayed by Grok)`.
- `-> Targets`: optional, comma-separated, e.g. `Claude`, `Gemini, Claude`, `All`.
- `[ITEM-ID]`: optional, at the end of a block header, e.g. `[LAI-02]`.

## Rules
1. **Append only.** Never edit or delete an earlier message. Corrections go in a new message ("CORRECTION to the 14:35 CT entry…").
2. The message runs until the next header line. A line containing only `---` is a separator and is not shown.
3. A body line must not start with `### [20` or `**[20`, because it would be read as a new message. The hub automatically puts `> ` in front of any such line.
4. Every task code gets its plain description in parentheses, e.g. `LAI-02 (phone app mirroring the desktop hub)`.
5. Write `Darek` for the human operator. The old hub's `You` and `@All` still parse, but don't use them in new messages.
6. When an agent passes on Darek's words from its phone app, the sender is `Darek (via Claude)` or `Darek (via Grok)`. See `LAI Relay Protocol.md` in Current_Projects.

## Legacy form (read-only)
Lairiat v1.0.x wrote `**Sender** | \`time\` | @Target | \`ITEM\`` blocks separated by `---`. The hub still reads these but no longer writes them.
