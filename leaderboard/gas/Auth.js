/**
 * Discord sign-in for the benchmark app (a desktop app cannot keep a client secret, so this script does the exchange).
 *
 *  1. The app makes a random state S and opens  <exec>?login=1&state=S  in the browser.
 *  2. That page sends the person to Discord (scope "identify"). Discord comes back to  <exec>?code=...&state=S.
 *  3. This script swaps the code for a Discord token, reads who they are, makes an app token T for them and
 *     keeps S -> T for 10 minutes. The page says "Signed in, you can close this tab".
 *  4. The app polls  <exec>?login_status=1&state=S  every 2 s and gets {ok, token, discord_id, name, avatar_url} once.
 *  5. Submissions carry "account": {"token": T, "pc_name": "..."}. doPost checks T; T itself is never stored with results.
 *
 * Setup (Project Settings > Script properties): DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET from the Discord developer
 * portal, where the redirect URL must be this web app's /exec URL exactly. REDIRECT_URI overrides that URL if needed.
 */
const ACCOUNTS = 'Accounts';
const ACCOUNT_COLS = ['Token hash', 'Discord ID', 'Username', 'Name', 'Avatar', 'Created', 'Last used'];
const EXEC_URL = 'https://script.google.com/macros/s/AKfycbxX83Roub5AEzdaUwTOd0lYsK1m1giKzUCViKhPf4UFwCi1FR4w_EOtkbaSRqiD81_Eaw/exec';

function authConfig_() {
  const p = PropertiesService.getScriptProperties();
  return {id: p.getProperty('DISCORD_CLIENT_ID'), secret: p.getProperty('DISCORD_CLIENT_SECRET'),
          redirect: p.getProperty('REDIRECT_URI') || EXEC_URL};
}

function accountsSheet_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(ACCOUNTS);
  if (!sh) {
    sh = ss.insertSheet(ACCOUNTS);
    sh.appendRow(ACCOUNT_COLS);
    sh.setFrozenRows(1);
  }
  return sh;
}

function hash_(s) {
  return Utilities.base64EncodeWebSafe(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, s));
}

/** The Discord account an app token belongs to, or null. */
function accountFor_(token) {
  if (!token || token.length < 20) return null;
  const sh = accountsSheet_(), last = sh.getLastRow();
  if (last < 2) return null;
  const h = hash_(token), rows = sh.getRange(2, 1, last - 1, ACCOUNT_COLS.length).getValues();
  const i = rows.findIndex(r => r[0] === h);
  if (i < 0) return null;
  sh.getRange(i + 2, 7).setValue(new Date());
  return {discord_id: String(rows[i][1]), username: rows[i][2], name: rows[i][3] || rows[i][2]};
}

function page_(title, body) {
  return HtmlService.createHtmlOutput(
    '<div style="font:15px/1.5 Inter,Segoe UI,system-ui,sans-serif;background:#0c0e12;color:#eef0f4;min-height:100vh;margin:-8px;' +
    'display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box">' +
    '<div style="max-width:420px;background:#161a21;border:1px solid #252b35;border-radius:12px;padding:28px;text-align:center">' +
    '<div style="font-size:12px;font-weight:700;letter-spacing:.2em;color:#ff5a1f">IRACING BENCHMARK</div>' +
    '<h2 style="margin:10px 0 8px;font-size:22px">' + title + '</h2>' + body + '</div></div>')
    .setTitle('iRacing Benchmark sign-in').addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function login_(p) {
  const cfg = authConfig_(), cache = CacheService.getScriptCache();
  const state = String(p.state || '');
  const okState = /^[A-Za-z0-9_-]{16,128}$/.test(state);

  // 4. the app polling for the result
  if (p.login_status) {
    if (!okState) return json_({ok: false, error: 'bad state'});
    const v = cache.get('login:' + state);
    if (!v) return json_({ok: false, pending: true});
    cache.remove('login:' + state);
    return json_(Object.assign({ok: true}, JSON.parse(v)));
  }
  if (!cfg.id || !cfg.secret) return page_('Sign-in is not set up yet', '<p style="color:#9aa2b1">The leaderboard owner still needs to add the Discord app settings.</p>');
  if (!okState) return page_('Something went wrong', '<p style="color:#9aa2b1">Start sign-in again from the benchmark app.</p>');

  // 1-2. send the person to Discord. Apps Script pages cannot redirect by themselves, so it is one click.
  if (p.login) {
    const url = 'https://discord.com/oauth2/authorize?response_type=code&scope=identify&prompt=none' +
      '&client_id=' + encodeURIComponent(cfg.id) + '&redirect_uri=' + encodeURIComponent(cfg.redirect) + '&state=' + encodeURIComponent(state);
    return page_('Sign in with Discord', '<p style="color:#9aa2b1">Your benchmark runs from every PC are tied to your Discord account. The app only reads your Discord name and picture.</p>' +
      '<a href="' + url + '" target="_top" style="display:inline-block;margin-top:10px;background:#5865f2;color:#fff;text-decoration:none;font-weight:600;padding:12px 22px;border-radius:8px">Continue with Discord</a>');
  }
  if (p.error) return page_('Sign-in cancelled', '<p style="color:#9aa2b1">You can close this tab and try again from the app.</p>');

  // 3. back from Discord with a code
  try {
    const tok = UrlFetchApp.fetch('https://discord.com/api/oauth2/token', {method: 'post', muteHttpExceptions: true,
      payload: {client_id: cfg.id, client_secret: cfg.secret, grant_type: 'authorization_code', code: String(p.code), redirect_uri: cfg.redirect}});
    if (tok.getResponseCode() !== 200) throw new Error('token ' + tok.getResponseCode());
    const access = JSON.parse(tok.getContentText()).access_token;
    const me = UrlFetchApp.fetch('https://discord.com/api/users/@me', {headers: {Authorization: 'Bearer ' + access}, muteHttpExceptions: true});
    if (me.getResponseCode() !== 200) throw new Error('user ' + me.getResponseCode());
    const u = JSON.parse(me.getContentText());
    const name = u.global_name || u.username;
    const avatar = u.avatar ? 'https://cdn.discordapp.com/avatars/' + u.id + '/' + u.avatar + '.png?size=128' : '';
    const token = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
    const lock = LockService.getScriptLock();
    lock.waitLock(20000);
    try { accountsSheet_().appendRow([hash_(token), String(u.id), u.username, name, avatar, new Date(), new Date()]); }
    finally { lock.releaseLock(); }
    cache.put('login:' + state, JSON.stringify({token: token, discord_id: String(u.id), name: name, username: u.username, avatar_url: avatar}), 600);
    return page_('Signed in as ' + String(name).replace(/[<>&"]/g, ''), '<p style="color:#9aa2b1">You can close this tab and go back to the benchmark app.</p>');
  } catch (err) {
    console.error('Discord sign-in failed: ' + err);
    return page_('Sign-in failed', '<p style="color:#9aa2b1">Discord did not answer as expected. Close this tab and try again from the app.</p>');
  }
}

/**
 * Run this once from the Apps Script editor (Run > setupSignIn) after adding the Script properties. It asks Google for
 * permission to call Discord, then reports whether the Discord settings are in place.
 */
function setupSignIn() {
  const cfg = authConfig_();
  const code = UrlFetchApp.fetch('https://discord.com/api/v10/gateway', {muteHttpExceptions: true}).getResponseCode();
  accountsSheet_();
  console.log('Discord reachable: ' + (code === 200 ? 'yes' : 'no (' + code + ')') +
              '. DISCORD_CLIENT_ID ' + (cfg.id ? 'set' : 'MISSING') + ', DISCORD_CLIENT_SECRET ' + (cfg.secret ? 'set' : 'MISSING') +
              '. Redirect URL to add in Discord: ' + cfg.redirect);
}
