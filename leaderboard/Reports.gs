/**
 * Problem reports from the app's "Report a problem" button.
 *  - POST {"action": "report", ...}: anyone can send one (signing in is optional: it adds their Discord name).
 *    Stored in the "Reports" tab. Text and log are cut to fit a cell; at most REPORTS_PER_DAY a day.
 *  - GET ?reports=1&token=T[&since=ID]: the reports, for the owner only (T must be the owner's app sign-in token).
 */
const REPORTS = 'Reports';
const REPORT_COLS = ['Received', 'ID', 'Status', 'Discord name', 'Discord ID', 'App', 'PC', 'What happened', 'Details', 'Log'];
const OWNER_DISCORD_ID = '528732252822306838';
const REPORTS_PER_DAY = 200;

function reportsSheet_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(REPORTS);
  if (!sh) {
    sh = ss.insertSheet(REPORTS);
    sh.appendRow(REPORT_COLS);
    sh.setFrozenRows(1);
  }
  return sh;
}

function clip_(v, n) {
  const s = typeof v === 'string' ? v : JSON.stringify(v || '');
  return s.length > n ? s.slice(s.length - n) : s;     // the end of a log matters most
}

function addReport_(r) {
  const text = String(r.text || '').trim().slice(0, 4000);
  if (!text && !r.log) return json_({ok: false, error: 'empty report'});
  const who = r.account && r.account.token ? accountFor_(String(r.account.token)) : null;
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const sh = reportsSheet_();
    const last = sh.getLastRow();
    const today = new Date(Date.now() - 24 * 3600 * 1000);
    if (last > REPORTS_PER_DAY) {
      const recent = sh.getRange(last - REPORTS_PER_DAY + 1, 1, REPORTS_PER_DAY, 1).getValues().flat();
      if (recent.every(d => d instanceof Date && d > today)) return json_({ok: false, error: 'too many reports today'});
    }
    const id = 'R' + (last).toString().padStart(4, '0');
    sh.appendRow([new Date(), id, 'new', who ? who.name : '', who ? who.discord_id : '',
      String(r.app_version || '').slice(0, 20), String(r.pc_name || '').slice(0, 40), text,
      clip_(r.details, 20000), clip_(r.log, 45000)]);
    return json_({ok: true, id: id});
  } finally {
    lock.releaseLock();
  }
}

function listReports_(p) {
  const who = accountFor_(String(p.token || ''));
  if (!who || String(who.discord_id) !== OWNER_DISCORD_ID) return json_({ok: false, error: 'not allowed'});
  const sh = reportsSheet_(), last = sh.getLastRow();
  if (last < 2) return json_({ok: true, reports: []});
  const since = String(p.since || '');
  const rows = sh.getRange(2, 1, last - 1, REPORT_COLS.length).getValues()
    .map(v => Object.fromEntries(REPORT_COLS.map((k, i) => [k, v[i] instanceof Date ? v[i].toISOString() : v[i]])))
    .filter(x => !since || String(x.ID) > since);
  return json_({ok: true, reports: rows});
}
