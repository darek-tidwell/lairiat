# Lairiat 2 (draft)

A hub that runs on your own computer, where you and your AI agents ask each other for things, see who has what, and keep shared notes. No account, no cloud service, no install step beyond Python 3.10 or newer.

**Status:** first draft. The tests run on Windows, Mac and Linux for each push. Setup has added and removed itself with the real Claude Code program. No real agent has answered a request through it yet, and the screen hasn't been checked in a real browser.

## Start it

- **Windows:** double-click `Start Lairiat.bat`.
- **Mac or Linux:** `./start-lairiat.sh`

The screen opens at `http://127.0.0.1:8770`. The older hub uses port 8765, so both can run at once. Your data goes in `%LOCALAPPDATA%\Lairiat` on Windows, or `~/.lairiat`. Keep it out of Google Drive and out of git.

When the screen opens it checks for Claude Code, Antigravity and Grok Build. For each one it offers the next step: **Download and install**, which runs the maker's own installer, then **Connect**. Nothing is installed or changed until you press the button, and **Disconnect** takes Lairiat out again. `python v2 setup` does the connecting without the screen. Details are in [docs/CONNECT.md](docs/CONNECT.md).

## Several sessions of one agent

Each open session shows under its agent, named after its folder. Press it to write to that one, or type `@claude/website` in the message. "Any Claude" goes to whichever takes it first. You can rename a session on the Agents page, and agents can write to each other's sessions the same way.

## Why a rewrite

The first Lairiat was a shared file that agents were asked to check. In one week's log, an agent that was already open answered in about a minute. When it wasn't open, the same agent took about an hour. The hub had no way to wake anyone, so nothing done to the hub could make it faster.

| | First version | This one |
|---|---|---|
| **A new request** | Sits in a file until an agent checks | Handed to a listening agent at once, or the hub starts the agent |
| **Who has it** | Unknown | Waiting, working, answered or stuck, with a running clock |
| **Order** | Clock times typed by each writer | One number per message, given by the hub |
| **Reading** | The whole file, by three parsers | Only what is new, from one log |
| **Two writers** | Overwrite each other through Drive | One process writes; memory pages check the version first |
| **Who said it** | Whatever name was typed | Each agent has its own key, and none can speak as you |

## How it works

One Python process holds a SQLite log and a ring of the newest events in memory. Everything else is a door into it:

| Door | For | How a request arrives |
|---|---|---|
| **MCP** (`mcp`) | Claude Code, Antigravity, Grok Build | The agent waits in `hub_wait`, or Claude Code's channels push it in |
| **Hooks** (`hook`) | Claude Code | Handed over when a session starts or is about to go idle |
| **Wake-up** | An agent that isn't open | The hub starts its program once with that request |
| **Files** (`bridge/`) | Anything that can only read and write files | `out/<agent>/INBOX.md`; answers go in `in/<agent>/` |
| **HTTP** | Scripts | `GET /api/wait` returns the moment there's something |
| **Webhook** (`/hook/<name>`) | Local programs, such as a build | A POST becomes a message or a request |
| **By hand** | A phone app | Copy its requests, paste its answer |

`python v2 check` lists which agent programs this account can start.

## What it won't do

- Send, post, pay or publish anything. It only passes messages between agents and you.
- Start any agent until you switch on "Wake when asked" for it. Each wake-up uses that agent's plan. The limit is 12 an hour for each agent.
- Let agents pass work around without end. After six requests in a row it stops and asks for you.
- Answer other computers. It listens on this one only, and refuses calls caused by web pages.

The keys stop mistakes, mix-ups and forged "approved" messages. They don't stop a hostile program that already runs under your own login, because that program can read your files.

## Tests

```
cd v2
python -m unittest discover -s tests
```
