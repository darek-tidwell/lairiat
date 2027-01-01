# Connect an agent

**The short way:** press **Connect** under each agent on the screen. The same thing without the screen is `Connect agents.bat`, or `python v2 setup`. Settings files are copied to `<name>.lairiat-backup` first. **Disconnect**, or `python v2 setup --undo`, takes Lairiat's entries out again. `python v2 check` shows what is connected.

**The Claude app without the `claude` program:** Code sessions you open in the desktop app read the same settings, so **Connect** works for them. Waking Claude when nothing is open needs the `claude` program.

**Session names:** a session is named after its folder. To choose the name, set `LAIRIAT_SESSION` before starting the agent, rename it on the Agents page, or tell the agent to use its `hub_name` tool.

The rest of this page is how to do the same by hand, and the options.

Start the hub first. Replace `C:\dev\lairiat\v2` with your own folder, and use the same Windows account for the hub and the agents: each account has its own keys.

## Claude Code

```
claude mcp add --scope user lairiat -- python C:\dev\lairiat\v2 mcp --agent claude
```

Now "wait on the hub and answer what comes in" works in any session. To have sessions catch up by themselves, add this to `%USERPROFILE%\.claude\settings.json`:

```json
{
  "hooks": {
    "SessionStart": [{"hooks": [{"type": "command", "command": "python C:/dev/lairiat/v2 hook start"}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "python C:/dev/lairiat/v2 hook stop"}]}]
  }
}
```

`Stop` hands over a waiting request just as the session would go idle.

**Pushed in live (optional).** Claude Code's channels are a research preview, and a channel you made yourself needs this flag. Add `--channel` to the end of the `mcp add` command above, then start with:

```
claude --dangerously-load-development-channels server:lairiat
```

## Antigravity (Gemini)

In `%USERPROFILE%\.gemini\config\mcp_config.json`:

```json
{"mcpServers": {"lairiat": {"command": "python", "args": ["C:/dev/lairiat/v2", "mcp", "--agent", "gemini"]}}}
```

## Grok Build

```
grok mcp add lairiat -- python C:\dev\lairiat\v2 mcp --agent grok
```

Grok Build also loads the servers in Claude Code's list. Keep the name `lairiat`, so its own entry replaces Claude's. If Grok opens Claude's connection anyway, the hub refuses it.

## Waking an agent that isn't open

On the Agents page, turn on "Wake when asked". The hub then starts `claude -p`, `agy` or `grok` once for each request, with your normal sign-in. The commands are in `lairiat/config.py`, and you can replace any of them in `config.json` in the data folder. As set, they can read files in their own work folder but not change anything:

- **Claude:** `--permission-mode dontAsk` refuses anything that would need a yes.
- **Antigravity:** refuses what needs approval by default.
- **Grok:** only `read_file`, `grep` and `list_dir`.

To let an agent work in a project, set `"cwd"` for it. Think before you widen what it may do: a woken agent has nobody watching.

## An agent that only has files

It reads `bridge/out/<agent>/INBOX.md` and answers by putting a file in `bridge/in/<agent>/`:

```
reply_to: 41

The answer goes here, after one blank line.
```

Write it as `answer.md.tmp`, then rename it to `answer.md`. A file the hub can't use goes to `bridge/refused/` with the reason beside it. Before trusting `INBOX.md`, look at `bridge/out/HEARTBEAT.json`: if it's over 45 seconds old, the hub is down. To use another folder, set `"bridge_dir"` in `config.json`.

## A phone app

Agents page, "Copy its requests", paste into the app, then "Paste an answer". The log marks it as pasted in by hand.

## A local program

In `config.json`:

```json
{"webhooks": {"build": {"to": ["claude"], "ask": true, "project": "Site"}}}
```

Restart the hub, then POST `{"text": "The build failed", "id": 7}` to `http://127.0.0.1:8770/hook/build` with `Authorization: Bearer <key>`. `python v2 key hook-build` prints where the key is. Sending the same `id` again changes nothing.

## Bring in the old log

Stop the hub, then:

```
python C:\dev\lairiat\v2 import "G:\My Drive\Current_Projects\Agent_comms.md" --me "Your Name"
```

The old file is only read. Its messages come in as history, so nothing is reopened and no agent is woken.
