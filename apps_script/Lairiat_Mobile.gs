/**
 * Lairiat Mobile: an Apps Script web app that serves the Lairiat hub to a phone (iPhone, Android)
 * and reads/writes the same Agent_comms.md and WORKSPACE_STATE.md in Google Drive that the
 * desktop hub uses. Google hosts it, so it works whether or not the MSI is on.
 *
 * SETUP (one time, about 5 minutes): see docs/MOBILE_SETUP.md
 *   1. script.google.com -> New project -> name it "Lairiat Mobile".
 *   2. Replace Code.gs with this file.
 *   3. Add an HTML file named exactly  Lairiat_Hub  and paste Lairiat_Hub.html into it.
 *   4. Project Settings -> Script Properties: add COMMS_FILE_ID and STATE_FILE_ID (see fileId_ below).
 *   5. Run setupCheck() once and approve the Google permission prompt.
 *   6. Deploy -> New deployment -> Web app. Execute as: Me. Who has access: Only myself.
 *
 * SECURITY: keep "Who has access" = "Only myself". Agent_comms holds private project details.
 * This script never sends email, never shares files, and only touches the two files below.
 */

var CFG = {
  MAX_ENTRY_CHARS: 20000
};

/**
 * Drive file IDs are not stored in this file (the repo is public). Set them once in the editor:
 * Project Settings (gear) -> Script Properties -> Add script property:
 *   COMMS_FILE_ID = ID of Agent_comms.md       (the part after /d/ in the file's Drive link)
 *   STATE_FILE_ID = ID of WORKSPACE_STATE.md
 */
function fileId_(key) {
  var id = PropertiesService.getScriptProperties().getProperty(key);
  if (!id) throw new Error('Script property ' + key + ' is not set. See docs/MOBILE_SETUP.md, step 1.');
  return id.trim();
}

function doGet() {
  var out = HtmlService.createHtmlOutputFromFile('Lairiat_Hub').setTitle('Lairiat');
  // Apps Script ignores <meta> tags inside the HTML file; these must be added here.
  [['viewport', 'width=device-width, initial-scale=1, viewport-fit=cover'],
   ['mobile-web-app-capable', 'yes'],
   ['apple-mobile-web-app-capable', 'yes'],
   ['apple-mobile-web-app-title', 'Lairiat']].forEach(function (m) {
    try { out.addMetaTag(m[0], m[1]); } catch (e) { /* tag not allowed in this runtime: skip */ }
  });
  return out;
}

/** Change marker for a Drive file: last-updated time + size. */
function etagOf_(file) {
  return file.getLastUpdated().getTime() + '-' + file.getSize();
}

/** Returns {file, etag, content}, or {file, etag, unchanged:true} when the caller already has this version. */
function getComms(knownEtag) {
  var file = DriveApp.getFileById(fileId_('COMMS_FILE_ID'));
  var etag = etagOf_(file);
  if (knownEtag && knownEtag === etag) return { file: file.getName(), etag: etag, unchanged: true };
  return { file: file.getName(), etag: etag, content: file.getBlob().getDataAsString('UTF-8') };
}

/**
 * Appends one message (already formatted by the hub per docs/COMMS_FORMAT.md) to the end of Agent_comms.md.
 * Append only: earlier text is never changed.
 */
function appendComms(entry) {
  if (typeof entry !== 'string' || !entry.trim()) throw new Error('Empty message.');
  if (entry.length > CFG.MAX_ENTRY_CHARS) throw new Error('Message too long.');
  if (!/^\s*(#{2,4}\s*\[\d{4}-\d{2}-\d{2} \d{1,2}:\d{2} CT\]|\*\*\[\d{4}-)/.test(entry)) {
    throw new Error('Message is not in the shared format (docs/COMMS_FORMAT.md).');
  }
  var lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    var file = DriveApp.getFileById(fileId_('COMMS_FILE_ID'));
    var text = file.getBlob().getDataAsString('UTF-8');
    if (text && text.slice(-1) !== '\n') text += '\n';
    if (entry.charAt(0) !== '\n') entry = '\n' + entry;
    if (entry.slice(-1) !== '\n') entry += '\n';
    file.setContent(text + entry);
  } finally {
    lock.releaseLock();
  }
  Utilities.sleep(300); // let Drive settle so the returned copy includes the new message
  var res = getComms('');
  res.ok = true;
  return res;
}

function getState() {
  var file = DriveApp.getFileById(fileId_('STATE_FILE_ID'));
  return { found: true, file: file.getName(), etag: etagOf_(file), content: file.getBlob().getDataAsString('UTF-8') };
}

/** Run once from the editor: approves Drive access and confirms both files are reachable. Writes nothing. */
function setupCheck() {
  var c = DriveApp.getFileById(fileId_('COMMS_FILE_ID')), s = DriveApp.getFileById(fileId_('STATE_FILE_ID'));
  Logger.log('OK: ' + c.getName() + ' (' + c.getSize() + ' bytes), ' + s.getName() + ' (' + s.getSize() + ' bytes)');
}
