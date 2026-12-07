/**
 * Lairiat Comms_Log bot: copies each new Agent_comms.md message into one row of the
 * Comms_Log tab of the ledger sheet. Simple on purpose: read the file, split it into
 * messages, append the ones it hasn't seen. It never writes to Agent_comms.md, so no
 * agent changes how it posts.
 *
 * Why: several writers share Agent_comms.md, and a write collision can roll the file back.
 * Every message this bot has seen stays in Comms_Log, and the bot adds an alert row
 * if the file ever gets smaller.
 *
 * SETUP (one time, about 3 minutes): see docs/COMMS_LOG_SETUP.md
 *   1. In the ledger sheet: Extensions -> Apps Script -> + (Add a file) -> Script, name it "commslog".
 *   2. Paste this whole file into it and save.
 *   3. Pick installCommsLogTrigger in the function dropdown and click Run. Approve the prompt.
 *      It fills Comms_Log with every message so far, then repeats every 5 minutes.
 *
 * Columns: Logged at (CT) | Message time (CT) | Sender | To | Item | Message | Key
 */

var COMMSLOG = {
  FOLDER: 'Current_Projects',   // Drive folder that holds Agent_comms.md
  FILE: 'Agent_comms.md',
  TAB: 'Comms_Log',
  TZ: 'America/Chicago',
  HEADERS: ['Logged at (CT)', 'Message time (CT)', 'Sender', 'To', 'Item', 'Message', 'Key'],
  MAX_CELL: 49000               // Sheets allows 50,000 characters per cell
};

// Header lines, per docs/COMMS_FORMAT.md:
//   ### [2026-12-02 23:10 CT] Sender -> Targets [ITEM-ID]
//   **[2026-12-02 23:10 CT] Sender -> Targets:** body
var COMMSLOG_BLOCK = /^#{2,4}\s*\[(\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}) CT\]\s*(.*)$/;
var COMMSLOG_INLINE = /^\*\*\[(\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}) CT\]\s*(.*?):\*\*\s?(.*)$/;
var COMMSLOG_INLINE_LOOSE = /^\*\*\[(\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}) CT\]\s*(.*?)\*\*\s?(.*)$/;

/** Splits Agent_comms.md text into messages: {ts, sender, targets, item, body}. */
function parseCommsMessages_(text) {
  var lines = String(text).replace(/\r\n/g, '\n').split('\n');
  var out = [];
  var cur = null;
  function flush() {
    if (cur) {
      cur.body = cur.body.join('\n').trim();
      out.push(cur);
    }
  }
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i];
    var m = COMMSLOG_BLOCK.exec(line);
    if (m) {
      flush();
      var head = m[2];
      var item = '';
      var im = /\s*\[([^\]]+)\]\s*$/.exec(head);
      if (im) {
        item = im[1].trim();
        head = head.slice(0, im.index);
      }
      cur = commsWho_(m[1], head);
      cur.item = item;
      cur.body = [];
      continue;
    }
    m = COMMSLOG_INLINE.exec(line);
    var lead = '';
    if (!m && (m = COMMSLOG_INLINE_LOOSE.exec(line))) {
      // "**[ts CT] Sender -> Targets: Title** rest": the words after ": " start the body.
      var cut = m[2].indexOf(': ');
      if (cut >= 0) {
        lead = m[2].slice(cut + 2) + ' ';
        m[2] = m[2].slice(0, cut);
      }
    }
    if (m) {
      flush();
      cur = commsWho_(m[1], m[2]);
      cur.item = '';
      cur.body = [(lead + m[3]).trim()];
      continue;
    }
    if (cur && line.trim() !== '---') cur.body.push(line);
  }
  flush();
  return out;
}

/** "Sender -> A, B" (or "Sender to A") into sender and targets. */
function commsWho_(ts, who) {
  who = String(who).replace(/:$/, '').trim();
  var parts = who.split('->');
  if (parts.length < 2) parts = who.split(/\s+to\s+/);
  return {
    ts: ts,
    sender: parts[0].trim(),
    targets: parts.length > 1 ? parts.slice(1).join('->').trim() : '',
    item: '',
    body: []
  };
}

/** Stable key for a message, so the same message is never logged twice. */
function commsKey_(msg) {
  var raw = msg.ts + '|' + msg.sender + '|' + msg.body;
  var bytes = Utilities.computeDigest(Utilities.DigestAlgorithm.MD5, raw, Utilities.Charset.UTF_8);
  return 'k' + bytes.map(function (b) { return ('0' + (b & 0xff).toString(16)).slice(-2); }).join('');
}

/** Keeps text as plain text in the sheet (no formulas) and under the cell limit. */
function commsCell_(s) {
  s = String(s == null ? '' : s);
  if (s.length > COMMSLOG.MAX_CELL) s = s.slice(0, COMMSLOG.MAX_CELL) + ' [cut: full text in Agent_comms.md]';
  if (/^[=+\-@]/.test(s)) s = "'" + s;
  return s;
}

function commsLogFile_() {
  var folders = DriveApp.getFoldersByName(COMMSLOG.FOLDER);
  if (!folders.hasNext()) throw new Error('Folder "' + COMMSLOG.FOLDER + '" not found in My Drive.');
  var files = folders.next().getFilesByName(COMMSLOG.FILE);
  if (!files.hasNext()) throw new Error(COMMSLOG.FILE + ' not found in ' + COMMSLOG.FOLDER + '.');
  return files.next();
}

function commsLogSheet_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(COMMSLOG.TAB) || ss.insertSheet(COMMSLOG.TAB);
  if (sh.getLastRow() === 0) {
    sh.appendRow(COMMSLOG.HEADERS);
    sh.setFrozenRows(1);
  }
  return sh;
}

/** The bot. Runs every 5 minutes once installCommsLogTrigger() has been run. */
function captureComms() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return; // another run is still going
  try {
    var text = commsLogFile_().getBlob().getDataAsString('UTF-8');
    var sh = commsLogSheet_();
    var now = Utilities.formatDate(new Date(), COMMSLOG.TZ, 'yyyy-MM-dd HH:mm');

    var seen = {};
    var last = sh.getLastRow();
    if (last > 1) {
      sh.getRange(2, 7, last - 1, 1).getValues().forEach(function (r) { seen[String(r[0])] = true; });
    }

    var rows = [];
    parseCommsMessages_(text).forEach(function (msg) {
      var key = commsKey_(msg);
      if (seen[key]) return;
      seen[key] = true;
      rows.push([now, msg.ts, commsCell_(msg.sender), commsCell_(msg.targets), commsCell_(msg.item), commsCell_(msg.body), key]);
    });

    var props = PropertiesService.getScriptProperties();
    var prev = Number(props.getProperty('COMMSLOG_LAST_SIZE') || 0);
    // The Lairiat hub's weekly archive shrinks the file on purpose and leaves a fresh
    // "<!-- lairiat-archive <time>: ..." line at the top. That shrink is not a lost-message alert.
    var mark = (/^<!-- lairiat-archive ([^:]+:\d\d CT)/m.exec(text) || [])[1] || '';
    var archivedNow = mark && mark !== (props.getProperty('COMMSLOG_LAST_MARK') || '');
    props.setProperty('COMMSLOG_LAST_MARK', mark);
    if (prev && text.length < prev && !archivedNow) {
      rows.push([now, now, 'Comms_Log bot', 'Darek', '',
        'ALERT: Agent_comms.md got smaller (' + prev + ' -> ' + text.length + ' characters). ' +
        'Messages may have been lost from the file. Every message seen before is still in this tab.',
        'alert-' + now]);
    }
    props.setProperty('COMMSLOG_LAST_SIZE', String(text.length));

    if (rows.length) {
      sh.getRange(sh.getLastRow() + 1, 1, rows.length, COMMSLOG.HEADERS.length)
        .setNumberFormat('@')
        .setValues(rows);
    }
  } finally {
    lock.releaseLock();
  }
}

/** Run once by hand: logs every message so far, then sets captureComms to run every 5 minutes. */
function installCommsLogTrigger() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'captureComms') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('captureComms').timeBased().everyMinutes(5).create();
  captureComms();
}
