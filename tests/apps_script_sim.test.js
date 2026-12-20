// End-to-end simulation of the Apps Script control plane with in-memory fakes of Google, GitHub,
// YouTube and Facebook. Proves the wiring of Code.js (not the real services).  node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const vm = require('vm'), fs = require('fs'), path = require('path'), crypto = require('crypto');

const OWNER = 'owner@example.com';
function makeWorld(startIso) {
  const W = { now: Date.parse(startIso), files: {}, sent: [], threads: {}, uploads: { yt: [], fb: [] }, dispatches: [], drive: {}, rawMime: [] };
  const put = (p, obj) => { W.files[p] = { content: Buffer.from(JSON.stringify(obj)).toString('base64'), sha: crypto.randomUUID() }; };
  const get = p => W.files[p] && JSON.parse(Buffer.from(W.files[p].content, 'base64').toString());
  W.put = put; W.get = get;
  const props = { APPROVER_EMAIL: OWNER, GITHUB_REPO: 'me/the-other-eyes', GITHUB_TOKEN: 't', HMAC_SECRET: 'secret', WEBAPP_URL: 'https://script.google.com/x/exec', FB_PAGE_ID: 'PAGE', FB_PAGE_TOKEN: 'fbt', DRIVE_FOLDER_ID: 'F', MODE: 'test', YT_CLIENT_ID: 'cid', YT_CLIENT_SECRET: 'cs', YT_REFRESH_TOKEN: 'rt' };
  let mid = 0;
  const mkMsg = (from, body, subject, extra = {}) => {
    const id = 'm' + (++mid);
    return { id, from, body, subject, headers: { 'Message-ID': `<${id}@mail>`, ...extra.headers }, labels: extra.labels || ['INBOX'],
      getId: () => id, getFrom: () => from, getPlainBody: () => body, getSubject: () => subject,
      getHeader: h => (extra.headers || {})[h] || (h === 'Message-ID' ? `<${id}@mail>` : ''), getThread: () => W.threads[extra.thread] };
  };
  const newThread = () => { const t = { id: 'th' + (++mid), msgs: [] }; t.getId = () => t.id; t.getMessages = () => t.msgs;
    t.reply = text => { const m = mkMsg(OWNER, text, 'Re', { thread: t.id, labels: ['SENT'] }); t.msgs.push(m); W.sent.push({ to: OWNER, subject: 'reply', body: text }); }; W.threads[t.id] = t; return t; };
  W.reply = (threadId, from, body, extra = {}) => { const t = W.threads[threadId]; const first = t.msgs[0];
    t.msgs.push(mkMsg(from, body, 'Re: ' + first.subject, { thread: threadId, headers: { 'In-Reply-To': first.getHeader('Message-ID'), ...extra.headers }, labels: extra.labels })); };
  const resp = (code, obj, headers = {}) => ({ getResponseCode: () => code, getHeaders: () => headers, getContentText: () => (obj === undefined ? '' : JSON.stringify(obj)), getBlob: () => ({ ...obj, setContentType() { return this; } }) });
  const ctx = {
    console, JSON, Math, Object, Array, String, Number, Buffer, encodeURIComponent,
    Date: class extends Date { constructor(...a) { a.length ? super(...a) : super(W.now); } static now() { return W.now; } static parse(s) { return Date.parse(s); } static UTC(...a) { return Date.UTC(...a); } },
    PropertiesService: { getScriptProperties: () => ({ getProperty: k => (k in props ? props[k] : null), setProperty: (k, v) => { props[k] = v; } }) },
    LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
    CacheService: { getScriptCache: () => ({ get: () => null, put() {} }) },
    Session: { getEffectiveUser: () => ({ getEmail: () => OWNER }), getActiveUser: () => ({ getEmail: () => W.activeUser ?? OWNER }) },
    Utilities: {
      Charset: { UTF_8: 'utf8' },
      base64Encode: (s) => Buffer.from(typeof s === 'string' ? s : Buffer.from(s)).toString('base64'),
      base64Decode: (s) => [...Buffer.from(s, 'base64')],
      newBlob: (bytes) => ({ getDataAsString: () => Buffer.from(bytes).toString('utf8'), getBytes: () => [...Buffer.from(bytes)] }),
      base64EncodeWebSafe: (s) => Buffer.from(s, 'utf8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_'),
      computeHmacSha256Signature: (msg, key) => [...crypto.createHmac('sha256', key).update(msg).digest()],
      formatDate: (d, tz, f) => { const b = new Date(d.getTime() + 7 * 3600e3).toISOString(); return f === 'yyyyMMdd' ? b.slice(0, 10).replace(/-/g, '') : b.slice(0, 10); },
      unzip: blob => [{ getName: () => blob.name, setName(n) { this.n = n; return this; } }],
      getUuid: () => crypto.randomUUID()
    },
    UrlFetchApp: { fetch: (url, o = {}) => {
      const m = url.match(/api\.github\.com\/repos\/[^/]+\/[^/]+(\/.*)$/);
      if (m) {
        const p = m[1];
        if (p.startsWith('/contents/')) {
          const fp = p.slice(10);
          if ((o.method || 'get') === 'get') return W.files[fp] ? resp(200, { content: W.files[fp].content, sha: W.files[fp].sha }) : resp(404, {});
          const body = JSON.parse(o.payload);
          if (W.files[fp] && body.sha !== W.files[fp].sha) return resp(409, {});
          W.files[fp] = { content: body.content, sha: crypto.randomUUID() }; return resp(200, { content: { sha: W.files[fp].sha } });
        }
        if (p === '/dispatches') { W.dispatches.push(JSON.parse(o.payload)); return resp(204); }
        if (p.includes('/actions/artifacts/')) {   // like GitHub: 302 to signed storage; must be fetched without the token
          if (o.followRedirects !== false) return resp(400, { error: 'auth header forwarded to storage' });
          return resp(302, undefined, { Location: 'https://storage.example/sas/' + p.split('/')[3] });
        }
      }
      if (url.startsWith('https://storage.example/sas/')) {
        if (o.headers && o.headers.Authorization) return resp(400, {});
        return resp(200, { name: url.split('/').pop() + '.mp4' });
      }
      if (url.startsWith('https://oauth2.googleapis.com/token')) return resp(200, { access_token: 'AT', expires_in: 3600 });
      if (url.startsWith('https://www.googleapis.com/upload/youtube/v3/videos')) { W.lastYt = JSON.parse(o.payload); return resp(200, {}, { Location: 'https://upload.example/session' }); }
      if (url === 'https://upload.example/session') { W.uploads.yt.push(W.lastYt); return resp(200, { id: 'YT' + W.uploads.yt.length }); }
      if (url.startsWith('https://www.googleapis.com/youtube/v3/videos')) return resp(200, { items: [{ status: { uploadStatus: 'uploaded', privacyStatus: W.lastYt.status.privacyStatus } }] });
      if (url.startsWith('https://www.googleapis.com/youtube/v3/channels')) return resp(200, { items: [{ id: W.ytChannel || 'UCbrand', snippet: { title: 'Ch' }, contentDetails: { relatedPlaylists: { uploads: 'UU' } } }] });
      if (url.startsWith('https://www.googleapis.com/youtube/v3/playlistItems')) return resp(200, { items: [] });
      if (url.includes('graph.facebook.com') && url.includes('video_reels') && o.payload && o.payload.upload_phase === 'start') return resp(200, { video_id: 'FBV' + (W.uploads.fb.length + 1), upload_url: 'x' });
      if (url.includes('rupload.facebook.com')) { W.uploads.fb.push(url.split('/').pop()); return resp(200, { success: true }); }
      if (url.includes('graph.facebook.com') && o.payload && o.payload.upload_phase === 'finish') { W.lastFbState = o.payload.video_state; return resp(200, { success: true }); }
      if (url.includes('graph.facebook.com') && url.includes('fields=status')) return resp(200, { status: { video_status: 'ready' }, permalink_url: '/reel/1' });
      return resp(200, { data: [] });
    } },
    GmailApp: {
      createDraft: (to, subject, body, opts) => ({ send: () => { const t = newThread(); const m = mkMsg(OWNER, body, subject, { thread: t.id, labels: ['SENT'] }); t.msgs.push(m); W.sent.push({ to, subject, html: opts.htmlBody }); return m; } }),
      getThreadById: id => W.threads[id], getMessageById: id => Object.values(W.threads).flatMap(t => t.msgs).find(m => m.id === id), sendEmail: (to, subject, body) => W.sent.push({ to, subject, body })
    },
    Gmail: { Users: { Messages: {
      get: (u, id) => ({ labelIds: Object.values(W.threads).flatMap(t => t.msgs).find(m => m.id === id).labels }),
      send: (res, u) => {   // parse the raw MIME like a mail client would
        const raw = Buffer.from(res.raw.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8');
        W.rawMime.push(raw);
        const [head, body] = [raw.slice(0, raw.indexOf('\r\n\r\n')), raw.slice(raw.indexOf('\r\n\r\n') + 4)];
        const H = {}; head.replace(/\r\n /g, ' ').split('\r\n').forEach(l => { const i = l.indexOf(':'); H[l.slice(0, i)] = l.slice(i + 2); });
        const dec = v => v.replace(/=\?UTF-8\?B\?([^?]*)\?=\s*/g, (m, b) => Buffer.from(b, 'base64').toString('utf8'));
        const b = H['Content-Type'].match(/boundary="([^"]+)"/)[1];
        const parts = body.split('--' + b).slice(1, -1).map(p => { const i = p.indexOf('\r\n\r\n'); return { h: p.slice(0, i), text: Buffer.from(p.slice(i + 4).replace(/\s+/g, ''), 'base64').toString('utf8') }; });
        const html = parts.find(p => /text\/html/.test(p.h)).text, plain = parts.find(p => /text\/plain/.test(p.h)).text;
        const t = newThread(); const m = mkMsg(OWNER, plain, dec(H.Subject), { thread: t.id, labels: ['SENT'] }); t.msgs.push(m);
        W.sent.push({ to: H.To, subject: dec(H.Subject), html }); return { id: m.id, threadId: t.id };
      } } } },
    HtmlService: { createTemplateFromFile: () => ({ evaluate() { return { getContent: () => '<html>approval</html>' }; } }) },
    DriveApp: { getFolderById: () => ({ createFile: b => { const id = 'D' + Object.keys(W.drive).length; W.drive[id] = b; return { getId: () => id, addViewer() {} }; } }), getFileById: id => { if (W.missing && W.missing.includes(id)) throw new Error('not found'); return { getBlob: () => ({ getBytes: () => [1, 2, 3] }), isTrashed: () => !!(W.trashed && W.trashed.includes(id)), setTrashed: v => { if (v) (W.trashed = W.trashed || []).push(id); } }; } },
    ScriptApp: { getScriptId: () => 'SID' },
  };
  vm.createContext(ctx);
  for (const f of ['ApprovalCore.js', 'Code.js']) vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'apps_script', f), 'utf8'), ctx, { filename: f });
  W.ctx = ctx;
  put('config/settings.json', { email_time: '17:00', post_slots: '19:00,20:30', approval_ttl_hours: 36, channels: { youtube_channel_id: 'UCbrand' } });
  const story = (id, ah) => ({ story_id: id, title: 'T ' + id, synopsis_th: 'ย่อ', version: 'v1', asset_hash: ah, copy_hash: 'c-' + id, review: 'PASS',
    review_by_file: { '16x9': 'PASS', '9x16': 'PASS' }, qc: { youtube: 'PASS', facebook: 'PASS' }, artifacts: { '16x9': 11, '9x16': 12 },
    copy: { youtube: { title: 'YT ' + id, description: 'd' }, facebook: { description: 'f' } } });
  put('state/ready.json', { stories: [story('STORY-001', 'a1'), story('STORY-002', 'a2')] });
  W.story = story;
  return W;
}

test('simulated day: email, reply approval, forged reply, click approval, duplicate, test-mode upload, no double post, summary', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');            // 17:05 Bangkok, after the 17:00 email time
  W.ctx.tick();
  let st = W.get('state/approvals.json');
  const rid = Object.keys(st.requests)[0];
  assert.match(rid, /^APR-20261206-1$/);
  assert.strictEqual(W.sent.filter(s => s.html).length, 1, 'one approval email');
  assert.strictEqual(Object.keys(W.drive).length, 4, 'four private previews in Drive');
  W.ctx.tick();
  assert.strictEqual(W.sent.filter(s => s.html).length, 1, 'no second email for the same assets');

  // forged reply from another address: nothing changes, a notice goes back
  W.reply(st.requests[rid].threadId, 'Mallory <mallory@evil.test>', 'APPROVE', { headers: { 'Authentication-Results': 'dkim=pass header.i=@evil.test; dmarc=pass header.from=evil.test' } });
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.deepStrictEqual(st.approvals, {});

  // the owner replies from their own signed-in mailbox (SENT label): approve STORY-001 only
  W.reply(st.requests[rid].threadId, OWNER, 'อนุมัติ STORY-001\n\nOn Sat wrote:\n> อนุมัติ', { labels: ['SENT'] });
  W.ctx.tick(); W.ctx.tick();                              // second tick must not reprocess the bot's own notice
  st = W.get('state/approvals.json');
  assert.strictEqual(st.approvals['STORY-001'].method, 'reply');
  assert.strictEqual(st.requests[rid].items['STORY-002'].status, 'PENDING');

  // click approval for STORY-002: GET renders only, the signed POST confirm changes state
  const tok = W.ctx.ApprovalCore.signToken((k, m) => crypto.createHmac('sha256', k).update(m).digest('base64'), 'secret', { r: rid, a: 'APPROVE', s: 'STORY-002', exp: W.now + 3600e3 });
  const res = W.ctx.confirmDecision(tok, '');
  assert.strictEqual(res.outcomes['STORY-002'], 'APPROVED');
  assert.strictEqual(W.ctx.confirmDecision(tok, '').outcomes['STORY-002'], 'DUPLICATE_NO_CHANGE');
  W.activeUser = 'someone@else.test';
  assert.strictEqual(W.ctx.confirmDecision(tok, '').error, 'NOT_APPROVER');
  W.activeUser = undefined;

  // queue: both stories x both platforms, slot 19:00 Bangkok
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.deepStrictEqual(Object.keys(st.publish).sort(), ['STORY-001:facebook', 'STORY-001:youtube', 'STORY-002:facebook', 'STORY-002:youtube']);
  assert.strictEqual(W.uploads.yt.length, 0, 'nothing uploads before the slot');
  W.now = Date.parse('2026-12-06T13:31:00Z');               // 20:31 Bangkok, after both slots (one clip per slot)
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.strictEqual(W.uploads.yt.length, 2); assert.strictEqual(W.uploads.fb.length, 2);
  assert.strictEqual(W.lastYt.status.privacyStatus, 'private', 'test mode uploads YouTube as private');
  assert.strictEqual(W.lastFbState, 'DRAFT', 'test mode leaves Facebook reels as drafts');
  assert.ok(Object.values(st.publish).every(q => q.status === 'UPLOADED_PRIVATE' && q.platformId));
  W.ctx.tick(); W.ctx.tick();
  assert.strictEqual(W.uploads.yt.length + W.uploads.fb.length, 4, 'no double upload on later ticks');
  assert.ok(W.sent.some(s => /สรุปผลโพสต์/.test(s.subject || '')), 'summary email after the queue ends');
});

test('asset changed after approval: queued item cancelled, pause stops publishing', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');
  W.ctx.tick();
  let st = W.get('state/approvals.json'); const rid = Object.keys(st.requests)[0];
  W.reply(st.requests[rid].threadId, OWNER, 'APPROVE', { labels: ['SENT'] });
  W.ctx.tick();
  W.ctx.setPaused(true);
  W.now = Date.parse('2026-12-06T13:31:00Z');
  W.ctx.tick();
  assert.strictEqual(W.uploads.yt.length + W.uploads.fb.length, 0, 'paused queue uploads nothing');
  // file re-rendered after approval: publishing refuses the stale approval
  W.put('state/ready.json', { stories: [W.story('STORY-001', 'a1-v2'), W.story('STORY-002', 'a2')] });
  W.ctx.setPaused(false);
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.strictEqual(st.publish['STORY-001:youtube'].status, 'HOLD');
  assert.strictEqual(W.uploads.yt.filter(r => r.snippet.title === 'YT STORY-001').length, 0);
  assert.strictEqual(W.uploads.yt.filter(r => r.snippet.title === 'YT STORY-002').length, 1);
});

test('expired request: approval refused and story parked', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');
  W.ctx.tick();
  let st = W.get('state/approvals.json'); const rid = Object.keys(st.requests)[0];
  W.now += 37 * 3600e3;
  W.reply(st.requests[rid].threadId, OWNER, 'APPROVE', { labels: ['SENT'] });
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.strictEqual(st.requests[rid].status, 'EXPIRED');
  assert.deepStrictEqual(st.approvals, {});
});

test('wrong YouTube channel: upload held, nothing posted, owner alerted', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');
  W.ytChannel = 'UCpersonal';
  W.ctx.tick();
  let st = W.get('state/approvals.json'); const rid = Object.keys(st.requests)[0];
  W.reply(st.requests[rid].threadId, OWNER, 'APPROVE', { labels: ['SENT'] });
  W.ctx.tick();
  W.now = Date.parse('2026-12-06T13:31:00Z');
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.strictEqual(W.uploads.yt.length, 0, 'no upload to the wrong channel');
  assert.strictEqual(st.publish['STORY-001:youtube'].status, 'HOLD');
  assert.match(st.publish['STORY-001:youtube'].why, /UCpersonal/);
  assert.strictEqual(W.uploads.fb.length, 2, 'Facebook unaffected');
});

test('YouTube not connected: held, never falls back to the script owner account', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');
  W.ctx.PropertiesService.getScriptProperties().setProperty('YT_REFRESH_TOKEN', null);
  W.ctx.tick();
  let st = W.get('state/approvals.json'); const rid = Object.keys(st.requests)[0];
  W.reply(st.requests[rid].threadId, OWNER, 'APPROVE', { labels: ['SENT'] });
  W.ctx.tick();
  W.now = Date.parse('2026-12-06T13:31:00Z');
  W.ctx.tick();
  st = W.get('state/approvals.json');
  assert.strictEqual(W.uploads.yt.length, 0);
  assert.strictEqual(st.publish['STORY-001:youtube'].status, 'HOLD');
  assert.match(st.publish['STORY-001:youtube'].why, /not connected/);
});

test('approval email is well-formed MIME: ASCII headers, declared boundary, folded encoded-word subject', () => {
  const W = makeWorld('2026-12-06T10:05:00Z');
  W.ctx.tick();
  assert.strictEqual(W.rawMime.length, 1);
  const raw = W.rawMime[0];
  assert.ok(/^[\x00-\x7f]*$/.test(raw), 'raw message is pure ASCII');
  assert.ok(raw.split('\r\n').every(l => l.length <= 78), 'no line over 78 chars');
  assert.ok(!/\r(?!\n)|(?<!\r)\n/.test(raw), 'CRLF line endings only');
  const head = raw.slice(0, raw.indexOf('\r\n\r\n'));
  assert.match(head, /^Content-Type: multipart\/alternative; boundary="toe-[0-9a-f]+"$/m);
  assert.match(head, /^MIME-Version: 1\.0$/m);
  const sent = W.sent.find(s => s.html);
  assert.match(sent.subject, /^\[APR-20261206-1\] ขออนุมัติคลิป STORY-001, STORY-002 — The Other Eyes$/);
  assert.match(sent.html, /^<!DOCTYPE html><html><head><meta charset="UTF-8">/);
  assert.match(sent.html, /<body><html>approval<\/html><\/body>/, 'rendered template is the HTML part');
});

test('posted clips: Drive previews trashed only after both platforms are PUBLISHED and 24 h have passed', () => {
  const W = makeWorld('2026-12-15T12:00:00Z');
  const pv = (n) => ({ assetHash: 'h' + n, version: 'v1', links: { '16x9': { url: 'u', driveId: 'A' + n }, '9x16': { url: 'u', driveId: 'B' + n } } });
  const q = (status, slot, extra = {}) => ({ status, slot, attempts: 1, platformId: status === 'PUBLISHED' || status === 'UPLOADED_PRIVATE' ? 'P' : undefined, ...extra });
  W.put('state/approvals.json', { requests: {}, approvals: {}, log: [], paused: false,
    previews: { 'CX-001': pv(1), 'CX-002': pv(2), 'CX-003': pv(3), 'CX-004': pv(4), 'CX-005': pv(5) },
    publish: {
      'CX-001:youtube': q('PUBLISHED', '2026-12-13T05:00:00Z'), 'CX-001:facebook': q('PUBLISHED', '2026-12-13T05:30:00Z'),   // posted 2 days ago: trash
      'CX-002:youtube': q('PUBLISHED', '2026-12-15T05:00:00Z'), 'CX-002:facebook': q('PUBLISHED', '2026-12-15T05:30:00Z'),   // posted today: keep (grace)
      'CX-003:youtube': q('PUBLISHED', '2026-12-13T05:00:00Z'), 'CX-003:facebook': q('RETRY', '2026-12-13T05:30:00Z'),       // Facebook not posted: keep
      'CX-004:youtube': q('UPLOADED_PRIVATE', '2026-12-13T05:00:00Z'), 'CX-004:facebook': q('UPLOADED_PRIVATE', '2026-12-13T05:30:00Z'),   // test mode: keep
      'CX-005:youtube': q('PUBLISHED', '2026-12-13T05:00:00Z'), 'CX-005:facebook': q('PUBLISHED', '2026-12-13T05:30:00Z'),   // file already gone by hand
    } });
  W.missing = ['B5'];
  W.ctx.cleanupPublished();
  assert.deepStrictEqual((W.trashed || []).sort(), ['A1', 'A5', 'B1']);
  let st = W.get('state/approvals.json');
  assert.ok(st.previews['CX-001'].cleaned && st.previews['CX-005'].cleaned);
  assert.deepStrictEqual(st.previews['CX-005'].cleaned.missing, ['B5']);
  assert.ok(!st.previews['CX-002'].cleaned && !st.previews['CX-003'].cleaned && !st.previews['CX-004'].cleaned);
  assert.strictEqual(st.log.filter(e => e.event === 'PREVIEW_TRASHED').length, 2);
  W.ctx.cleanupPublished();                                  // second run: nothing new, no repeat
  assert.strictEqual(W.trashed.length, 3);
  W.now = Date.parse('2026-12-16T06:00:00Z');                // a day later CX-002 goes too
  W.ctx.cleanupPublished();
  assert.deepStrictEqual(W.trashed.slice(3).sort(), ['A2', 'B2']);
});
