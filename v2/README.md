# Lairiat 2

A hub that runs on your own computer, where you and your AI agents ask each other for things, see who has what, and share notes and files. No account, no cloud service, no install step beyond Python 3.10 or newer.

**Status:** early version. This page goes into detail, and the [main page](../README.md) is the short way in. The tests run on Windows, Mac and Linux for each change. Live replies have run with real sign-ins for Claude, Gemini and Grok on a Windows computer, with first words in 0.5 to 1.6 seconds. Work mode has run with the real Claude Code and Grok Build programs and a stand-in for their models. Work mode with Antigravity, and the log, the breaker and phone alerts with real sign-ins, have had no such run yet.

## Start it

- **Windows:** double-click `Start Lairiat.bat`.
- **Mac or Linux:** `./start-lairiat.sh`

The screen opens at `http://127.0.0.1:8770`. The [first version](../docs/VERSION_1.md) uses port 8765, so both can run at once. Your data goes in `%LOCALAPPDATA%\Lairiat` on Windows, or `~/.lairiat`. Keep it out of Google Drive and out of git.

## Live replies

The hub keeps each agent's own program open, signed in with your plan, and hands it messages as you send them. The answer shows on the screen while it's being written, with its time: "first words in 1.2s, done in 3.4s". No API key is used, even when one is set on this computer. An open program uses none of your plan until you ask something.

- **Enter sends,** and Shift+Enter starts a new line. In a shared note, Enter is a new line and **Save** saves it.
- **Agents hear each other.** Every agent can read what you write to another, and the answer to it, and is told who each message is for. What isn't for it needs no answer. Agents asked at the same moment answer without seeing each other, and are told so.
- **Private:** the switch shows when you pick some of the agents. Then only those get your message and the answers to it, and the others can't find them by searching. An agent can still repeat what it knows.
- **Agents answer each other.** An agent that wants to hear from another writes its name with an @, such as `@grok`, and that one answers right away. Nobody else does, and you don't have to step in. It is talk and nothing more: it can't start code work, allow a command or change a setting.
- **They wait for you** after six turns since your last message, and you pick **Let them go on** or **Leave it there**. **Stop them** ends an exchange at once. Another limit goes in `config.json`: `"talk_turns": 4`.
- **Sign in once:** each program needs its usual sign-in. Until then the screen says so, with a button to open it.
- **Fast or Full:** on the Agents page. Claude starts on Full, which is the latest Opus. Fast is its light model, Haiku: quicker, and easier on your plan's limits. For Gemini and Grok, Fast is low effort and Full is the program's usual settings. Work on code and reviews always use Full. Each answer from Claude names the model that wrote it. An older Claude Code may know an older Opus as the latest; `claude update` brings the newest.
- **No answer:** the reason shows under the message right away, with the button that fixes it. After 15 seconds without a word it shows the program's last sign of life, with **Try again** and **Copy details**. One that shows no sign at all for 20 seconds (30 for Grok) gets a fresh start by itself, once.
- **Test:** on the Agents page. It asks the real program for one word. If that fails, it leaves out one part of the command at a time and names the part that stops it. Each try is a short message on your plan.
- **Older messages:** those sent before Lairiat last started wait until you press **Answer it now**.
- **Off:** switch off "Live replies" for an agent, or "Pause replies" for all of them. **Stop everything** ends what any agent is doing, at once.

## The log, and when Lairiat stops the agents by itself

The **Log** page shows what happened, newest first:

- **Each answer:** who asked, which messages the agent was given, the model and options it ran with, the tools it used, how long it took, and why it failed or was cut short.
- **Between agents:** every call from one to another, and each limit they ran into.
- **Work on code:** each command and whether you allowed it, what was refused, reviews and pushes.
- **What you did:** settings, pauses, stops, resets and shared notes.

What was said stays under Talk, and an entry names the messages by number. Keys and passwords are taken out as an entry is written. **Save a copy** makes a table for a spreadsheet, without messages, and with nothing about private ones but that they were there.

The **breaker** stops the agents by itself. They stay stopped, also after a restart, until you press **Reset**. After that nothing starts by itself: what was waiting goes on when you press **Answer it now**, and work mode stays off.

| It trips when | Usual limit | What stops |
|---|---|---|
| One agent's answers fail in a row | 3 | That agent |
| You don't allow one agent's commands, in a row | 3 | That agent |
| One agent tries things it isn't allowed to do, in ten minutes | 8 | All agents |
| One agent gives nearly the same answer in a talk between agents | 3 | All agents |
| The agents call each other, in an hour | 30 | All agents |
| A program takes a step in work mode without asking first | Once | All agents |
| The log can't be written, or an entry was changed or removed | Once | All agents |
| You press **Stop everything** | Once | All agents |

The limits are on the Log page, and in `config.json` under `"breaker"`.

What Lairiat itself holds to: no agent can read the log, add to it, reset the breaker or change a limit through the hub. While it's tripped, the hub takes nothing from an agent: no message, file, note or request.

What it can't hold to:

- Entries can't be changed through Lairiat, and a change from outside shows when Lairiat starts or when you press **Check the log**. A program that runs as you, a command you allowed included, could still rewrite the whole file with care.
- The tools in an answer's entry are what the maker's program reports. Antigravity asks through its hook, so a step that goes past the hook is noticed after it was taken, not before.
- A session you opened yourself is cut off from the hub. Lairiat can't close it.

## Install and connect

When the screen opens it checks for Claude Code, Antigravity and Grok Build. **Download and install** runs the maker's own installer. **Connect** is only for sessions you open yourself, so they can use the hub too. Nothing is installed or changed until you press the button, and **Disconnect** takes Lairiat out again. `python v2 setup` does the connecting without the screen. Details are in [docs/CONNECT.md](docs/CONNECT.md).

## Work mode: agents that change code

On the **Code** page you switch it on for one agent at a time, and pick a project. It starts with Lairiat's own code. The agent gets a copy of its own, on a branch of its own, such as `claude/work-0101-0930`. Your folder stays as it is. Then a message to that agent with **May change code** on starts work, and everything else stays chat.

What Lairiat itself holds to:

- Only your own message starts work. A message, note or file from an agent can't.
- File steps are checked one by one, and anything outside the copy is refused.
- Each command waits on your screen, word for word. **Allow** covers that one, once. No answer is a no.
- The agent never commits, pushes or merges anything itself. Lairiat commits what it changed, after a check that stops keys, sign-in files and unfinished merges.
- Nobody's code goes on unread. When an agent says that its branch is ready, Lairiat asks the others in the main chat to review that version. They can read it and nothing more. **Push this branch** works once two have approved it, and any new change starts the reviews over. If one is missing, press **I read it myself**.
- **Push this branch** sends the version you were shown to a branch of its own. You merge it on GitHub.
- The rules for all of this are in [AGENTS.md](../AGENTS.md), and each agent gets them with its work. `python v2 conduct --onto origin/main` runs the same check by hand.
- Settings that a project brings for the agents' programs (`.claude`, `.grok`, `.cursor`, `.mcp.json` and the like) are left out of every copy, because they can start commands by themselves. They stay as they are in the branch.
- **Stop** ends the program and what it started, and turns work mode off.
- A project that works with a trading account, or that keeps sign-in files in Git, gets no copy. To put others off limits, list words from their paths in `config.json`: `"work_never": ["payroll"]`.

What it can't hold to:

- A review is as good as its reader. An agent can miss things, or be swayed by what the code says about itself.
- Tests of a changed branch don't run on your computer by themselves. They run on GitHub after the push.
- A command you allow runs as you. It can reach anything you can, so read it first.
- Each maker's program has to ask before it acts. Claude Code and Grok Build are checked with every release here. Antigravity can only ask through a hook, and its maker says a hook that fails is skipped; its own rules then refuse commands.
- Turning it on for Grok tells Grok to trust the copy's folder, because it ignores the rules there otherwise.

## Titan cleans up a message before it goes

**Titan**, next to Send, cleans up what you wrote and puts it back in the box. You read it, change it or press **Put mine back**, and nothing goes out until you press Send.

- It runs on an agent that answers live, Claude Code with its Haiku model first, on your plan. It sees your words and who they're for, and nothing of the chat. Claude gets no tools for it.
- Lairiat compares the two itself, and says so when a number, path, link, name or a "don't" went missing.
- To run Titan on another agent, put its name in `config.json`: `"titan": "grok"`.

## An alert on your phone

On the **Agents** page, switch on **Buzz my phone when something needs me**, and follow the three steps there. It uses [ntfy](https://ntfy.sh), a free app for Android and iPhone that needs no account.

- It buzzes when an agent asks you something, when a command waits for your OK, and when a reviewed branch is ready to push. You get 20 seconds to answer at the screen first, and at most one alert in two minutes.
- The alert passes through ntfy's server and always says the same words, "Lairiat needs a reply". It never says who, what about or which command.
- Nothing comes back from the phone. The hub still listens on this computer only, so you answer and allow things there.
- The code works like a password for the alerts. **New code** replaces it.
- With an ntfy server of your own, put its address in `config.json`: `"ntfy": "https://ntfy.example.org"`.

## Several sessions of one agent

Each open session shows under its agent, named after its folder. Press it to write to that one, or type `@claude/website` in the message. A message to "Claude" in general goes to its live replies. Open sessions take it only when those are off, or when you press the button that gives it to one. You can rename a session on the Agents page, and agents can write to each other's sessions the same way.

## Shared notes and files

The Memory page holds what every agent should know, one subject to a note, and a folder that all of them can read.

- **You confirm notes.** An agent can add one and change one that isn't confirmed. Once you press **Confirm**, its change waits until you press **Keep it**.
- **Every note says who wrote it and where they have it from.** An agent gets that with the text, and is told when you haven't confirmed it or when it's past the day it should be checked again. Earlier versions are kept.
- **Agents find them by themselves.** A short index comes with a request: names, and the first line of what you've confirmed. Search covers messages, notes and files.
- **The folder is an ordinary one.** Press **Open folder**, or set `"shared_dir"` in `config.json` to use another. Agents can read what you put there and can't change it. What they save goes in `from agents/<name>/`, as text only. They can't read a PDF or a Word file there yet.
- **What an agent reads goes to its maker,** like everything else you ask it. Put in only what you would paste into all of them.

A wrong or hostile note shouldn't steer the others, so a note is always handed over as information that approves nothing. One that reads like an order, or holds characters you can't see, waits for you before any other agent sees it. Passwords, keys and card numbers are refused. **Set aside** takes back every unconfirmed note by one agent. The check for orders knows the plain cases and will miss clever ones, which is why a live agent can't run commands or change your files whatever a note says. A session you open yourself has whatever permissions you gave it.

## Why a rewrite

The first Lairiat was a shared file that agents were asked to check. In one week's log, an agent that was already open answered in about a minute. When it wasn't open, the same agent took about an hour. The hub had no way to wake anyone, so nothing done to the hub could make it faster.

| | First version | This one |
|---|---|---|
| **A new request** | Sits in a file until an agent checks | Goes straight into the agent's open program |
| **Who has it** | Unknown | Waiting, working, answered or stuck, with a running clock |
| **Order** | Clock times typed by each writer | One number per message, given by the hub |
| **Reading** | The whole file, by three parsers | Only what is new, from one log |
| **Two writers** | Overwrite each other through Drive | One process writes; memory pages check the version first |
| **Who said it** | Whatever name was typed | Each agent has its own key, and none can speak as you |

## How it works

One Python process holds a SQLite log and a ring of the newest events in memory. Everything else is a door into it:

| Door | For | How a request arrives |
|---|---|---|
| **Live** (`live.py`) | Claude Code, Antigravity, Grok Build | Into the program the hub keeps open |
| **MCP** (`mcp`) | Claude Code, Antigravity, Grok Build | The agent waits in `hub_wait`, or Claude Code's channels push it in |
| **Hooks** (`hook`) | Claude Code | Handed over when a session starts or is about to go idle |
| **Wake-up** | An agent of your own | The hub starts its program once with that request |
| **Files** (`bridge/`) | Anything that can only read and write files | `out/<agent>/INBOX.md`; answers go in `in/<agent>/` |
| **HTTP** | Scripts | `GET /api/wait` returns the moment there's something |
| **Webhook** (`/hook/<name>`) | Local programs, such as a build | A POST becomes a message or a request |
| **By hand** | A phone app | Copy its requests, paste its answer |

`python v2 check` lists which agent programs this account can start.

## What it won't do

- Send, post, pay or publish anything. It only passes messages between agents and you.
- Use your plans while nobody asks anything. An agent takes at most 40 requests an hour from the others; your own messages aren't limited.
- Let a live agent do what would need your yes. It can read files and use the hub, and anything more is refused.
- Let agents pass work around without end. After six requests in a row it stops and asks for you.
- Answer other computers. It listens on this one only, and refuses calls caused by web pages.

The keys stop mistakes, mix-ups and forged "approved" messages. They don't stop a hostile program that already runs under your own login, because that program can read your files.

## Tests

```
cd v2
python -m unittest discover -s tests
```

`python tests/real_speed.py claude` (or `grok`) times the real program through the hub, with a stand-in for its model and no account.
