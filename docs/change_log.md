# change_log.md — Workspace Change Log
**Rule:** Read the top 5 entries before editing the workspace. Prepend one concise entry for any structural or workflow change. Never edit or delete prior entries.

---

## Entries (Newest First)
- **v2.0.0a1 | Local-only rewrite, draft | 2026-12-30 (Claude) | New hub in `v2/`**
  - One local process with a SQLite log, live screen, MCP, file, hook and webhook doors, tracked requests, versioned shared memory and optional wake-ups (off by default). `Connect agents.bat` sets up each agent and can start the hub at sign-in, asking before each change. Port 8770, so the first hub on 8765 is unaffected. No file of the first version changed except this log and a pointer in the README.

- **v1.3.0 | Ventures view | 2026-12-05 (Claude, LAI-01) | One card per venture in the hub**
  - `Lairiat_Hub.html`: new **Ventures** tab. Each card shows the venture's Current_State line, open / overdue / next-due counts, its next 3 tasks (overdue first) and its 2 newest messages, built from `WORKSPACE_STATE.md` plus the live comms feed. Related prefixes share a card (`VENTURE_GROUPS`). "Open messages" jumps to Comms filtered by that prefix. Works on phone and desktop.
  - Phone hub: re-paste `Lairiat_Hub.html` into the Apps Script `Lairiat_Hub` file to get the new tab.
  - Tests: 11.

- **v1.2.0 | Routing + Comms_Log | 2026-12-04 (Claude, LAI-01) | Who-does-what guide; a bot that backs up every message**
  - New `docs/ROUTING.md`: seats and lanes. The Grok CEO bot is the gateway that runs the Grok bots (not overall coordination). Mirrored Claude/Grok bots per venture are intentional. Every message carries its ledger prefix.
  - New `apps_script/Lairiat_CommsLog.gs` + `docs/COMMS_LOG_SETUP.md`: every 5 minutes, copies each new `Agent_comms.md` message into one `Comms_Log` row (time, sender, to, item, message, key) and adds an alert row if the file shrinks. Read-only on `Agent_comms.md`; no writer changes how it posts.
  - Tests: 10 (Comms_Log bot checks).

- **v1.1.1 | Public-repo hygiene + AG | 2026-12-03 (Claude, LAI-01) | No private IDs or contact details in the repo; Antigravity agent added**
  - `apps_script/Lairiat_Mobile.gs` no longer contains Drive file IDs. It reads `COMMS_FILE_ID` and `STATE_FILE_ID` from Script Properties and stops with a clear message if either is missing. Existing deployments keep working until they are updated; when updating, add the two properties first (`docs/MOBILE_SETUP.md`, step 1.4).
  - `docs/MOBILE_SETUP.md`: setup now includes the Script Properties step; no account email in the instructions.
  - Hub: "→ AG (Antigravity)" added to the To menu and AG is colored with Gemini; the Grok CEO target is now `Grok (CEO bot)`.
  - `docs/Agent_Comms.md` (sample file) reset to empty; examples in `docs/COMMS_FORMAT.md` and the tests use generic bot names.

- **v1.1.0 | Comms + Mobile | 2026-12-02 (Claude, LAI-01 / LAI-02) | Hub reads the real Agent_comms.md; phone version via Apps Script**
  - `Lairiat_Hub.html` rewritten. It now parses the shared format (`docs/COMMS_FORMAT.md`: `### [ts CT] Sender -> Targets`, `**[ts CT] Sender:**`, plus legacy v1.0 blocks) and writes the same format with Chicago timestamps. All HTML is escaped. Layout is responsive (phone and desktop), with filters (To Darek / agent / search), "show earlier" paging, and State shown as project cards.
  - `lairiat_server.py`: the hub only re-downloads comms when the file changed (`?etag=`). Appends are locked and validated (empty or oversized entries rejected).
  - New `apps_script/Lairiat_Mobile.gs`: an Apps Script web app that serves the same hub to iPhone and Android and reads/appends Agent_comms.md in Drive. Setup is in `docs/MOBILE_SETUP.md`.
  - Tests: 9 (added change-only polling, Apps Script file, and hub parser checks).

- **v1.0.3 | Assets & QA | Logo Bundled | Added `assets/lairiat-logo.jpg` directly into release bundle**
  - Bundled `assets/lairiat-logo.jpg` into the `assets/` folder so `README.md` and `Lairiat_Hub.html` display the logo out of the box.
  - Updated `tests/test_lairiat.py` to verify `assets/lairiat-logo.jpg` is present in every release.

- **v1.0.2 | Release | Docs & Packaging | Finalized cross-platform documentation and verified release bundle**
  - Updated `README.md` with Mac/Windows setup instructions, `Publish_to_GitHub_Mac_Linux.command`, and `tests/test_lairiat.py` verification steps.
  - Updated `docs/GITHUB_PUBLISH_GUIDE.md` with macOS/Linux one-click publish instructions.
  - Bundled `assets/lairiat-logo.jpg` if available and re-verified all 7 automated cross-platform tests.

- **v1.0.1 | Cross-Platform & QA | Launchers & Tests | Added macOS/Windows parity and automated test suite**
  - Added `py -3` Python launcher fallback to `Launch_Lairiat_Windows.bat`.
  - Added `Publish_to_GitHub_Mac_Linux.command` with `0755` executable permissions and LF endings.
  - Added `tests/test_lairiat.py` (7 automated checks covering files, CRLF/LF endings, bash syntax, live HTTP server persistence, Apps Script syntax, and Excel template integrity).

- **v1.0.0 | System | Init | Initialized Lairiat workspace template**
  - Created `Lairiat_OS_Template.xlsx`, `Lairiat_Hub.html`, `lairiat_server.py`, `Lairiat_Sync.gs`, and `AGENT_RULES.md`.
