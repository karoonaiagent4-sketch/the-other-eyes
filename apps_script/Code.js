/**
 * The Other Eyes — control plane on Google Apps Script (runs in Google's cloud as the owner).
 *
 * Jobs: send the daily approval email, read approval replies, serve the approval and dashboard
 * pages, queue and publish approved clips to YouTube and the Facebook Page, collect analytics,
 * and email the end-of-queue summary. State lives in the GitHub repo (state/*.json) so every
 * change is a commit = audit trail. ApprovalCore.js holds all decision logic (unit tested).
 *
 * Secrets: Script Properties (Project Settings > Script properties). Never in code.
 *   APPROVER_EMAIL, APPROVER_ALIASES (optional, comma-separated addresses treated as the same approver), GITHUB_REPO (owner/name), GITHUB_TOKEN (fine-grained: contents RW, actions RW on this repo only),
 *   HMAC_SECRET (random 32+ chars), WEBAPP_URL (the /exec URL after deploying),
 *   FB_PAGE_ID, FB_PAGE_TOKEN, DRIVE_FOLDER_ID, MODE ('test' | 'live')
 * Settings (editable, also via state/settings.json): EMAIL_TIME '17:00', POST_SLOTS '12:00,19:00,20:30', TTL_HOURS '36'
 */

var P = PropertiesService.getScriptProperties();
function prop(k, d) { var v = P.getProperty(k); return v === null ? d : v; }
function now() { return Date.now(); }

// ======================================================================= setup
function setup() {
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(10).create();
  ScriptApp.newTrigger('dailyAnalytics').timeBased().atHour(6).everyDays(1).inTimezone('Asia/Bangkok').create();
  if (!prop('HMAC_SECRET', null)) P.setProperty('HMAC_SECRET', Utilities.getUuid() + Utilities.getUuid());
  var miss = missingSetup();
  return 'triggers installed' + (miss.length ? '; still missing: ' + miss.join(', ') + ' (the system stays idle until they are set)' : '; ready');
}

// ======================================================================= GitHub state store
function gh(method, path, body) {
  var res = UrlFetchApp.fetch('https://api.github.com/repos/' + prop('GITHUB_REPO') + path, {
    method: method, muteHttpExceptions: true, contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + prop('GITHUB_TOKEN'), Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' },
    payload: body ? JSON.stringify(body) : null
  });
  var code = res.getResponseCode();
  if (code === 401 || code === 403) notifyReauth('GitHub', 'HTTP ' + code);
  return { code: code, json: code < 300 && res.getContentText() ? JSON.parse(res.getContentText()) : null, text: res.getContentText() };
}
function readJson(path, dflt) {
  var r = gh('get', '/contents/' + path);
  if (r.code === 404) return { data: dflt, sha: null };
  var txt = Utilities.newBlob(Utilities.base64Decode(r.json.content.replace(/\n/g, ''))).getDataAsString('UTF-8');
  return { data: JSON.parse(txt), sha: r.json.sha };
}
function writeJson(path, data, sha, message) {
  var r = gh('put', '/contents/' + path, {
    message: message, sha: sha || undefined,
    content: Utilities.base64Encode(JSON.stringify(data, null, 2), Utilities.Charset.UTF_8)
  });
  if (r.code === 409 || r.code === 422) throw new Error('STATE_CONFLICT');   // someone else wrote; retry next tick
  if (r.code >= 300) throw new Error('STATE_WRITE_FAILED ' + r.code + ' ' + r.text);
  return r.json.content.sha;
}
/** Run fn(state) under a script lock with optimistic concurrency on the repo file. */
function withState(message, fn) {
  var lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    var s = readJson('state/approvals.json', { requests: {}, approvals: {}, publish: {}, log: [], paused: false });
    var before = JSON.stringify(s.data);
    var out = fn(s.data);
    if (s.data.log && s.data.log.length > 2000) s.data.log = s.data.log.slice(-2000);
    if (s.sha && JSON.stringify(s.data) === before) return out;   // nothing changed: no commit
    writeJson('state/approvals.json', s.data, s.sha, message);
    return out;
  } finally { lock.releaseLock(); }
}

// ======================================================================= main loop
function missingSetup() {
  return ['APPROVER_EMAIL', 'GITHUB_REPO', 'GITHUB_TOKEN', 'DRIVE_FOLDER_ID', 'WEBAPP_URL'].filter(function (k) { return !prop(k, ''); });
}

function tick() {
  var miss = missingSetup();
  if (miss.length) { console.log('Not configured yet, skipping: ' + miss.join(', ')); return; }   // no emails, no API calls until setup is complete
  var errors = [];
  [expireStep, sendApprovalEmailIfDue, pollReplies, enqueueApproved, publishDue, cleanupPublished, summaryIfQueueDone].forEach(function (step) {
    try { step(); } catch (e) { errors.push(step.name + ': ' + e.message); console.error(step.name, e); }
  });
  if (errors.length) {
    console.warn(errors.join('\n'));
    var last = PropertiesService.getScriptProperties().getProperty('LAST_TICK_ERRORS');
    if (last !== errors.join('\n')) {   // record a new error once in the repo (state/approvals.json log) so it can be seen remotely
      PropertiesService.getScriptProperties().setProperty('LAST_TICK_ERRORS', errors.join('\n'));
      try { withState('tick errors', function (s) { s.log.push({ at: new Date().toISOString(), event: 'TICK_ERROR', errors: errors }); }); } catch (e) { console.error(e); }
    }
  }
}

function expireStep() {
  withState('expire requests', function (s) {
    var ex = ApprovalCore.expireRequests(s, now());
    ex.forEach(function (rid) { s.log.push({ at: new Date().toISOString(), event: 'HOLD', why: 'APPROVAL_EXPIRED', requestId: rid }); });
  });
}

// ======================================================================= approval email
function sendApprovalEmailIfDue(force) {   // force=true: send now regardless of email_time (manual test)
  var ready = readJson('state/ready.json', { stories: [] }).data;   // written by the worker after Review + Final QC
  var settings = readJson('config/settings.json', {}).data;
  var emailTime = (settings.email_time || prop('EMAIL_TIME', '17:00')).split(':');
  var bkk = new Date(now() + 7 * 3600e3);
  var dueToday = bkk.getUTCHours() > +emailTime[0] || (bkk.getUTCHours() === +emailTime[0] && bkk.getUTCMinutes() >= +emailTime[1]);
  if (!dueToday && force !== true) return;
  withState('approval request', function (s) {
    // stories that passed and are not already pending/approved for the same asset hash
    var todo = ready.stories.filter(function (st) {
      if (st.review !== 'PASS' || st.qc.youtube !== 'PASS' || st.qc.facebook !== 'PASS') return false;
      var ap = s.approvals[st.story_id];
      if (ap && ap.status === 'APPROVED' && ap.assetHash === st.asset_hash) return false;
      var pending = Object.keys(s.requests).some(function (rid) {
        var it = s.requests[rid].items[st.story_id];
        return s.requests[rid].status === 'ACTIVE' && it && it.status === 'PENDING' && it.assetHash === st.asset_hash;
      });
      return !pending;
    });
    if (!todo.length) return;
    s.previews = s.previews || {};
    todo.forEach(function (st) {
      st.previews = importPreviews(st);
      s.previews[st.story_id] = { assetHash: st.asset_hash, version: st.version, links: st.previews };   // kept for publishing + dashboard
    });
    var d = Utilities.formatDate(new Date(), 'Asia/Bangkok', 'yyyyMMdd');
    var rid = 'APR-' + d + '-' + (Object.keys(s.requests).filter(function (k) { return k.indexOf('APR-' + d) === 0; }).length + 1);
    var ttl = +(settings.approval_ttl_hours || prop('TTL_HOURS', '36'));
    var req = ApprovalCore.createRequest(s, {
      requestId: rid, batchId: 'B-' + d, now: now(), ttlHours: ttl, approver: prop('APPROVER_EMAIL'), approverAliases: prop('APPROVER_ALIASES', '').split(','),
      stories: todo.map(function (st) { return { storyId: st.story_id, assetVersion: st.version, assetHash: st.asset_hash, copyHash: st.copy_hash }; })
    });
    var slots = (settings.post_slots || prop('POST_SLOTS', '12:00,19:00')).split(',');
    var held = ready.stories.filter(function (st) { return todo.indexOf(st) < 0 && !(s.approvals[st.story_id] && s.approvals[st.story_id].status === 'APPROVED'); });
    var html = renderApprovalEmail(req, todo, held, slots);
    var subject = '[' + rid + '] ขออนุมัติคลิป ' + todo.map(function (t) { return t.story_id; }).join(', ') + ' — The Other Eyes';
    var plain = 'คำขออนุมัติ ' + rid + ': ' + todo.map(function (t) { return t.story_id + ' ' + t.title; }).join(' / ') +
      '\nตอบกลับอีเมลนี้ว่า "อนุมัติ" เพื่ออนุมัติทั้งชุด หรือ "แก้ <รหัสเรื่อง> หมายเหตุ" เพื่อส่งกลับไปแก้\nรายละเอียดและลิงก์พรีวิวอยู่ในเนื้อหา HTML ของอีเมลนี้';
    var msg = sendMimeMail(prop('APPROVER_EMAIL'), subject, html, plain);
    req.threadId = msg.getThread().getId();
    req.messageId = msg.getHeader('Message-ID');
    s.log.push({ at: new Date().toISOString(), event: 'EMAIL_SENT', requestId: rid, gmailMessageId: msg.getId(), threadId: req.threadId });
  });
}

// Approval emails are built as explicit MIME and sent with the Gmail API, instead of GmailApp.createDraft().send().
// Two approval emails (Dec 10 and Dec 12) reached the approver as raw MIME text: boundary, headers and base64 parts
// shown as the body. Here every header is plain ASCII (RFC 2047 encoded-words, folded under 78 chars), the
// boundary is declared in one top-level Content-Type, and both parts are base64 in 76-char lines.
function mimeWord_(text) {
  var chunks = [], cur = '';
  Array.from(String(text)).forEach(function (ch) {   // whole code points, never split a character
    if (Utilities.newBlob(cur + ch).getBytes().length > 42) { chunks.push(cur); cur = ''; }
    cur += ch;
  });
  if (cur) chunks.push(cur);
  return chunks.map(function (c) { return '=?UTF-8?B?' + Utilities.base64Encode(c, Utilities.Charset.UTF_8) + '?='; }).join('\r\n ');
}
function mimeBody_(text) { return Utilities.base64Encode(text, Utilities.Charset.UTF_8).replace(/.{1,76}/g, '$&\r\n'); }

function buildMime_(from, to, subject, html, plain) {
  var b = 'toe-' + Utilities.getUuid().replace(/-/g, '').slice(0, 24);
  var doc = '<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>' + html + '</body></html>';
  return [
    'From: ' + mimeWord_('The Other Eyes') + ' <' + from + '>',
    'To: ' + to,
    'Subject: ' + mimeWord_(subject),
    'MIME-Version: 1.0',
    'Content-Type: multipart/alternative; boundary="' + b + '"',
    '',
    '--' + b,
    'Content-Type: text/plain; charset=UTF-8',
    'Content-Transfer-Encoding: base64',
    '',
    mimeBody_(plain),
    '--' + b,
    'Content-Type: text/html; charset=UTF-8',
    'Content-Transfer-Encoding: base64',
    '',
    mimeBody_(doc),
    '--' + b + '--',
    ''
  ].join('\r\n');
}

/** Send one HTML email and return the sent GmailMessage (for thread id and Message-ID). */
function sendMimeMail(to, subject, html, plain) {
  var raw = buildMime_(Session.getEffectiveUser().getEmail(), to, subject, html, plain);
  var sent = Gmail.Users.Messages.send({ raw: Utilities.base64EncodeWebSafe(raw, Utilities.Charset.UTF_8) }, 'me');
  return GmailApp.getMessageById(sent.id);
}

/** Copy the worker's rendered files (GitHub Actions artifact) into a private Drive folder; return view links. */
function importPreviews(st) {
  var folder = DriveApp.getFolderById(prop('DRIVE_FOLDER_ID'));
  var out = {};
  ['16x9', '9x16'].forEach(function (a) {
    var art = st.artifacts[a];   // artifact id per aspect, each < 45 MB (Apps Script fetch limit 50 MB)
    // GitHub answers 302 to a signed storage URL; following it with our Authorization header makes the storage reject it,
    // so take the Location ourselves and fetch it without the token.
    var hop = UrlFetchApp.fetch('https://api.github.com/repos/' + prop('GITHUB_REPO') + '/actions/artifacts/' + art + '/zip',
      { headers: { Authorization: 'Bearer ' + prop('GITHUB_TOKEN'), Accept: 'application/vnd.github+json' }, muteHttpExceptions: true, followRedirects: false });
    var loc = hop.getHeaders()['Location'] || hop.getHeaders()['location'];
    if (hop.getResponseCode() !== 302 || !loc) throw new Error('artifact ' + art + ' HTTP ' + hop.getResponseCode() + ' ' + hop.getContentText().slice(0, 200));
    var res = UrlFetchApp.fetch(loc, { muteHttpExceptions: true });
    if (res.getResponseCode() >= 300) throw new Error('artifact ' + art + ' download HTTP ' + res.getResponseCode());
    var files = Utilities.unzip(res.getBlob().setContentType('application/zip'));
    var mp4 = files.filter(function (f) { return /\.mp4$/.test(f.getName()); })[0];
    var file = folder.createFile(mp4.setName(st.story_id + '_' + a + '_' + st.version + '.mp4'));
    // Not shared publicly: only the owner (and the approver if different) can open it.
    if (prop('APPROVER_EMAIL').toLowerCase() !== Session.getEffectiveUser().getEmail().toLowerCase()) file.addViewer(prop('APPROVER_EMAIL'));
    out[a] = { url: 'https://drive.google.com/file/d/' + file.getId() + '/view', driveId: file.getId() };
  });
  return out;
}

function link(action, rid, sid) {
  var tok = ApprovalCore.signToken(hmacB64, prop('HMAC_SECRET'), { r: rid, a: action, s: sid, exp: now() + 72 * 3600e3 });
  return prop('WEBAPP_URL') + '?view=review&t=' + encodeURIComponent(tok);
}
function hmacB64(secret, msg) { return Utilities.base64Encode(Utilities.computeHmacSha256Signature(msg, secret)); }

function renderApprovalEmail(req, stories, held, slots) {
  var t = HtmlService.createTemplateFromFile('Email');
  t.req = req; t.stories = stories; t.held = held;
  t.expires = ApprovalCore.bkkString(Date.parse(req.expiresAt));
  t.proposed = ApprovalCore.bkkString(ApprovalCore.nextSlot(now(), slots, 0));
  t.link = link; t.dateTh = Utilities.formatDate(new Date(), 'Asia/Bangkok', 'd MMM yyyy');
  return t.evaluate().getContent();
}

// ======================================================================= replies
function pollReplies() {
  var me = Session.getEffectiveUser().getEmail();
  withState('process approval replies', function (s) {
    s.seen = s.seen || {};
    Object.keys(s.requests).forEach(function (rid) {
      var r = s.requests[rid];
      if (!r.threadId || ['ACTIVE', 'EXPIRED'].indexOf(r.status) < 0) return;
      var th = GmailApp.getThreadById(r.threadId);
      if (!th) return;
      th.getMessages().forEach(function (m) {
        if (s.seen[m.getId()] || m.getHeader('Message-ID') === r.messageId) return;
        s.seen[m.getId()] = true;
        if (m.getPlainBody().indexOf(BOT_MARK) === 0) return;   // our own notices in the thread
        var headers = { 'Auto-Submitted': m.getHeader('Auto-Submitted'), 'X-Autoreply': m.getHeader('X-Autoreply'), 'Precedence': m.getHeader('Precedence') };
        if (ApprovalCore.isAutoReply(headers, m.getSubject())) { s.log.push({ at: new Date().toISOString(), event: 'IGNORED_AUTOREPLY', requestId: rid }); return; }
        var match = ApprovalCore.matchRequest(s, { inReplyTo: m.getHeader('In-Reply-To'), references: m.getHeader('References'), threadId: th.getId(), subject: m.getSubject() });
        var sentByAccount = /SENT/.test(Gmail_labelsOf(m));
        var v = ApprovalCore.verifySender({ from: m.getFrom(), approvers: ApprovalCore.approverList(r), authResults: m.getHeader('Authentication-Results'), sentByAccount: sentByAccount, accountEmail: me });
        if (!v.ok || !match.ok) { notice(r, 'ไม่ได้เปลี่ยนสถานะ: ' + (v.ok ? match.reason : v.reason) + ' กรุณาตอบกลับใหม่จากอีเมลผู้อนุมัติ'); s.log.push({ at: new Date().toISOString(), event: 'REPLY_REJECTED', requestId: rid, reason: v.ok ? match.reason : v.reason }); return; }
        var p = ApprovalCore.parseReply(m.getPlainBody());
        if (p.kind === 'AMBIGUOUS' || p.kind === 'NONE') { notice(r, 'คำตอบไม่ชัดเจน (' + p.reason + ') สถานะยังเหมือนเดิม ตอบ "อนุมัติ", "อนุมัติ STORY-001" หรือ "แก้ STORY-001 หมายเหตุ"'); return; }
        var res = ApprovalCore.applyDecision(s, { requestId: match.requestId, kind: p.kind, approve: p.approve, revise: p.revise, method: 'reply', actor: ApprovalCore.addrOf(m.getFrom()), now: now(), currentHashes: currentHashes() });
        confirmToApprover(r, res);
        dispatchRevisions(res, p.revise);
      });
    });
  });
}
function Gmail_labelsOf(m) {
  // GmailApp has no per-message labels; the Gmail advanced service does. Fallback: message from the account itself.
  try { return Gmail.Users.Messages.get('me', m.getId(), { format: 'minimal' }).labelIds.join(','); } catch (e) { return ''; }
}
function currentHashes() {
  var ready = readJson('state/ready.json', { stories: [] }).data, out = {};
  ready.stories.forEach(function (st) { out[st.story_id] = { assetHash: st.asset_hash, copyHash: st.copy_hash }; });
  return out;
}
var BOT_MARK = '[TOE-BOT]';
function notice(r, text) { GmailApp.getThreadById(r.threadId).reply(BOT_MARK + ' ' + text, { name: 'The Other Eyes' }); }
function confirmToApprover(r, res) {
  var lines = Object.keys(res.outcomes).map(function (k) { return k + ': ' + res.outcomes[k]; });
  if (res.error) lines.push('ERROR: ' + res.error);
  notice(r, 'บันทึกผลแล้ว (' + res.requestId + ')\n' + lines.join('\n'));
}
function dispatchRevisions(res, revise) {
  Object.keys(res.outcomes).forEach(function (sid) {
    if (res.outcomes[sid] === 'REVISION_REQUESTED')
      gh('post', '/dispatches', { event_type: 'revise', client_payload: { story_id: sid, note: (revise || {})[sid] || '' } });
  });
}

// ======================================================================= click approval web app
// Deploy: Execute as = Me, Who has access = Only myself. Google sign-in is therefore the identity check.
function doGet(e) {
  var view = (e.parameter.view || 'dashboard');
  if (view === 'review') {
    var v = ApprovalCore.verifyToken(hmacB64, prop('HMAC_SECRET'), e.parameter.t, now());
    var t = HtmlService.createTemplateFromFile('Review');
    t.tokenOk = v.ok; t.reason = v.reason || ''; t.token = e.parameter.t || '';
    t.payload = v.payload || {};
    t.state = v.ok ? readJson('state/approvals.json', {}).data.requests[v.payload.r] : null;
    t.ready = readJson('state/ready.json', { stories: [] }).data;
    // GET only renders. Nothing changes until the person presses Confirm (a POST via google.script.run).
    return t.evaluate().setTitle('The Other Eyes — Review').addMetaTag('viewport', 'width=device-width, initial-scale=1');
  }
  return HtmlService.createTemplateFromFile('Dashboard').evaluate().setTitle('The Other Eyes').addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function confirmDecision(token, note) {
  var v = ApprovalCore.verifyToken(hmacB64, prop('HMAC_SECRET'), token, now());
  if (!v.ok) return { error: v.reason };
  var actor = Session.getActiveUser().getEmail() || Session.getEffectiveUser().getEmail();
  return withState('click decision', function (s) {
    var p = v.payload, d = { requestId: p.r, method: 'click', actor: actor, now: now(), currentHashes: currentHashes() };
    if (p.a === 'APPROVE' && p.s === 'ALL') d.kind = 'APPROVE_ALL';
    else if (p.a === 'APPROVE') { d.kind = 'COMMANDS'; d.approve = [p.s]; d.revise = {}; }
    else { d.kind = 'COMMANDS'; d.approve = []; d.revise = {}; d.revise[p.s] = note || ''; }
    var res = ApprovalCore.applyDecision(s, d);
    dispatchRevisions(res, d.revise);
    return res;
  });
}

// ======================================================================= queue + publish
function enqueueApproved() {
  var settings = readJson('config/settings.json', {}).data;
  var slots = (settings.post_slots || prop('POST_SLOTS', '12:00,19:00')).split(',');
  var ready = readJson('state/ready.json', { stories: [] }).data;
  withState('enqueue approved', function (s) {
    ready.stories.forEach(function (st) {
      ['youtube', 'facebook'].forEach(function (pf) {
        var key = st.story_id + ':' + pf;
        if (s.publish[key]) return;
        ApprovalCore.enqueuePublish(s, st.story_id, pf, { now: now(), slots: slots, proposed: st.proposed_slot ? Date.parse(st.proposed_slot) : 0, assetHash: st.asset_hash, copyHash: st.copy_hash });
      });
    });
  });
}

function publishDue() {
  var mode = prop('MODE', 'test');
  var ready = readJson('state/ready.json', { stories: [] }).data;
  var byId = {}; ready.stories.forEach(function (st) { byId[st.story_id] = st; });
  withState('publish due', function (s) {
    if (s.paused) return;
    Object.keys(s.publish).forEach(function (key) {
      var q = s.publish[key];
      if (['QUEUED', 'UNCERTAIN', 'RETRY'].indexOf(q.status) < 0 || Date.parse(q.slot) > now()) return;
      var sid = key.split(':')[0], pf = key.split(':')[1], st = byId[sid];
      var ap = s.approvals[sid];
      if (!ap || ap.status !== 'APPROVED' || ap.assetHash !== st.asset_hash) { q.status = 'HOLD'; q.why = 'approval no longer valid'; return; }
      // Before any retry, look for an existing upload so a timeout never produces a double post.
      if (q.status !== 'QUEUED' && !wrongAccount(pf)) { var found = findExisting(pf, sid); if (found) { q.status = 'PUBLISHED'; q.platformId = found.id; q.url = found.url; return; } }
      if (q.attempts >= 3) { q.status = 'PUBLISH_FAILED'; return; }
      var pv = (s.previews || {})[sid];
      if (!pv || pv.assetHash !== st.asset_hash) { q.status = 'HOLD'; q.why = 'preview files missing or not the approved version'; return; }
      st.previews = pv.links;
      var wrong = wrongAccount(pf);
      if (wrong) { q.status = 'HOLD'; q.why = wrong; notifyReauth(pf === 'youtube' ? 'YouTube' : 'Facebook', wrong); return; }
      q.attempts++; q.status = 'UPLOADING';
      try {
        var r = pf === 'youtube' ? uploadYouTube(st, mode) : uploadFacebook(st, mode);
        q.platformId = r.id; q.url = r.url; q.status = r.verified ? (mode === 'live' ? 'PUBLISHED' : 'UPLOADED_PRIVATE') : 'UNCERTAIN';
        q.evidence = r.evidence;
      } catch (e) { q.status = 'RETRY'; q.error = String(e.message).slice(0, 300); }
      s.log.push({ at: new Date().toISOString(), event: 'PUBLISH_ATTEMPT', key: key, status: q.status, id: q.platformId || null });
    });
  });
}

// Owner, 2026-12-15: once a clip is posted, its preview files in Drive go, to save storage.
// Only after every platform reports PUBLISHED with a post id, and 24 h after the post (room to repost if a platform
// drops it in processing). Files go to Drive's trash, which Drive empties by itself after 30 days.
var CLEANUP_GRACE_MS = 24 * 3600e3;
function cleanupPublished() {
  withState('trash posted previews', function (s) {
    ApprovalCore.cleanupCandidates(s, now(), CLEANUP_GRACE_MS).forEach(function (sid) {
      var pv = s.previews[sid], trashed = [], gone = [];
      Object.keys(pv.links || {}).forEach(function (a) {
        var id = pv.links[a] && pv.links[a].driveId;
        if (!id) return;
        var f;
        try { f = DriveApp.getFileById(id); } catch (e) { gone.push(id); return; }   // already removed by hand
        if (!f.isTrashed()) f.setTrashed(true);
        trashed.push(id);
      });
      pv.cleaned = { at: new Date().toISOString(), trashed: trashed, missing: gone };
      s.log.push({ at: pv.cleaned.at, event: 'PREVIEW_TRASHED', storyId: sid, trashed: trashed, missing: gone });
    });
  });
}

// Refuse to publish unless the signed-in channel/Page is the brand one in config/settings.json.
// Returns null when it matches, otherwise a reason. Cached per run.
var ACCOUNT_CHECK_ = {};
function wrongAccount(pf) {
  if (pf in ACCOUNT_CHECK_) return ACCOUNT_CHECK_[pf];
  var ch = (readJson('config/settings.json', {}).data || {}).channels || {}, why = null;
  try {
    if (pf === 'youtube') {
      var want = ch.youtube_channel_id, me = ytApi('channels', { part: 'id,snippet', mine: true }).items || [];
      var got = me.length ? me[0].id : 'none';
      if (!want) why = 'youtube_channel_id missing in config/settings.json';
      else if (got !== want) why = 'YouTube is authorized as channel ' + got + ' (' + (me[0] ? me[0].snippet.title : '?') + '), expected ' + want + '. Re-authorize as the brand channel.';
    } else {
      var wantP = ch.facebook_graph_page_id, gotP = prop('FB_PAGE_ID');
      if (wantP && String(gotP) !== String(wantP)) why = 'FB_PAGE_ID ' + gotP + ' does not match facebook_graph_page_id ' + wantP;
    }
  } catch (e) { why = pf + ' account check failed: ' + String(e.message).slice(0, 200); }
  ACCOUNT_CHECK_[pf] = why;
  return why;
}

function driveBlob(st, aspect) { return DriveApp.getFileById(st.previews[aspect].driveId).getBlob(); }

function uploadYouTube(st, mode) {
  var c = st.copy.youtube;
  var res = {
    snippet: { title: c.title, description: c.description + '\n\n[' + st.story_id + ']', categoryId: '1', defaultLanguage: 'en' },
    status: { privacyStatus: mode === 'live' ? 'public' : 'private', selfDeclaredMadeForKids: false, containsSyntheticMedia: true }
  };
  var v = ytUpload(res, driveBlob(st, '16x9'));
  var chk = ytApi('videos', { part: 'status,processingDetails', id: v.id });   // verify on the platform itself
  var ok = chk.items && chk.items.length === 1;
  return { id: v.id, url: 'https://www.youtube.com/watch?v=' + v.id, verified: ok, evidence: ok ? chk.items[0].status : null };
}

function uploadFacebook(st, mode) {
  var page = prop('FB_PAGE_ID'), tok = prop('FB_PAGE_TOKEN'), G = 'https://graph.facebook.com/v24.0/';
  var start = JSON.parse(UrlFetchApp.fetch(G + page + '/video_reels', { method: 'post', payload: { upload_phase: 'start', access_token: tok } }).getContentText());
  if (!start.video_id) { notifyReauth('Facebook', JSON.stringify(start)); throw new Error('FB start failed'); }
  var blob = driveBlob(st, '9x16');
  UrlFetchApp.fetch('https://rupload.facebook.com/video-upload/v24.0/' + start.video_id, {
    method: 'post', payload: blob.getBytes(), contentType: 'application/octet-stream',
    headers: { Authorization: 'OAuth ' + tok, offset: '0', file_size: String(blob.getBytes().length) }
  });
  var fin = JSON.parse(UrlFetchApp.fetch(G + page + '/video_reels', { method: 'post', payload: {
    upload_phase: 'finish', video_id: start.video_id, access_token: tok,
    video_state: mode === 'live' ? 'PUBLISHED' : 'DRAFT', description: st.copy.facebook.description + '\n[' + st.story_id + ']', is_ai_generated: 'true' } }).getContentText());
  var chk = JSON.parse(UrlFetchApp.fetch(G + start.video_id + '?fields=status,permalink_url&access_token=' + tok, { muteHttpExceptions: true }).getContentText());
  return { id: start.video_id, url: chk.permalink_url ? 'https://www.facebook.com' + chk.permalink_url : null, verified: !!(fin.success && chk.status), evidence: chk.status || fin };
}

function findExisting(pf, sid) {
  if (pf === 'youtube') {
    var ch = ytApi('channels', { part: 'contentDetails', mine: true }).items[0];
    var up = ytApi('playlistItems', { part: 'snippet', playlistId: ch.contentDetails.relatedPlaylists.uploads, maxResults: 25 });
    var hit = (up.items || []).filter(function (i) { return i.snippet.description.indexOf('[' + sid + ']') >= 0; })[0];
    return hit ? { id: hit.snippet.resourceId.videoId, url: 'https://www.youtube.com/watch?v=' + hit.snippet.resourceId.videoId } : null;
  }
  var r = JSON.parse(UrlFetchApp.fetch('https://graph.facebook.com/v24.0/' + prop('FB_PAGE_ID') + '/video_reels?fields=id,description,permalink_url&limit=25&access_token=' + prop('FB_PAGE_TOKEN'), { muteHttpExceptions: true }).getContentText());
  var h = (r.data || []).filter(function (v) { return (v.description || '').indexOf('[' + sid + ']') >= 0; })[0];
  return h ? { id: h.id, url: h.permalink_url } : null;
}

function summaryIfQueueDone() {
  withState('summary', function (s) {
    var today = Utilities.formatDate(new Date(), 'Asia/Bangkok', 'yyyy-MM-dd');
    if ((s.summarySent || {})[today]) return;
    var keys = Object.keys(s.publish).filter(function (k) { return Utilities.formatDate(new Date(s.publish[k].slot), 'Asia/Bangkok', 'yyyy-MM-dd') === today; });
    if (!keys.length) return;
    var open = keys.filter(function (k) { return ['QUEUED', 'UPLOADING', 'RETRY', 'UNCERTAIN'].indexOf(s.publish[k].status) >= 0; });
    if (open.length) return;
    var body = 'สรุปคิวโพสต์ ' + today + '\n\n' + keys.map(function (k) {
      var q = s.publish[k]; return k + ' — ' + q.status + (q.url ? ' ' + q.url : '') + (q.error ? ' (สาเหตุ: ' + q.error + ')' : '') + (q.why ? ' (สาเหตุ: ' + q.why + ')' : '');
    }).join('\n');
    GmailApp.sendEmail(prop('APPROVER_EMAIL'), '[The Other Eyes] สรุปผลโพสต์ ' + today, body);
    s.summarySent = s.summarySent || {}; s.summarySent[today] = true;
  });
}

// ======================================================================= dashboard API
function getDashboardData() {
  var st = readJson('state/approvals.json', {}).data;
  return { approvals: st, ready: readJson('state/ready.json', { stories: [] }).data, pipeline: readJson('state/pipeline.json', {}).data,
    quota: readJson('state/quota.json', {}).data, experiments: readJson('state/experiments.json', {}).data, mode: prop('MODE', 'test'),
    learning: readJson('knowledge/status.json', null).data };   // learning loop (worker/learn.py); scores there come only from review files
}
/** Owner decision on a learning proposal. Only records approved/rejected; the next nightly learning run applies an
 *  approved one to knowledge/playbook.json as a new version (rollback: run the learn workflow with "rollback N"). */
function decideLearningProposal(id, decision) {
  if (['approved', 'rejected'].indexOf(decision) < 0) throw new Error('decision must be approved or rejected');
  var lock = LockService.getScriptLock(); lock.waitLock(30000);
  try {
    var f = readJson('knowledge/proposals.json', { items: [] });
    var p = (f.data.items || []).filter(function (x) { return x.id === id; })[0];
    if (!p) throw new Error('proposal not found: ' + id);
    if (p.status !== 'pending') return p;
    p.status = decision; p.decided_at = Utilities.formatDate(new Date(), 'Asia/Bangkok', 'yyyy-MM-dd');
    p.decided_by = Session.getActiveUser().getEmail() ? 'owner (dashboard)' : 'dashboard';
    writeJson('knowledge/proposals.json', f.data, f.sha, 'learning proposal ' + id + ' ' + decision + ' (dashboard)');
    return p;
  } finally { lock.releaseLock(); }
}
function setPaused(paused) {
  return withState(paused ? 'PAUSE publishing queue' : 'resume publishing queue', function (s) { s.paused = !!paused; return s.paused; });
}

// ======================================================================= analytics
function dailyAnalytics() {
  var st = readJson('state/approvals.json', {}).data, out = { collected_at: new Date().toISOString(), youtube: {}, facebook: {} };
  Object.keys(st.publish || {}).forEach(function (k) {
    var q = st.publish[k]; if (q.status !== 'PUBLISHED') return;
    try {
      if (/:youtube$/.test(k)) {
        var r = ytApi('https://youtubeanalytics.googleapis.com/v2/reports', { ids: 'channel==MINE', startDate: '2026-01-01', endDate: Utilities.formatDate(new Date(), 'UTC', 'yyyy-MM-dd'),
          metrics: 'views,averageViewDuration,averageViewPercentage', filters: 'video==' + q.platformId });
        out.youtube[k] = r.rows || [];
      } else {
        out.facebook[k] = JSON.parse(UrlFetchApp.fetch('https://graph.facebook.com/v24.0/' + q.platformId + '/video_insights?access_token=' + prop('FB_PAGE_TOKEN'), { muteHttpExceptions: true }).getContentText());
      }
    } catch (e) { out[k] = { error: e.message }; }
  });
  var cur = readJson('state/analytics.json', { days: [] });
  cur.data.days.push(out);
  writeJson('state/analytics.json', cur.data, cur.sha, 'analytics ' + out.collected_at);
}

function notifyReauth(service, detail) {
  var c = CacheService.getScriptCache();
  if (c.get('reauth-' + service)) return;
  c.put('reauth-' + service, '1', 6 * 3600);
  GmailApp.sendEmail(prop('APPROVER_EMAIL'), '[The Other Eyes] ต้องอนุญาตสิทธิ์ ' + service + ' ใหม่', service + ' ปฏิเสธการเข้าถึง: ' + detail + '\nงานเผยแพร่ที่เกี่ยวข้องถูกพักไว้จนกว่าจะอนุญาตใหม่');
}
function include(name) { return HtmlService.createHtmlOutputFromFile(name).getContent(); }

// Run from the editor after re-authorizing: logs which YouTube channel and Facebook Page this script posts to.
function checkPublishAccounts() {
  ACCOUNT_CHECK_ = {};
  var yt = ytApi('channels', { part: 'id,snippet', mine: true }).items || [];
  Logger.log('YouTube channel: ' + (yt[0] ? yt[0].id + ' ' + yt[0].snippet.title : 'none'));
  Logger.log('YouTube check: ' + (wrongAccount('youtube') || 'OK'));
  Logger.log('Facebook check: ' + (wrongAccount('facebook') || 'OK'));
}

// ======================================================================= YouTube grant
// YouTube uses its own OAuth grant, made by picking the brand channel in Google's chooser.
// The script's own authorization stays on the owner's Google account (Gmail, Drive, triggers),
// which posts to the owner's personal channel, so it is never used for YouTube.
// Script Properties: YT_CLIENT_ID, YT_CLIENT_SECRET (from the Google Cloud OAuth client), YT_REFRESH_TOKEN (set by ytAuthCallback).
var YT_SCOPES = 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly';
function qs_(o) { return Object.keys(o).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(o[k]); }).join('&'); }
function ytRedirectUri() { return 'https://script.google.com/macros/d/' + ScriptApp.getScriptId() + '/usercallback'; }

// Run from the editor: logs the link to open (valid 1 hour). Pick "The Other Eyes" in the channel chooser.
function ytAuthUrl() {
  if (!prop('YT_CLIENT_ID')) throw new Error('Set YT_CLIENT_ID and YT_CLIENT_SECRET in Script Properties first');
  var state = ScriptApp.newStateToken().withMethod('ytAuthCallback').withTimeout(3600).createToken();
  var url = 'https://accounts.google.com/o/oauth2/v2/auth?' + qs_({ client_id: prop('YT_CLIENT_ID'), redirect_uri: ytRedirectUri(),
    response_type: 'code', scope: YT_SCOPES, access_type: 'offline', prompt: 'select_account consent', state: state });
  Logger.log(url);
  return url;
}

function ytAuthCallback(e) {
  var out = function (t) { return HtmlService.createHtmlOutput('<p style="font:16px sans-serif">' + String(t).replace(/[<>&]/g, '') + '</p>'); };
  if (!e.parameter.code) return out('Not connected: ' + (e.parameter.error || 'no code'));
  var r = JSON.parse(UrlFetchApp.fetch('https://oauth2.googleapis.com/token', { method: 'post', muteHttpExceptions: true, payload: {
    code: e.parameter.code, client_id: prop('YT_CLIENT_ID'), client_secret: prop('YT_CLIENT_SECRET'), redirect_uri: ytRedirectUri(), grant_type: 'authorization_code' } }).getContentText());
  if (!r.refresh_token) return out('Not connected: ' + (r.error_description || r.error || 'no refresh token'));
  P.setProperty('YT_REFRESH_TOKEN', r.refresh_token);
  CacheService.getScriptCache().put('yt_access_token', r.access_token, 3000);
  ACCOUNT_CHECK_ = {};
  var me = (ytApi('channels', { part: 'id,snippet', mine: true }).items || [])[0];
  var wrong = wrongAccount('youtube');
  return out('YouTube connected to: ' + (me ? me.snippet.title + ' (' + me.id + ')' : 'no channel') +
    (wrong ? '. This is NOT The Other Eyes. Open the link again and pick The Other Eyes. Uploads stay on hold until then.' : '. Correct channel. You can close this page.'));
}

function ytToken() {
  var c = CacheService.getScriptCache(), t = c.get('yt_access_token');
  if (t) return t;
  if (!prop('YT_REFRESH_TOKEN')) throw new Error('YouTube not connected: run ytAuthUrl() and pick The Other Eyes');
  var r = JSON.parse(UrlFetchApp.fetch('https://oauth2.googleapis.com/token', { method: 'post', muteHttpExceptions: true, payload: {
    client_id: prop('YT_CLIENT_ID'), client_secret: prop('YT_CLIENT_SECRET'), refresh_token: prop('YT_REFRESH_TOKEN'), grant_type: 'refresh_token' } }).getContentText());
  if (!r.access_token) { notifyReauth('YouTube', r.error_description || r.error || 'token refresh failed'); throw new Error('YouTube token refresh failed: ' + (r.error || '?')); }
  c.put('yt_access_token', r.access_token, Math.max(60, (r.expires_in || 3600) - 300));
  return r.access_token;
}

function ytApi(path, params) {
  var base = /^https:/.test(path) ? path : 'https://www.googleapis.com/youtube/v3/' + path;
  var res = UrlFetchApp.fetch(base + '?' + qs_(params || {}), { headers: { Authorization: 'Bearer ' + ytToken() }, muteHttpExceptions: true });
  var body = JSON.parse(res.getContentText() || '{}');
  if (res.getResponseCode() >= 300) throw new Error('YouTube ' + path + ' ' + res.getResponseCode() + ': ' + JSON.stringify(body.error || body).slice(0, 200));
  return body;
}

// Resumable upload in two requests: metadata, then the file itself.
function ytUpload(resource, blob) {
  var auth = { Authorization: 'Bearer ' + ytToken() };
  var init = UrlFetchApp.fetch('https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', {
    method: 'post', contentType: 'application/json; charset=UTF-8', payload: JSON.stringify(resource), muteHttpExceptions: true,
    headers: { Authorization: auth.Authorization, 'X-Upload-Content-Type': 'video/mp4' } });
  var h = init.getHeaders(), loc = h.Location || h.location;
  if (init.getResponseCode() >= 300 || !loc) throw new Error('YouTube upload start ' + init.getResponseCode() + ': ' + init.getContentText().slice(0, 200));
  var up = UrlFetchApp.fetch(loc, { method: 'put', contentType: 'video/mp4', payload: blob.getBytes(), headers: auth, muteHttpExceptions: true });
  var v = JSON.parse(up.getContentText() || '{}');
  if (up.getResponseCode() >= 300 || !v.id) throw new Error('YouTube upload ' + up.getResponseCode() + ': ' + up.getContentText().slice(0, 200));
  return v;
}

// One-off, run 2026-12-09: re-upload STORY-006/007 after their copies on the personal channel were deleted.
function requeueWrongChannelYouTube() {
  return withState('requeue STORY-006/007 YouTube for The Other Eyes channel', function (s) {
    ['STORY-006', 'STORY-007'].forEach(function (sid) {
      var k = sid + ':youtube', q = s.publish[k]; if (!q) return;
      q.wrong_channel_copy = { platformId: q.platformId || null, url: q.url || null, note: 'uploaded to personal channel by mistake; deleted by owner' };
      delete q.platformId; delete q.url; delete q.evidence; delete q.error; delete q.why;
      q.status = 'QUEUED'; q.attempts = 0;
      s.log.push({ at: new Date().toISOString(), event: 'REQUEUE_BRAND_CHANNEL', key: k, status: 'QUEUED', id: null });
    });
    return Object.keys(s.publish).filter(function (k) { return /STORY-00[67]:youtube/.test(k); }).map(function (k) { return k + ' ' + s.publish[k].status; });
  });
}
