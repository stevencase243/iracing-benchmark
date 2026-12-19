/**
 * iRacing Benchmark leaderboard: a Google Apps Script web app backed by this spreadsheet.
 *  - doPost: the benchmark program sends one result (JSON). It is checked and added as a row.
 *  - doGet:  the public leaderboard page.
 * To hide a result, type "hide" in its Hidden column (or delete the row).
 */
const SHEET = 'Results';
const BUILTIN_SCENES = ['daytona-night-rain-v1', 'daytona-night-dry-v1'];
// The "Scenes" tab lists the benchmark scenes the app offers. One row per scene; add a row to add a scene
// (the Add-scene tool fills one in for you). Blank cells for the two built-in scenes keep the app's values.
const SCENES = 'Scenes';
const SCENE_COLS = ['id', 'title', 'short', 'track', 'time', 'weather', 'cars', 'file', 'size', 'sha256', 'drive_id',
                    'icon_drive_id', 'start_frame', 'car_number', 'time_of_day', 'precipitation', 'active', 'order'];
const COLS = ['Received', 'Nickname', 'Preset', 'Avg fps', '1% low', '0.1% low', 'CPU ms', 'GPU ms',
              'CPU', 'GPU', 'GPU driver', 'RAM', 'Resolution', 'Monitors', 'Windows', 'iRacing', 'App',
              'Replay', 'Hidden', 'Fingerprint', 'JSON', 'Test mode', 'Discord ID', 'Discord name', 'PC name'];
// Leaderboard boards by screen test. The standards are the app's fixed tests (same window, screens and view
// angle on every PC). A run on someone's own screens goes on a board named after the setup it really ran on,
// such as "7680×1440 · 3 screens", so runs on the same resolution and screen count are ranked together.
const STANDARD_LABELS = {'1080p': 'Standard 1080p', '1440p': 'Standard 1440p', '1440p-21x9': 'Standard 1440p 21:9',
  '1440p-32x9': 'Standard 1440p 32:9', 'triples-1080p': 'Standard triples 1080p', 'triples-1440p': 'Standard triples 1440p'};

/** The name of an own-screens setup: "7680×1440 · 3 screens". */
function setup_(resolution, monitors) {
  const m = String(resolution || '').match(/(\d+)\D+(\d+)/);
  if (!m) return 'Own screens';
  const n = Number(monitors) > 1 ? Math.round(Number(monitors)) : 1;
  return m[1] + '×' + m[2] + ' · ' + n + (n > 1 ? ' screens' : ' screen');
}

/** Which board a run belongs to. Test mode is "standard:<key>", "standard" (the first 1080p test) or "mine". */
const VR_BOARD = 'VR headset';

function screen_(mode, resolution, monitors) {
  mode = String(mode || '');
  if (mode === 'vr') return VR_BOARD;
  if (mode === 'standard') return STANDARD_LABELS['1080p'];
  if (mode.indexOf('standard:') === 0 && STANDARD_LABELS[mode.slice(9)]) return STANDARD_LABELS[mode.slice(9)];
  // a run on someone's own screens at exactly a standard test's size counts on that board (its view angle may differ)
  const setup = setup_(resolution, monitors);
  return SAME_AS_STANDARD[setup] || setup;
}
const SAME_AS_STANDARD = {
  '1920×1080 · 1 screen': STANDARD_LABELS['1080p'], '2560×1440 · 1 screen': STANDARD_LABELS['1440p'],
  '3440×1440 · 1 screen': STANDARD_LABELS['1440p-21x9'], '5120×1440 · 1 screen': STANDARD_LABELS['1440p-32x9'],
  '5760×1080 · 3 screens': STANDARD_LABELS['triples-1080p'], '7680×1440 · 3 screens': STANDARD_LABELS['triples-1440p']};

function isOwn_(mode) {
  mode = String(mode || '');
  if (mode === 'vr') return false;
  return !(mode === 'standard' || (mode.indexOf('standard:') === 0 && STANDARD_LABELS[mode.slice(9)]));
}

function sheet_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) {
    sh = ss.insertSheet(SHEET);
    sh.appendRow(COLS);
    sh.setFrozenRows(1);
  }
  if (sh.getRange(1, COLS.length).getValue() === '') sh.getRange(1, 1, 1, COLS.length).setValues([COLS]);
  return sh;
}

function scenesSheet_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(SCENES);
  if (!sh) {
    sh = ss.insertSheet(SCENES);
    sh.appendRow(SCENE_COLS);
    sh.appendRow(['daytona-night-rain-v1', 'iRacing Benchmark - Daytona Night Rain', 'Daytona night rain',
                  'Daytona International Speedway', 'Night', 'Rain', 60, '', '', '', '', '', '', '', '', '', 'yes', 1]);
    sh.appendRow(['daytona-night-dry-v1', 'iRacing Benchmark - Daytona Night Dry', 'Daytona night dry',
                  'Daytona International Speedway', 'Night', 'Dry', 60, '', '', '', '', '', '', '', '', '', 'yes', 2]);
    sh.setFrozenRows(1);
  }
  return sh;
}

/** Every scene row as an object (blank cells left out). */
function scenes_() {
  const sh = scenesSheet_();
  const last = sh.getLastRow();
  if (last < 2) return [];
  const head = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0].map(String);
  // display values: the Sheet may have turned '12:00 am' into a time or '34 %' into a percentage
  return sh.getRange(2, 1, last - 1, head.length).getDisplayValues().map(row => {
    const o = {};
    head.forEach((h, i) => { if (h && row[i] !== '' && row[i] != null) o[h] = String(row[i]); });
    return o;
  }).filter(o => o.id);
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function num_(v, lo, hi) {
  const n = Number(v);
  return isFinite(n) && n >= lo && n <= hi;
}

function check_(r) {
  const ids = BUILTIN_SCENES.concat(scenes_().map(x => x.id));
  if (!r || ids.indexOf(r.replay) < 0) return 'unknown replay';
  const s = r.score || {};
  if (!num_(s.avg_fps, 5, 1000) || !num_(s.low1_fps, 1, 1000) || s.low1_fps > s.avg_fps) return 'implausible fps';
  if (!Array.isArray(r.passes) || r.passes.length < 3) return 'needs 3 passes';
  for (const p of r.passes) {
    if (!num_(p.avg_fps, 5, 1000) || !num_(p.seconds, 30, 120)) return 'implausible pass';
  }
  if (!r.system || !r.system.cpu || !r.system.gpus) return 'missing hardware info';
  if (JSON.stringify(r).length > 45000) return 'too large';
  return null;
}

function doPost(e) {
  let r;
  try { r = JSON.parse(e.postData.contents); } catch (err) { return json_({ok: false, error: 'not JSON'}); }
  if (r && r.action === 'report') return addReport_(r);
  // the per-0.5 s timeline is for the app's own charts: not stored. The sign-in token is checked, never stored.
  delete r.timeline;
  const account = r.account || {};
  delete r.account;
  // every submission needs a Discord sign-in
  if (!account.token) return json_({ok: false, error: 'sign in with Discord to submit', signin: true});
  const who = accountFor_(String(account.token));
  if (!who) return json_({ok: false, error: 'sign in again', signin: true});
  const pcName = String(account.pc_name || r.pc_name || '').slice(0, 40);
  r.pc_name = pcName;
  if (who) r.discord_name = who.name;
  const bad = check_(r);
  if (bad) return json_({ok: false, error: bad});
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const sh = sheet_();
    const fp = Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,
                 JSON.stringify(r.passes))).slice(0, 16);
    const last = sh.getLastRow();
    if (last > 1) {
      const fps = sh.getRange(2, COLS.indexOf('Fingerprint') + 1, last - 1, 1).getValues().flat();
      if (fps.indexOf(fp) >= 0) return json_({ok: false, error: 'already submitted'});
    }
    const sys = r.system, d = r.test_display || r.display || {};
    sys.gpus = gpusMainFirst_(sys.gpus);
    const g = sys.gpus[0] || {};
    const vr = r.test_mode === 'vr' || d.vr === true;
    const mode = vr ? 'vr' : r.test_mode === 'standard' ? 'standard:' + (r.test_standard || '1080p') : 'mine';
    sh.appendRow([new Date(), String(r.nickname || 'anonymous').slice(0, 32), r.preset,
      r.score.avg_fps, r.score.low1_fps, r.score.low01_fps, r.score.cpu_ms, r.score.gpu_ms,
      sys.cpu.name, g.name, g.driver_nvidia || g.driver,
      sys.ram ? sys.ram.total_gb + ' GB ' + sys.ram.speed_mts + ' MT/s' : '',
      vr ? '' : d.width + 'x' + d.height, vr ? '' : d.monitors, sys.windows ? sys.windows.name + ' ' + sys.windows.version : '',
      r.iracing ? r.iracing.version : '', r.app_version, r.replay, '', fp, JSON.stringify(r), mode,
      who ? who.discord_id : '', who ? who.name : '', pcName]);
    const scr = screen_(mode, d.width + 'x' + d.height, d.monitors);
    const rows = results_().filter(x => x.preset === preset_(r.preset) && x.replay === r.replay && x.screen === scr);
    const rank = rows.findIndex(x => x.fingerprint === fp) + 1;
    return json_({ok: true, rank: rank, of: rows.length});
  } finally {
    lock.releaseLock();
  }
}

/** Old names: "Race" became Medium; early VR runs used a "VR" preset, now VR is a screen and keeps the usual presets. */
function preset_(p) { return p === 'Race' ? 'Medium' : p === 'VR' ? 'Custom' : p; }

/**
 * The graphics card iRacing really runs on first. PCs with a CPU that has its own graphics (Ryzen 7000 "AMD Radeon(TM)
 * Graphics", Intel UHD/Iris) can list that before the real card, so: most video memory first, built-in graphics last.
 */
function gpusMainFirst_(gpus) {
  const builtIn = g => g.integrated === true || /radeon\(tm\) graphics|radeon graphics$|uhd graphics|iris|intel\(r\) graphics|microsoft basic/i.test(String(g.name || ''));
  return (Array.isArray(gpus) ? gpus.slice() : []).sort((a, b) =>
    (builtIn(a) - builtIn(b)) || ((Number(b.vram_mb) || 0) - (Number(a.vram_mb) || 0)));
}

/** All visible results, best avg fps first (one entry per row). */
function results_() {
  const sh = sheet_();
  const last = sh.getLastRow();
  if (last < 2) return [];
  const v = sh.getRange(2, 1, last - 1, COLS.length).getValues();
  const c = name => COLS.indexOf(name);
  const avatars = {};   // Discord ID -> picture from their latest sign-in
  const acc = SpreadsheetApp.getActive().getSheetByName(ACCOUNTS);
  if (acc && acc.getLastRow() > 1) acc.getRange(2, 1, acc.getLastRow() - 1, 5).getValues().forEach(a => { if (a[4]) avatars[String(a[1])] = a[4]; });
  const exact = rescaled_();
  return v.filter(row => String(row[c('Hidden')]).toLowerCase() !== 'hide').map(row => rescale_({
    received: row[c('Received')] instanceof Date ? row[c('Received')].toISOString().slice(0, 10) : '',
    nickname: row[c('Nickname')], preset: preset_(row[c('Preset')]), avg: row[c('Avg fps')], low1: row[c('1% low')],
    low01: row[c('0.1% low')], cpu_ms: row[c('CPU ms')], gpu_ms: row[c('GPU ms')], cpu: row[c('CPU')],
    gpu: row[c('GPU')], driver: row[c('GPU driver')], ram: row[c('RAM')], resolution: row[c('Resolution')],
    monitors: row[c('Monitors')], windows: row[c('Windows')], iracing: row[c('iRacing')],
    replay: row[c('Replay')], screen: screen_(row[c('Test mode')], row[c('Resolution')], row[c('Monitors')]),
    own: isOwn_(row[c('Test mode')]),
    fingerprint: row[c('Fingerprint')], json: row[c('JSON')],
    vr: row[c('Test mode')] === 'vr' ? vrInfo_(row[c('JSON')]) : null,
    discord_name: row[c('Discord name')] || '', pc_name: row[c('PC name')] || '',
    avatar: (row[c('Discord name')] && avatars[String(row[c('Discord ID')])]) || ''
  }, row[c('App')], exact)).sort((a, b) => score_(b) - score_(a));
}

/** The run's score, 3DMark-style: 100 x the frame rate from averaging the frame times of the average fps (3/4)
 * and the 1% low (1/4). Same as the app's irbench/score.py and the page's score(): keep them in step. */
function score_(r) {
  const a = +r.avg, l = +r.low1 > 0 ? +r.low1 : a;
  return a > 0 ? Math.round(100 / (0.75 / a + 0.25 / l)) : 0;
}

/**
 * Runs measured before the app trimmed the start of each pass (0.6.1) also counted the paused frames and the first
 * seconds of play, when the frame rate is far above normal: their avg fps reads about 5% high. Those passes are
 * about 48-50 s long against 45 s now, which is how they are told apart (the app version only when that's missing).
 *
 * Each old run is put on the new footing: with the numbers recomputed from its raw frames where we have them
 * (the "Rescaled" sheet, by fingerprint), else scaled by the median change seen over 18 runs recomputed that way
 * (9 Dec 2026, SimRig, both scenes; the change ranged from -2% to -10% in avg fps). The measured numbers stay in
 * the Sheet and the JSON; the page shows both.
 */
const RESCALE = {
  'daytona-night-rain-v1': {avg: 0.950, low1: 0.994, low01: 1, cpu_ms: 1.017, gpu_ms: 1.014},
  'daytona-night-dry-v1': {avg: 0.976, low1: 0.998, low01: 1, cpu_ms: 1.021, gpu_ms: 1.018},
  '': {avg: 0.952, low1: 0.994, low01: 1, cpu_ms: 1.017, gpu_ms: 1.014}
};

function oldScoring_(ver, json) {
  try {
    const secs = (JSON.parse(json).passes || []).map(x => +x.seconds).filter(x => x > 0).sort((a, b) => a - b);
    if (secs.length) return secs[secs.length >> 1] > 46.5;
  } catch (e) {}
  const v = String(ver || '0').split('.').map(Number);
  return (v[0] || 0) * 10000 + (v[1] || 0) * 100 + (v[2] || 0) < 601;
}

/** Fingerprint -> numbers recomputed from the raw frames with the new method. */
function rescaled_() {
  const sh = SpreadsheetApp.getActive().getSheetByName('Rescaled'), out = {};
  if (sh && sh.getLastRow() > 1) sh.getRange(2, 1, sh.getLastRow() - 1, 7).getValues().forEach(x => {
    if (x[0]) out[x[0]] = {avg: x[1], low1: x[2], low01: x[3], cpu_ms: x[4], gpu_ms: x[5], how: 'recomputed'};
  });
  return out;
}

const r2_ = v => Math.round(v * 100) / 100;
function rescale_(r, app, exact) {
  r.old = oldScoring_(app, r.json);
  if (!r.old) return r;
  r.measured = {avg: r.avg, low1: r.low1, low01: r.low01, cpu_ms: r.cpu_ms, gpu_ms: r.gpu_ms};
  const e = exact[r.fingerprint];
  if (e) { ['avg', 'low1', 'low01', 'cpu_ms', 'gpu_ms'].forEach(k => { if (e[k] !== '' && e[k] != null) r[k] = e[k]; }); r.rescaled = 'recomputed'; return r; }
  const f = RESCALE[r.replay] || RESCALE[''];
  ['avg', 'low1', 'low01', 'cpu_ms', 'gpu_ms'].forEach(k => { if (r[k] !== '' && r[k] != null && +r[k] > 0) r[k] = r2_(+r[k] * f[k]); });
  r.rescaled = 'scaled';
  return r;
}

/** What the page shows for a VR run: the headset runtime and render scale. */
function vrInfo_(json) {
  try {
    const r = JSON.parse(json), d = r.test_display || {};
    return {runtime: String(d.runtime || ''), scale: d.resolution_scale_pct || '', source: r.fps_source || ''};
  } catch (err) { return {runtime: '', scale: '', source: ''}; }
}

/** Called by the page. */
function getResults() {
  return results_().map(r => { const o = Object.assign({}, r); delete o.json; return o; });
}

/** Full details of one run, for the page's detail view. */
function getDetails(fingerprint) {
  const r = results_().find(x => x.fingerprint === fingerprint);
  if (!r) return null;
  let j; try { j = JSON.parse(r.json); } catch (e) { return r.json; }
  if (r.old) j.rescaled = {how: r.rescaled, measured: r.measured, now: {avg_fps: r.avg, low1_fps: r.low1, low01_fps: r.low01, cpu_ms: r.cpu_ms, gpu_ms: r.gpu_ms}};
  return JSON.stringify(j);
}

/** Scenes for the page: what to show on each tile. */
function getScenes() {
  return scenes_().filter(s => !/^(no|false|0|hide|off)$/i.test(s.active || 'yes')).map(s => ({
    id: s.id, short: s.short || s.title, track: s.track, time: s.time, weather: s.weather, cars: s.cars,
    order: Number(s.order) || 999,
    icon: s.icon_drive_id ? 'https://drive.google.com/thumbnail?id=' + encodeURIComponent(s.icon_drive_id) + '&sz=w400' : ''
  })).sort((a, b) => a.order - b.order);
}

/**
 * League numbers for the app's results screen: GET ?stats=1&replay=<id>&preset=<name>&mode=<standard:triples-1440p|vr|mine>
 * [&res=7680x1440&mon=3 for mine] [&cpu=<cpu name>] (or &screen=<board name> instead of mode) -> {ok, n, avg, best, values: [avg fps of each visible run], best_same_cpu,
 * scores, best_score, median_score, best_same_cpu_score}. Old runs count with their rescaled numbers.
 */
function stats_(p) {
  // the board comes from the run's test mode (and for "mine" its resolution and screen count), as results_ names it
  const board = p.screen || screen_(p.mode, p.res, p.mon);
  const rows = results_().filter(x => x.replay === p.replay && x.preset === p.preset && x.screen === board);
  const vals = rows.map(x => Number(x.avg)).filter(v => v > 0);
  const scores = rows.map(score_).filter(v => v > 0);
  const out = {ok: true, screen: board, n: vals.length, avg: vals.length ? round1_(vals.reduce((a, b) => a + b, 0) / vals.length) : null,
               best: vals.length ? round1_(Math.max.apply(null, vals)) : null, values: vals.map(round1_),
               scores: scores, best_score: scores.length ? Math.max.apply(null, scores) : null,
               median_score: scores.length ? scores.slice().sort((a, b) => a - b)[scores.length >> 1] : null};
  if (p.cpu) {
    const sameRows = rows.filter(x => String(x.cpu).trim() === String(p.cpu).trim());
    const same = sameRows.map(x => Number(x.avg)).filter(v => v > 0), sameS = sameRows.map(score_).filter(v => v > 0);
    out.best_same_cpu = same.length ? round1_(Math.max.apply(null, same)) : null;
    out.best_same_cpu_score = sameS.length ? Math.max.apply(null, sameS) : null;
  }
  return out;
}
function round1_(v) { return Math.round(v * 10) / 10; }

function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.scenes) return json_({scenes: scenes_()});
  if (p.stats) return json_(stats_(p));
  if (p.reports) return listReports_(p);
  if (p.login || p.code || p.error || p.login_status) return login_(p);
  return HtmlService.createHtmlOutputFromFile('Index')
    .setTitle('iRacing Benchmark leaderboard')
    .setFaviconUrl('https://raw.githubusercontent.com/stevencase243/iracing-benchmark/main/irbench/assets/icon_256.png')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}
