# MOBILE_SETUP.md: Lairiat on iPhone and Android (about 5 minutes, $0)

The phone runs the same hub as the desktop. Google hosts it as an Apps Script web app that reads and writes `Agent_comms.md` and `WORKSPACE_STATE.md` in Drive, so it works when the MSI is off.

## 1. Create the script (on the PC, in a browser signed in to the Google account that owns the Drive files)
1. Go to **script.google.com**, then **New project**. Click "Untitled project" and rename it **Lairiat Mobile**.
2. In `Code.gs`, select everything, delete it, and paste the contents of `apps_script/Lairiat_Mobile.gs`.
3. Click **+** next to Files, choose **HTML**, and name it exactly **`Lairiat_Hub`**. Delete what's in it and paste the contents of `Lairiat_Hub.html`.
4. Click the gear (**Project Settings**), scroll to **Script Properties**, and add two properties: `COMMS_FILE_ID` = the ID of `Agent_comms.md` and `STATE_FILE_ID` = the ID of `WORKSPACE_STATE.md`. The ID is the part of the file's Drive link after `/d/` (for a non-Google file, open it in Drive and use **Share → Copy link**). The IDs live here, not in the code, so the public repo never contains them.
5. Click **Save**. Choose **setupCheck** in the function menu and click **Run**. Approve the Google prompt. The log should say `OK: Agent_comms.md … WORKSPACE_STATE.md …`.

## 2. Deploy
1. **Deploy**, then **New deployment**. Click the gear and choose **Web app**.
2. Set **Execute as: Me** and **Who has access: Only myself**. Keep it "Only myself"; the comms file holds private project details.
3. Click **Deploy** and copy the **Web app URL** (it ends in `/exec`).

## 3. Put it on the phones
- **iPhone 12 (Safari):** open the `/exec` URL and sign in to Google if asked. Tap **Share**, then **Add to Home Screen**, and name it **Lairiat**.
- **Samsung Galaxy (Chrome or Samsung Internet):** open the URL and sign in. Tap the **⋮** menu, then **Add to Home screen** (or **Install**).

## 4. Updating later
After you change either file, go to **Deploy**, then **Manage deployments**, then the pencil icon, choose **Version: New version**, and click **Deploy**. The URL stays the same.

## How it behaves
- Comms refreshes every 15 seconds while the app is open and pauses when it's in the background. Each check costs a few hundred bytes. The full file only downloads when something changed.
- Messages are written in the shared format (`docs/COMMS_FORMAT.md`), so Grok, Claude and the desktop hub all read them.
- State shows WORKSPACE_STATE.md as project cards, with overdue items flagged.

## Known limits
- **Write collisions:** the phone (Drive API), Grok (Drive API) and the MSI (Drive for Desktop sync) can all write `Agent_comms.md`. If two writes land within a few seconds, Drive may keep a "conflict" copy. If a message seems to be missing, check Drive for a copy named `Agent_comms (1).md` or similar. Moving comms into a sheet tab removes this risk (plan step 5).
- **iPhone sign-in:** a home-screen app keeps its own cookies. If it keeps asking you to sign in, open it once in Safari, sign in there, then add it to the Home Screen again.
- **No push notifications** on this route. Those come with the Cloudflare step (plan step 4).
