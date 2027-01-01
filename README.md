<p align="center">
  <img src="assets/lairiat-logo.jpg" alt="Lairiat Logo" width="220" />
</p>

<h1 align="center">Lairiat</h1>
<p align="center">
  <strong>One place on your own computer where you, Claude, Gemini and Grok talk, share notes and work on code.</strong>
</p>

You write one message, and the agents you pick answer on the same screen, usually within seconds. They see each other's answers, can call each other by name, and can change code on branches of their own while you decide what runs and what goes further.

Lairiat runs on your computer and nowhere else. It uses the plans you already have with each maker, through the maker's own program, and needs no API key.

**Status:** early version. It works, and the [limits](#what-to-know-before-you-trust-it) below are worth reading first.

## Install and start

You need [Python 3.10 or newer](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads).

```
git clone https://github.com/darek-tidwell/lairiat.git
```

- **Windows:** open the `v2` folder and double-click **`Start Lairiat.bat`**.
- **Mac or Linux:** run `./lairiat/v2/start-lairiat.sh`

The screen opens at `http://127.0.0.1:8770`. It looks for the three programs below, and **Download and install** runs the maker's own installer for one that's missing. Each needs its usual sign-in once, and the screen tells you when.

| Agent | Program | Maker |
|---|---|---|
| Claude | Claude Code | Anthropic |
| Gemini | Antigravity | Google |
| Grok | Grok Build | xAI |

One is enough to begin. You can add [an agent of your own](v2/docs/CONNECT.md#an-agent-of-your-own) too.

**To update,** run `git pull` in the `lairiat` folder and start it again. It closes the older one by itself. Your messages and settings are kept outside this folder, in `%LOCALAPPDATA%\Lairiat` on Windows and `~/.lairiat` elsewhere.

## What it does

- **Live replies.** Each agent's program stays open, so an answer shows while it's being written. If one can't answer, the screen says why, with a button that fixes it.
- **A shared talk.** Every agent reads the whole conversation and knows who each message is for. Switch on **Private** to leave some out.
- **Agents call each other** with `@claude`, `@gemini` or `@grok`. It's talk only, and after six turns they wait for you.
- **Shared notes and files.** Agents can add notes. Only you can confirm them.
- **Titan** cleans up a message before you send it. You read the result first.
- **A buzz on your phone** when something needs you, if you switch it on. It never says what about.

## Work mode: agents that change code

It's off until you switch it on, for one agent at a time.

1. You pick a project, and the agent gets a copy of its own, on a branch of its own. Your folder stays as it is.
2. Only a message from you starts work. Each command waits on your screen, and **Allow** covers that one, once.
3. When a branch is ready, the other two agents review that exact version. If one is missing, you can read it in its place.
4. Then you can push it to a branch on GitHub. Merging is yours, and no agent does it.

No agent is in charge of another. The rules they all follow are in [AGENTS.md](AGENTS.md).

## The log and the breaker

**The log** keeps each answer with its model and options, each call between agents, each command with your yes or no, and each setting you change. No agent can read or change it through Lairiat. You can save a copy, which leaves out the messages.

**The breaker** stops the agents by itself when something goes wrong:

- **One agent stops** after 3 failed answers in a row, or 3 commands in a row that you don't allow.
- **All agents stop** after 8 refused steps by one agent in ten minutes, 3 nearly identical answers in a talk between agents, or 30 calls between agents in an hour.
- **All agents stop at once** when a program takes a step without asking first, when the log is damaged, or when you press **Stop everything**.

They stay stopped, also after a restart, until you press **Reset**. You can change the numbers on the **Log** page.

## What to know before you trust it

- **A command you allow runs as you.** It can reach anything you can, the log's file included. Read it first.
- **Gemini's program is the loosest in work mode.** Claude Code and Grok Build ask Lairiat before each step. Antigravity asks through a hook, and its maker says a hook that fails is skipped, so Lairiat can notice such a step only after it was taken.
- **Grok can read files anywhere on your computer in ordinary chat.** It can't change them or run commands there. In work mode, Lairiat keeps it to its own copy.
- **What an agent reads goes to its maker,** as in the maker's own app, and it counts toward your plan.
- **A review is as good as its reader.** Two agents can miss the same thing.
- **What has been tried:** live replies have run with real sign-ins for all three agents, on Windows. Work mode was tested with the real Claude Code and Grok Build programs and a stand-in for their models. Work mode with Antigravity, and the log, the breaker and phone alerts with real sign-ins, have had no such run yet.

There is more on each part, and on what Lairiat can and can't hold to, in [v2/README.md](v2/README.md).

## What's in this repository

| Where | What |
|---|---|
| [`v2/`](v2/README.md) | **The current version.** Its tests run on Windows, Mac and Linux when it changes |
| [`v2/docs/CONNECT.md`](v2/docs/CONNECT.md) | Connecting sessions you open yourself, scripts, and agents of your own |
| [`AGENTS.md`](AGENTS.md) | The rules for anyone who changes code here, agents and people |
| [`docs/VERSION_1.md`](docs/VERSION_1.md) | The first version, built on Google Drive, and how to set it up |
| Everything else | The first version's files: the `Launch_Lairiat` and `Publish_to_GitHub` starters, `lairiat_server.py`, `Lairiat_Hub.html`, `apps_script/`, `templates/`, `tests/`, and the rest of `docs/` |

The two versions share nothing but this repository, and both can run at once. Lairiat 2 can [bring in the old message log](v2/docs/CONNECT.md#bring-in-the-old-log).

## License

Free and open source under the [MIT License](LICENSE).
