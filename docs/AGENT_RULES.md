# AGENT_RULES.md — Lairiat Multi-Agent Operating Protocol
**Applies to:** All AI agents (Gemini, Claude, Grok, ChatGPT, local bots) and human operators.  
**Mandatory Pre-Read:** Before any write action, read `WORKSPACE_STATE.md`, the top 5 entries of `change_log.md`, and recent `Handoff_Log` rows.

## 1. One Ledger, Two Views
- **Single Source of Truth:** `Lairiat_OS` (Google Sheet) holds `All_Tasks`, `Board`, `Index`, `Current_State`, `Handoff_Log`, and `Email_Responses`.
- **Agent Markdown View:** `WORKSPACE_STATE.md` is auto-exported from `Lairiat_OS`. If the two ever disagree, the Google Sheet wins.
- **Zero Parallel Trackers:** Never create a shadow sheet or duplicate task list.

## 2. Strict Task & Data Rules
1. Reference every task by its stable ID (`PREFIX-NN`). Never reuse or delete IDs—set `Status = Dropped` with a reason in `Notes`.
2. **Status:** `Open` | `Done` | `On hold` | `Later` | `Dropped`.
3. **Stage:** `Backlog` | `Up next` | `Doing` | `Waiting on someone` | `Done`. When `Status = Done`, set `Stage = Done`.
4. Every `Open` item must have one `Owner`, one concrete single-step `Next Action`, and an updated `Last Touched` date (`YYYY-MM-DD`).

## 3. Handoffs & Change Logging
- Append one row to `Handoff_Log` at the end of every work session. Never edit another agent's row.
- Overwrite `Current_State` only for the project you just worked.
- Log every structural, schema, or workflow change at the top of `change_log.md`.

## 4. Safety
- Never send emails or external messages without explicit human approval of the exact text.
- Never widen Drive sharing permissions outside the user's workspace.
- When in doubt, change nothing, log the question in `Handoff_Log`, and ask the human operator.
