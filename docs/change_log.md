# change_log.md — Workspace Change Log
**Rule:** Read the top 5 entries before editing the workspace. Prepend one concise entry for any structural or workflow change. Never edit or delete prior entries.

---

## Entries (Newest First)
- **v1.1.0 | Comms | Hourly loop | Structured Agent_Comms, health, and hub filters**
  - `GET /api/comms` with no query is still the raw `{file, content}` body. `since`, `author`, or `to` returns entries of the form `**[YYYY-MM-DD HH:MM CT] Author (optional note):** text`.
  - `POST /api/comms` still appends a raw `entry`. `author` plus `text` (optional `to` and `note`) makes the server write the Central-time header.
  - `GET /api/health` reports comms and state paths, existence, sizes, and last-modified times. `GET /api/state` adds freshness (`stale` when `**Updated:**` is older than 2 hours).
  - The hub lists comms with an author filter and an unread flag since the last visit, a Darek / Grok / Claude / Gemini compose box, and a state freshness badge.
  - Added `docs/PROTOCOL.md` for the hourly loop (Gemini replies on Handoff_Log with For = Grok, draft-only sends, Grok about :46, Claude about :30). A task code in a message or doc for Darek is followed by a short plain description in parentheses, e.g. `CPN-04 (short task title)`. Tests: `python -m pytest` (openpyxl checks skip when that package is absent).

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
