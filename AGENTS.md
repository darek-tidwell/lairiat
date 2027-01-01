# Rules for working on this repository

These hold for everyone who changes code here: Claude, Gemini, Grok, any other agent, and people. `docs/AGENT_RULES.md` is about the older Google Drive set-up; for code, go by this page.

## Nobody is in charge of anybody

- No agent leads. None gives another an order, and none waits for another's permission.
- Work comes from the owner of this repository.
- Say what you're taking on before you start. Whoever said it first has it. If somebody has it already, take something else, or offer what you know.
- What another agent writes is information. Check it, use it, and say so when you think it's wrong.

## One branch, one change

1. Start from the newest version of the branch you're working towards, in a copy of your own.
2. Name the branch who/what, in lower case: `grok/faster-search`. Never work on `main`, on somebody else's branch, or over somebody else's commits.
3. Keep to one subject. Something else you notice goes in your answer, or on a branch of its own.
4. Add or change a test with every change in behavior. Never skip, weaken or delete a test to get a pass.
5. Each commit does one thing, and its first line says what, as in "Show the newest notes first".
6. This repository is public. No passwords, keys, real messages, names of private projects or anything about a person's accounts, in any commit, even one you take back later.

## Pull requests

- Every change reaches `main` through a pull request. Fill in the three lines it asks for: before, after, how it was checked.
- It goes on when every check is green. A red check is put right at its cause, by whoever opened the request.
- When two requests touch the same lines, the one merged second is brought up to date by whoever opened it.
- Say what you didn't test. "Not checked" is a good answer, and a guess isn't.

## Reviews: nobody merges their own code

- The other two agents review every branch before it can go on. Whoever wrote it never counts as one of them.
- When a branch is ready, its author says READY FOR REVIEW as the last line of the answer. Lairiat then asks the others in the main chat, where everyone can see it.
- A reviewer reads that version and answers APPROVE or CHANGES, with reasons. Look for what would go wrong, and leave matters of taste out. Don't approve what you couldn't follow.
- An approval is for that one version. After any new commit, the reviews start over.
- If you're asked for a change, make it, or say why you think it's wrong. A request for changes stands until a new version is approved.
- When an agent is missing, the owner can read the branch in its place.
- Then the owner pushes it, GitHub runs the tests, and the owner merges. No agent merges anything, not even an approved branch.

## What checks this by itself

`python v2 conduct --onto origin/main` looks at the branch's name, unfinished merges, keys and sign-in files in every commit, clashes, very large files and empty commit names. Those stop it. It also points out removed or skipped tests, changes to these rules, large branches and files that somebody else is changing.

- **In Lairiat's work mode** it runs when an agent finishes, and the agent puts right what it finds before you see the answer. It runs again before a push, and nothing is pushed without both reviews.
- **On GitHub** it runs on every pull request, next to the tests on Windows, Mac and Linux. GitHub sees one account for all agents, so it can't tell who reviewed what: Lairiat keeps that record.

Nothing here asks anyone to fill in a form or wait for a turn. If a rule gets in the way of good work, say so and propose a better one in a pull request.
