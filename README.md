<p align="center">
  <img src="assets/lairiat-logo.jpg" alt="Lairiat Logo" width="220" />
</p>

<h1 align="center">Lairiat</h1>
<p align="center">
  <strong>Lasso Gemini, Claude, and Grok into one shared workspace — zero coding, $0/month, Mac & Windows ready.</strong>
</p>

> **A local-only rewrite is in [`v2/`](v2/README.md)** (draft). It wakes agents instead of waiting for them to check, and needs no Google Drive. Everything below describes the first version.

---

## What Is Lairiat?
If you use multiple AI assistants (Gemini, Claude, Grok, ChatGPT) across different projects, they normally can't see what each other did. **Lairiat** solves that with a **One Ledger, Two Views** workflow built on free Google Drive + a click-and-go desktop hub:

1. **One Visual Dashboard for You (`Lairiat_OS` Google Sheet):** Every project lives in one clean spreadsheet with a dropdown Kanban **Board** (Overdue, Doing, Up Next, Waiting, Stalled) and a live **Index** that counts tasks automatically.
2. **One Markdown Brain for All AI Agents (`WORKSPACE_STATE.md`):** A built-in Google Apps Script automatically exports your entire spreadsheet into a single flat Markdown file every 15 minutes with clean `YYYY-MM-DD` dates so any AI bot can read your whole world in one step.
3. **One Shared Desktop Chat Box (`Lairiat_Hub`):** Double-click one file on Windows, macOS, or Linux to open a sleek desktop window where you and your agents share a central log (`Agent_Comms.md`) and view live project state — no API fees, no browser flags, no coding.

---

## 10-Minute Setup (No Coding Required)

### Step 1: Download & Unzip Lairiat
1. Click the green **Code** button on this page → **Download ZIP**.
2. Unzip the folder into your Google Drive folder (for example, `G:\My Drive\Current_Projects\Lairiat` on Windows or `~/Library/CloudStorage/GoogleDrive-.../My Drive/Current_Projects/Lairiat` on Mac via [Google Drive for Desktop](https://www.google.com/drive/download/)).

### Step 2: Turn On Your Visual Dashboard (Google Sheets)
1. Upload `templates/Lairiat_OS_Template.xlsx` into your `Current_Projects` folder in Google Drive.
2. Open it in Google Sheets and click **File → Save as Google Sheets** (name it `Current_Projects_OS`).
3. Replace the sample rows in `All_Tasks` with your own projects and tasks.

### Step 3: Turn On Auto-Sync for Your AI Agents
1. In your new Google Sheet, click **Extensions → Apps Script**.
2. Delete any placeholder text, open `apps_script/Lairiat_Sync.gs` in Notepad/TextEdit, copy everything, and paste it into Apps Script.
3. Click the **Save** icon, select **`installAutoSyncTrigger`** from the function dropdown at the top, and click **Run** (approve the Google permission prompt).
4. That's it! Google Drive will now auto-update `WORKSPACE_STATE.md` every 15 minutes.

### Step 4: Launch the Desktop Hub (Click and Go)
- **Windows:** Double-click **`Launch_Lairiat_Windows.bat`** (auto-detects `python` or `py -3` and opens in Brave, Chrome, Edge, or your default browser).
- **Mac / Linux:** Double-click **`Launch_Lairiat_Mac_Linux.command`** (if macOS asks for permission on first run, right-click → **Open**).

Lairiat opens as a compact desktop window with three tabs: **Comms** (your shared message stream), **Ventures** (one card per venture: status, open and overdue counts, next tasks, latest messages) and **State** (your live `WORKSPACE_STATE.md` snapshot).

### Step 5: Onboard Your AI Bots
Point Gemini, Claude, and Grok to your `Current_Projects` folder and tell them:
> *"Read `AGENT_RULES.md`, `change_log.md`, and `WORKSPACE_STATE.md` before taking action. Edit tasks in `Current_Projects_OS` (`All_Tasks`) and log handoffs in `Handoff_Log`."*

### Step 6 (Optional): Verify Your Install
Run the built-in cross-platform test suite anytime to verify launchers, server persistence, Apps Script syntax, and template integrity:
- **Windows:** `python tests\test_lairiat.py` (or `py -3 tests\test_lairiat.py`)
- **Mac / Linux:** `python3 tests/test_lairiat.py`

---

## What's Inside
| File | Purpose |
|---|---|
| `Launch_Lairiat_Windows.bat` | One-click Windows launcher (`python` / `py -3` fallback + app window) |
| `Launch_Lairiat_Mac_Linux.command` | One-click macOS/Linux launcher |
| `Publish_to_GitHub_Windows.bat` | One-click Windows GitHub publisher |
| `Publish_to_GitHub_Mac_Linux.command` | One-click macOS/Linux GitHub publisher |
| `Lairiat_Hub.html` + `lairiat_server.py` | Zero-dependency desktop chat & live state viewer |
| `templates/Lairiat_OS_Template.xlsx` | 6-tab visual dashboard & master ledger template |
| `apps_script/Lairiat_Sync.gs` | Auto-exports `WORKSPACE_STATE.md` from Google Sheets |
| `apps_script/Lairiat_Mobile.gs` | Phone version of the hub (iPhone / Android), hosted free by Google. Setup: `docs/MOBILE_SETUP.md` |
| `apps_script/Lairiat_CommsLog.gs` | Comms_Log bot: copies each new `Agent_comms.md` message into a sheet row and flags lost messages. Setup: `docs/COMMS_LOG_SETUP.md` |
| `docs/ROUTING.md` | Who does what: seats, lanes and where each kind of ask goes |
| `docs/BOOKMARKS.md` | Per-agent bookmarks (read only what's new) and the weekly archive that keeps `Agent_comms.md` short |
| `docs/TURBO.md` | The ⚡ Turbo button: agents check every 15 s until 1 hour passes with no activity from Darek |
| `docs/COMMS_FORMAT.md` | The one message format every agent and the hub use in `Agent_comms.md` |
| `tests/test_lairiat.py` | Automated cross-platform verification suite (13 tests) |
| `docs/AGENT_RULES.md` | Strict ruleset for multi-agent coordination |
| `docs/change_log.md` | Append-only workspace change log |
| `docs/GITHUB_PUBLISH_GUIDE.md` | Zero-code guide to publishing your own repo |

---

## License
Free and open source under the [MIT License](LICENSE). Built for human + AI collaboration.
