// Run: node --test tests/approval.test.js
const test = require('node:test');
const assert = require('node:assert');
const crypto = require('crypto');
const C = require('../apps_script/ApprovalCore.js');

const hmac = (secret, msg) => crypto.createHmac('sha256', secret).update(msg).digest('base64');
const APPROVER = 'owner@example.com';
const T0 = Date.parse('2026-12-06T02:00:00Z'); // 09:00 Bangkok
const H = 3600e3;
const hashes = { 'STORY-001': { assetHash: 'a1', copyHash: 'c1' }, 'STORY-002': { assetHash: 'a2', copyHash: 'c2' } };

function fresh() {
  const s = {};
  C.createRequest(s, {
    requestId: 'APR-20261206-1', batchId: 'B-20261206', now: T0, ttlHours: 24, approver: APPROVER,
    stories: [{ storyId: 'STORY-001', assetVersion: 'v1', ...hashes['STORY-001'] }, { storyId: 'STORY-002', assetVersion: 'v1', ...hashes['STORY-002'] }]
  });
  s.requests['APR-20261206-1'].messageId = '<apr-20261206-1@toe>';
  s.requests['APR-20261206-1'].threadId = 'thread-1';
  return s;
}
const decide = (s, p, extra = {}) => C.applyDecision(s, { requestId: 'APR-20261206-1', method: 'reply', actor: APPROVER, now: T0 + H, currentHashes: hashes, ...p, ...extra });

test('reply: approve one story only', () => {
  const s = fresh();
  const p = C.parseReply('อนุมัติ STORY-001\n\nOn Sat, Dec 6, 2026 at 9:00 AM The Other Eyes wrote:\n> อนุมัติ STORY-002');
  assert.deepStrictEqual(p.approve, ['STORY-001']);
  const r = decide(s, p);
  assert.strictEqual(r.outcomes['STORY-001'], 'APPROVED');
  assert.strictEqual(s.requests['APR-20261206-1'].items['STORY-002'].status, 'PENDING');
  assert.strictEqual(s.approvals['STORY-001'].assetHash, 'a1');
});

test('reply: APPROVE whole batch', () => {
  const s = fresh();
  const p = C.parseReply('APPROVE\n\n--\nKaroon\nSent from my iPhone');
  assert.strictEqual(p.kind, 'APPROVE_ALL');
  const r = decide(s, p);
  assert.deepStrictEqual(r.outcomes, { 'STORY-001': 'APPROVED', 'STORY-002': 'APPROVED' });
  assert.strictEqual(s.requests['APR-20261206-1'].status, 'CLOSED');
});

test('reply: revise with note keeps other story pending', () => {
  const s = fresh();
  const p = C.parseReply('แก้ STORY-002 ช็อตเปิดมืดเกินไป\nเพิ่มเสียงลมให้ชัดขึ้น');
  assert.strictEqual(p.revise['STORY-002'], 'ช็อตเปิดมืดเกินไป\nเพิ่มเสียงลมให้ชัดขึ้น');
  const r = decide(s, p);
  assert.strictEqual(r.outcomes['STORY-002'], 'REVISION_REQUESTED');
  assert.strictEqual(s.requests['APR-20261206-1'].items['STORY-001'].status, 'PENDING');
});

test('reply: ambiguous replies change nothing', () => {
  for (const body of ['ok ดูแล้ว', 'อนุมัติ STORY-001\nแก้ STORY-001 เสียงดัง', 'APPROVE\nแก้ STORY-002 x', 'ไม่แน่ใจ']) {
    const p = C.parseReply(body);
    assert.strictEqual(p.kind, 'AMBIGUOUS', body);
  }
});

test('reply: quoted original email is ignored', () => {
  assert.strictEqual(C.parseReply('> APPROVE\n> STORY-001').kind, 'NONE');
  assert.strictEqual(C.newReplyText('อนุมัติ\nเมื่อ ส. 6 ธ.ค. 2026 09:00 The Other Eyes เขียนว่า:\n> แก้ STORY-001'), 'อนุมัติ');
});

test('sender: wrong address is rejected', () => {
  const v = C.verifySender({ from: 'Mallory <mallory@evil.test>', approver: APPROVER, authResults: 'dkim=pass header.i=@evil.test; dmarc=pass header.from=evil.test' });
  assert.strictEqual(v.ok, false); assert.strictEqual(v.reason, 'NOT_APPROVER');
  const s = fresh();
  assert.strictEqual(decide(s, C.parseReply('APPROVE'), { actor: 'mallory@evil.test' }).error, 'NOT_APPROVER');
  assert.strictEqual(s.requests['APR-20261206-1'].items['STORY-001'].status, 'PENDING');
});

test('sender: spoofed From without DKIM/DMARC pass is rejected', () => {
  const v = C.verifySender({ from: APPROVER, approver: APPROVER, authResults: 'dkim=fail; spf=softfail; dmarc=fail header.from=example.com' });
  assert.strictEqual(v.ok, false); assert.strictEqual(v.reason, 'UNVERIFIED_SENDER');
});

test('sender: accepted with DKIM+DMARC pass, or when sent by the signed-in approver account', () => {
  assert.ok(C.verifySender({ from: `Owner <${APPROVER}>`, approver: APPROVER, authResults: 'mx.google.com; dkim=pass header.i=@example.com header.s=s1; spf=pass; dmarc=pass (p=NONE) header.from=example.com' }).ok);
  assert.ok(C.verifySender({ from: APPROVER, approver: APPROVER, sentByAccount: true, accountEmail: APPROVER }).ok);
});

test('auto-replies are ignored', () => {
  assert.ok(C.isAutoReply({ 'Auto-Submitted': 'auto-replied' }, 'Re: x'));
  assert.ok(C.isAutoReply({}, 'Out of Office: away'));
  assert.ok(C.isAutoReply({}, 'ตอบกลับอัตโนมัติ: ไม่อยู่'));
  assert.ok(!C.isAutoReply({ 'Auto-Submitted': 'no' }, 'Re: [APR-20261206-1]'));
});

test('matching: reply must map to exactly one live request', () => {
  const s = fresh();
  assert.deepStrictEqual(C.matchRequest(s, { inReplyTo: '<apr-20261206-1@toe>', subject: 'Re: [APR-20261206-1] ...' }), { ok: true, requestId: 'APR-20261206-1' });
  assert.strictEqual(C.matchRequest(s, { inReplyTo: '<other@x>', threadId: 'nope' }).ok, false);
});

test('expired request: approval refused, story stays on hold', () => {
  const s = fresh();
  const r = decide(s, C.parseReply('APPROVE'), { now: T0 + 25 * H });
  assert.strictEqual(r.error, 'EXPIRED');
  assert.strictEqual(s.requests['APR-20261206-1'].status, 'EXPIRED');
  assert.ok(!s.approvals || !s.approvals['STORY-001']);
});

test('duplicate reply / double click does not re-approve or double-queue', () => {
  const s = fresh();
  decide(s, C.parseReply('APPROVE STORY-001'));
  const r2 = decide(s, C.parseReply('APPROVE STORY-001'), { method: 'click' });
  assert.strictEqual(r2.outcomes['STORY-001'], 'DUPLICATE_NO_CHANGE');
  const o = { now: T0 + H, slots: ['12:00', '19:00'], assetHash: 'a1', copyHash: 'c1' };
  assert.ok(C.enqueuePublish(s, 'STORY-001', 'youtube', o).ok);
  const again = C.enqueuePublish(s, 'STORY-001', 'youtube', o);
  assert.strictEqual(again.ok, false); assert.strictEqual(again.reason, 'ALREADY_QUEUED');
  s.publish['STORY-001:youtube'].status = 'PUBLISHED';
  assert.strictEqual(C.enqueuePublish(s, 'STORY-001', 'youtube', o).reason, 'ALREADY_PUBLISHED');
});

test('file changed before decision: approval refused, needs new request', () => {
  const s = fresh();
  const cur = { ...hashes, 'STORY-001': { assetHash: 'a1-v2', copyHash: 'c1' } };
  const r = decide(s, C.parseReply('APPROVE STORY-001'), { currentHashes: cur });
  assert.strictEqual(r.outcomes['STORY-001'], 'ASSET_CHANGED_NEEDS_NEW_REQUEST');
  assert.ok(!s.approvals || !s.approvals['STORY-001']);
});

test('file changed after approval: approval revoked, queue cancelled, new request required', () => {
  const s = fresh();
  decide(s, C.parseReply('APPROVE'));
  C.enqueuePublish(s, 'STORY-001', 'youtube', { now: T0 + H, slots: ['19:00'], assetHash: 'a1', copyHash: 'c1' });
  assert.ok(C.onAssetChanged(s, 'STORY-001', 'a1-v2', 'c1', T0 + 2 * H));
  assert.strictEqual(s.approvals['STORY-001'].status, 'REVOKED_ASSET_CHANGED');
  assert.strictEqual(s.publish['STORY-001:youtube'].status, 'CANCELLED_ASSET_CHANGED');
  assert.strictEqual(C.enqueuePublish(s, 'STORY-001', 'facebook', { now: T0 + 2 * H, slots: ['19:00'], assetHash: 'a1-v2', copyHash: 'c1' }).reason, 'NO_VALID_APPROVAL');
  // STORY-002 is unaffected
  assert.strictEqual(s.approvals['STORY-002'].status, 'APPROVED');
});

test('click: signed link verifies, tampering and expiry are refused', () => {
  const tok = C.signToken(hmac, 'k', { r: 'APR-20261206-1', a: 'APPROVE', s: 'STORY-001', exp: T0 + 24 * H });
  assert.ok(C.verifyToken(hmac, 'k', tok, T0 + H).ok);
  assert.strictEqual(C.verifyToken(hmac, 'k', tok, T0 + 25 * H).reason, 'EXPIRED');
  assert.strictEqual(C.verifyToken(hmac, 'other-key', tok, T0 + H).reason, 'BAD_SIGNATURE');
  const forged = C.signToken(hmac, 'k', { r: 'APR-20261206-1', a: 'APPROVE', s: 'ALL', exp: T0 + 24 * H }).split('.')[0] + '.' + tok.split('.')[1];
  assert.strictEqual(C.verifyToken(hmac, 'k', forged, T0 + H).reason, 'BAD_SIGNATURE');
});

test('queue: missed proposed slot moves to next configured slot; pause stops queueing', () => {
  const s = fresh();
  decide(s, C.parseReply('APPROVE'));
  const proposed = Date.parse('2026-12-06T05:00:00Z'); // 12:00 BKK
  const now = Date.parse('2026-12-06T06:30:00Z');      // 13:30 BKK, missed it
  const r = C.enqueuePublish(s, 'STORY-002', 'facebook', { now, proposed, slots: ['12:00', '19:00'], assetHash: 'a2', copyHash: 'c2' });
  assert.ok(r.ok && r.moved);
  assert.strictEqual(C.bkkString(r.slot), '2026-12-06 19:00 (Asia/Bangkok)');
  s.paused = true;
  assert.strictEqual(C.enqueuePublish(s, 'STORY-002', 'youtube', { now, slots: ['19:00'], assetHash: 'a2', copyHash: 'c2' }).reason, 'QUEUE_PAUSED');
});

test('new request for a story supersedes the old pending item', () => {
  const s = fresh();
  C.createRequest(s, { requestId: 'APR-20261206-2', batchId: 'B2', now: T0 + H, ttlHours: 24, approver: APPROVER,
    stories: [{ storyId: 'STORY-002', assetVersion: 'v2', assetHash: 'a2b', copyHash: 'c2' }] });
  assert.strictEqual(s.requests['APR-20261206-1'].items['STORY-002'].status, 'SUPERSEDED');
  const r = decide(s, C.parseReply('APPROVE STORY-002'));
  assert.strictEqual(r.outcomes['STORY-002'], 'SUPERSEDED_NEEDS_NEW_REQUEST');
});

test('cleanupCandidates: only stories posted on both platforms past the grace period, not cleaned, same file', () => {
  const now = Date.parse('2026-12-15T12:00:00Z');
  const P = (slot, ah = 'h') => ({ status: 'PUBLISHED', slot, platformId: 'x', assetHash: ah });
  const s = { previews: { A: { assetHash: 'h' }, B: { assetHash: 'h', cleaned: { at: 'x' } }, C: { assetHash: 'h' }, D: { assetHash: 'other' }, E: { assetHash: 'h' } },
    publish: { 'A:youtube': P('2026-12-13T05:00:00Z'), 'A:facebook': P('2026-12-13T05:30:00Z'),
      'B:youtube': P('2026-12-13T05:00:00Z'), 'B:facebook': P('2026-12-13T05:30:00Z'),
      'C:youtube': P('2026-12-13T05:00:00Z'),
      'D:youtube': P('2026-12-13T05:00:00Z'), 'D:facebook': P('2026-12-13T05:30:00Z'),
      'E:youtube': P('2026-12-13T05:00:00Z'), 'E:facebook': { status: 'PUBLISHED', slot: '2026-12-13T05:30:00Z' } } };
  assert.deepStrictEqual(C.cleanupCandidates(s, now, 24 * H), ['A']);
  assert.deepStrictEqual(C.cleanupCandidates({}, now, 24 * H), []);
});

test('one clip per slot: the second approved story takes the next free slot on each platform', () => {
  const s = fresh();
  decide(s, C.parseReply('APPROVE'));
  const o2 = (sid, h) => ({ now: T0 + H, slots: ['18:50', '19:00'], assetHash: h, copyHash: 'c' + sid.slice(-1) });
  const a = C.enqueuePublish(s, 'STORY-001', 'youtube', o2('STORY-001', 'a1'));
  const b = C.enqueuePublish(s, 'STORY-002', 'youtube', o2('STORY-002', 'a2'));
  const c = C.enqueuePublish(s, 'STORY-001', 'facebook', o2('STORY-001', 'a1'));
  assert.ok(a.ok && b.ok && c.ok);
  assert.strictEqual(b.slot - a.slot, 10 * 60e3, 'STORY-002 at 19:00, ten minutes after STORY-001 at 18:50');
  assert.strictEqual(c.slot, a.slot, 'the other platform has its own slots');
});
