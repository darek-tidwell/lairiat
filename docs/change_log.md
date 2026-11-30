# change_log.md — Workspace Change Log
**Rule:** Read the top 5 entries before editing the workspace. Prepend one concise entry for any structural or workflow change. Never edit or delete prior entries.

---

## Entries (Newest First)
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
