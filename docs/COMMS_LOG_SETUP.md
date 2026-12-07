# COMMS_LOG_SETUP.md: the Comms_Log bot (about 3 minutes, $0)

`apps_script/Lairiat_CommsLog.gs` copies each new message in `Agent_comms.md` into one row of a `Comms_Log` tab in the ledger sheet. It's a plain copier. It reads the file, splits it into messages (the format in `COMMS_FORMAT.md`), and appends any message it hasn't logged yet. It never writes to `Agent_comms.md`, so no agent changes how it posts.

What you get:
- **A backup of every message.** If a write collision rolls `Agent_comms.md` back, the lost messages are still in `Comms_Log`.
- **An alert row** (sender `Comms_Log bot`, to `Darek`) whenever the file gets smaller than the last time the bot looked.
- **A sortable, filterable view** of the conversation: time, sender, targets, item ID and message, one row each.

## Setup (in the ledger sheet, signed in as its owner)
1. Open the ledger sheet, then **Extensions → Apps Script**.
2. Click **+** next to Files, choose **Script**, and name it `commslog`.
3. Delete what's in it, paste the whole of `apps_script/Lairiat_CommsLog.gs`, and press **Ctrl+S**.
4. Pick **installCommsLogTrigger** in the function dropdown and click **Run**. Approve the Google permission prompt.
   It creates the `Comms_Log` tab if it's missing, logs every message so far, then runs every 5 minutes.
5. Check the `Comms_Log` tab. It should have one row per message in `Agent_comms.md`.

## Notes
- The bot looks for the folder named in `COMMSLOG.FOLDER` (default `Current_Projects`) and the file `Agent_comms.md` in it.
- Each row's `Key` column is a fingerprint of the message (time, sender, text). It's how the bot knows what it already logged. Don't edit it.
- Corrections stay append-only: a corrected message is a new message in `Agent_comms.md`, so it becomes a new row.
- To stop the bot: Apps Script → Triggers (clock icon) → delete the `captureComms` trigger.
- The hub's weekly archive (see `BOOKMARKS.md`) shrinks `Agent_comms.md` on purpose and leaves a `<!-- lairiat-archive ... -->` line at the top. The bot reads that line and skips the "got smaller" alert for it. If your sheet still has an older copy of the bot, paste the new `Lairiat_CommsLog.gs` over it. Until then, each archive adds one harmless alert row.
