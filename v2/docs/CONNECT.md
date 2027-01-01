# Connect an agent

**You may not need this page.** Live replies work as soon as a program is installed and signed in. Connecting is for sessions you open yourself, so they can use the hub and you can write to one by name.

**The short way:** press **Connect** under each agent on the screen. The same thing without the screen is `Connect agents.bat`, or `python v2 setup`. Settings files are copied to `<name>.lairiat-backup` first. **Disconnect**, or `python v2 setup --undo`, takes Lairiat's entries out again. `python v2 check` shows what is connected.

**The Claude app without the `claude` program:** Code sessions you open in the desktop app read the same settings, so **Connect** works for them. Live replies need the `claude` program.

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

Grok Build also loads the servers in Claude Code's list. Keep the name `lairiat`, so its own entry replaces Claude's. If Grok opens Claude's connection anyway, the hub refuses it. Grok also runs Claude Code's hooks, and Lairiat's stay silent there, so Grok never takes Claude's messages.

## Live replies

The hub opens one program for each agent and keeps it: `claude -p --input-format stream-json`, `agy --input-format stream-json` and `grok agent stdio`. The full commands are in `lairiat/live.py`. Your own servers, hooks and skills aren't loaded for Claude, because they slow every message. After 25 answers a fresh program takes over.

Claude and Grok load Lairiat's own tools before the first answer. If those don't start, Claude goes on without them after 5 seconds. If a program stays silent anyway, Lairiat opens it without them and says so on the Agents page.

**Copy details** holds the program's path and version, the kinds of its last lines, its last errors and the last test. Messages are left out, and so are your user folder, e-mail addresses and anything that looks like a key.

What a live agent may do:

- **Claude:** read files in its work folder, and use the hub. `--permission-mode dontAsk` refuses the rest.
- **Antigravity:** change files in its own empty work folder. Anything that needs approval is refused. To let it ask other agents, add `mcp(lairiat/*)` to `permissions.allow` in its settings.
- **Grok:** read files on this computer, and use the hub. The hub refuses everything else it asks for.

To change an agent, put only what differs in `config.json` in the data folder, then restart the hub:

```json
{"agents": {"claude": {"live": {"fast": ["--model", "sonnet", "--effort", "low"], "full": ["--model", "opus"], "cwd": "C:/dev/site"}}}}
```

`cwd` lets it read that project. Think before you widen what it may do: nobody is watching a live agent.

## The tools an agent gets

`hub_ask`, `hub_send`, `hub_search` and `hub_who` are for messages. `hub_memory` and `hub_memory_save` read and write shared notes, and `hub_files` and `hub_file_save` do the same for the shared folder. A session you open yourself also has `hub_wait`, `hub_reply`, `hub_claim`, `hub_cant`, `hub_name` and `hub_unread`.

## An agent of your own

Give it a program that the hub starts once for each request, then turn on "Wake when asked" on the Agents page. The program reads the request from standard input and prints one JSON object:

```json
{"agents": {"mine": {"label": "Mine", "wake": {"argv": ["my-agent", "--json"], "input": "stdin", "text_field": "result", "session_field": "session_id"}}}}
```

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
