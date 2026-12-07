// Run: node --test tests/approver_alias.test.js
// Owner rule: replies/approvals from an alias address count as the primary approver.
const test = require('node:test');
const assert = require('node:assert');
const C = require('../apps_script/ApprovalCore.js');
const PRIMARY = 'approver.new@gmail.com', OLD = 'approver.old@gmail.com';
const T0 = Date.parse('2026-12-07T02:00:00Z'), H = 3600e3;
const hashes = { 'STORY-002': { assetHash: 'a2', copyHash: 'c2' } };
const GMAIL_PASS = d => `mx.google.com; dkim=pass header.i=@${d} header.s=20230601; spf=pass; dmarc=pass (p=NONE) header.from=${d}`;
function fresh() {
  const s = {};
  C.createRequest(s, { requestId: 'APR-20261207-1', batchId: 'B', now: T0, ttlHours: 36, approver: PRIMARY, approverAliases: [OLD],
    stories: [{ storyId: 'STORY-002', assetVersion: 'v1', ...hashes['STORY-002'] }] });
  return s;
}
test('reply from the old address is accepted and recorded as the primary approver', () => {
  const s = fresh(), r = s.requests['APR-20261207-1'];
  const v = C.verifySender({ from: 'Karoon <' + OLD + '>', approvers: C.approverList(r), authResults: GMAIL_PASS('gmail.com') });
  assert.strictEqual(v.ok, true);
  const res = C.applyDecision(s, { requestId: r.requestId, kind: 'APPROVE_ALL', method: 'reply', actor: OLD, now: T0 + H, currentHashes: hashes });
  assert.strictEqual(res.outcomes['STORY-002'], 'APPROVED');
  assert.strictEqual(s.approvals['STORY-002'].approver, PRIMARY);
  assert.strictEqual(s.approvals['STORY-002'].sentFrom, OLD);
});
test('Gmail dot/plus variants of the primary are the same mailbox', () => {
  const s = fresh(), r = s.requests['APR-20261207-1'];
  assert.strictEqual(C.verifySender({ from: 'approvernew+x@gmail.com', approvers: C.approverList(r), authResults: GMAIL_PASS('gmail.com') }).ok, true);
});
test('any other address is still refused, even with valid DKIM', () => {
  const s = fresh(), r = s.requests['APR-20261207-1'];
  assert.strictEqual(C.verifySender({ from: 'someone@gmail.com', approvers: C.approverList(r), authResults: GMAIL_PASS('gmail.com') }).reason, 'NOT_APPROVER');
  const res = C.applyDecision(s, { requestId: r.requestId, kind: 'APPROVE_ALL', method: 'reply', actor: 'someone@gmail.com', now: T0 + H, currentHashes: hashes });
  assert.strictEqual(res.error, 'NOT_APPROVER');
});
test('alias without DKIM/DMARC pass is refused (spoofed From)', () => {
  const s = fresh(), r = s.requests['APR-20261207-1'];
  assert.strictEqual(C.verifySender({ from: OLD, approvers: C.approverList(r), authResults: 'mx.google.com; dkim=fail; dmarc=fail header.from=gmail.com' }).ok, false);
});
