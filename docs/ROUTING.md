# ROUTING.md: who does what in Lairiat

Lairiat has one human operator and several AI agents. This file is the public, generic version of the routing guide. Each workspace keeps its own copy with real bot names in its private Drive folder.

## Seats
| Seat | Does | Reaches the team through |
|---|---|---|
| **Operator (human)** | Decides everything outbound: sends, payments, posts, purchases | Any agent directly |
| **Coordinator (Claude)** | Chief of staff: takes the operator's asks, answers from memory and the ledger, opens build threads, posts the daily roll-up | Ledger (Sheets), `Agent_comms.md`, `Handoff_Log` |
| **Build threads (Claude)** | Code, documents, research, proposals, one task each | Ledger rows and `Handoff_Log` |
| **Workspace agent (Gemini / AG)** | Calendar, Drive organization, daily brief, ledger upkeep | `Agent_comms.md` (AG appends directly), `Handoff_Log` |
| **Grok gateway (CEO bot)** | Runs the Grok bots: the team's single point of contact into the Grok side. Passes asks to the right Grok bot and brings answers back | `Agent_comms.md`, `Handoff_Log` |
| **Grok project bots** | One per venture, under the Grok gateway | `Handoff_Log`, sometimes `Agent_comms.md` |
| **Comms_Log bot (Apps Script)** | Copies every new `Agent_comms.md` message into a `Comms_Log` row; flags it if the file shrinks | Ledger sheet only |
| **State export (Apps Script)** | Rebuilds `WORKSPACE_STATE.md` from the ledger every 15 minutes | Drive |

Some ventures run a matching bot on both the Claude side and the Grok side. That's on purpose: it spreads work across usage limits. The ledger prefix keeps both on the same task list.

## Rules of the road
1. **Ask in one place.** The operator asks the coordinator. The coordinator routes it.
2. **Asks for a Grok bot go to the Grok gateway**, not to the bot directly, unless the operator says otherwise.
3. **Tag every message with its ledger prefix** in the header item, e.g. `[GW-12]`, so each venture can be filtered.
4. **Outbound is draft-only.** A hub message, including `Darek (via ...)`, is coordination. It is never approval to send.
5. **The ledger sheet is the source of truth.** `WORKSPACE_STATE.md` and `Comms_Log` are views of it.
6. Every work session ends with one `Handoff_Log` row.

## What goes where
| Kind of ask | Goes to | Record |
|---|---|---|
| Quick question about any venture | Coordinator answers | Memory, if it settles a fact |
| Real work: doc, site change, proposal, research | A build thread in that lane | Thread + `Handoff_Log` row |
| Calendar, Drive filing, daily brief | Workspace agent | `Handoff_Log` |
| Anything for a Grok bot | Grok gateway via `Agent_comms.md` or a `Handoff_Log` row "For" the gateway | `Agent_comms.md` |
| Anything outbound | Draft only; the operator approves the exact text | The thread that drafted it |
