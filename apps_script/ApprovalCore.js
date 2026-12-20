/**
 * ApprovalCore — pure approval logic shared by Apps Script (runtime) and Node (tests).
 * No I/O here: callers pass state, time, headers and an HMAC function.
 *
 * State shape (stored as JSON in the GitHub repo state/approvals.json, audited by git history):
 * {
 *   requests: { [requestId]: { requestId, batchId, createdAt, expiresAt, approver, status, messageId, threadId,
 *                               items: { [storyId]: { assetVersion, assetHash, copyHash, status, note } } } },
 *   approvals: { [storyId]: { requestId, assetVersion, assetHash, copyHash, approver, at, method, status } },
 *   publish: { ["STORY-001:youtube"]: { status, slot, attempts, platformId, url } },
 *   log: [ { at, event, ... } ]
 * }
 */
var ApprovalCore = (function () {
  var BKK_OFFSET_MIN = 7 * 60; // Asia/Bangkok has no DST
  var STORY_RE = /\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d{3,}\b/gi;   // STORY-001, ANT-TEST-001, ...

  function nowIso(now) { return new Date(now).toISOString(); }
  function log(state, now, event, data) {
    state.log = state.log || [];
    var e = { at: nowIso(now), event: event };
    for (var k in (data || {})) e[k] = data[k];
    state.log.push(e);
    return e;
  }

  // ---------------------------------------------------------------- tokens (click approval)
  function b64url(s) { return s.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); }
  /** hmac(secret, message) -> base64 string; injected so Apps Script and Node can both supply it. */
  function signToken(hmac, secret, payload) {
    var body = b64url(encodeB64(JSON.stringify(payload)));
    return body + '.' + b64url(hmac(secret, body));
  }
  function verifyToken(hmac, secret, token, now) {
    if (!token || token.indexOf('.') < 0) return { ok: false, reason: 'MALFORMED' };
    var parts = token.split('.');
    var expect = b64url(hmac(secret, parts[0]));
    if (!constEq(expect, parts[1])) return { ok: false, reason: 'BAD_SIGNATURE' };
    var payload;
    try { payload = JSON.parse(decodeB64(parts[0])); } catch (e) { return { ok: false, reason: 'MALFORMED' }; }
    if (!payload.exp || now > payload.exp) return { ok: false, reason: 'EXPIRED', payload: payload };
    return { ok: true, payload: payload };
  }
  function constEq(a, b) {
    if (a.length !== b.length) return false;
    var r = 0; for (var i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
    return r === 0;
  }
  function encodeB64(s) {
    if (typeof Utilities !== 'undefined') return Utilities.base64Encode(s, Utilities.Charset.UTF_8);
    return Buffer.from(s, 'utf8').toString('base64');
  }
  function decodeB64(s) {
    s = s.replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '=';
    if (typeof Utilities !== 'undefined') return Utilities.newBlob(Utilities.base64Decode(s)).getDataAsString('UTF-8');
    return Buffer.from(s, 'base64').toString('utf8');
  }

  // ---------------------------------------------------------------- requests
  /** Gmail ignores dots and +tags in the local part, so compare canonical forms. */
  function canonAddr(a) {
    a = String(a || '').trim().toLowerCase();
    var m = a.match(/^([^@]+)@(gmail\.com|googlemail\.com)$/);
    return m ? m[1].split('+')[0].replace(/\./g, '') + '@gmail.com' : a;
  }

  /** r.approver is the primary identity; r.approverAliases are addresses the owner says are the same person. */
  function approverList(r) {
    return [r.approver].concat(r.approverAliases || []).map(canonAddr);
  }

  function createRequest(state, opts) {
    state.requests = state.requests || {};
    var items = {};
    opts.stories.forEach(function (s) {
      // a new request for a story supersedes any older active request item for it
      supersedeStory(state, s.storyId, opts.now, 'NEW_REQUEST');
      items[s.storyId] = { assetVersion: s.assetVersion, assetHash: s.assetHash, copyHash: s.copyHash, status: 'PENDING' };
    });
    var req = {
      requestId: opts.requestId, batchId: opts.batchId, createdAt: nowIso(opts.now),
      expiresAt: nowIso(opts.now + opts.ttlHours * 3600e3), approver: opts.approver.toLowerCase(),
      approverAliases: (opts.approverAliases || []).map(function (a) { return String(a).trim().toLowerCase(); }).filter(Boolean),
      status: 'ACTIVE', items: items, messageId: null, threadId: null
    };
    state.requests[req.requestId] = req;
    log(state, opts.now, 'REQUEST_CREATED', { requestId: req.requestId, stories: Object.keys(items) });
    return req;
  }

  function supersedeStory(state, storyId, now, why) {
    Object.keys(state.requests || {}).forEach(function (rid) {
      var r = state.requests[rid];
      var it = r.items[storyId];
      if (it && it.status === 'PENDING') {
        it.status = 'SUPERSEDED';
        log(state, now, 'ITEM_SUPERSEDED', { requestId: rid, storyId: storyId, why: why });
      }
      refreshRequestStatus(r);
    });
  }

  function refreshRequestStatus(r) {
    if (r.status !== 'ACTIVE') return;
    var pending = Object.keys(r.items).filter(function (s) { return r.items[s].status === 'PENDING'; });
    if (!pending.length) r.status = 'CLOSED';
  }

  function expireRequests(state, now) {
    var out = [];
    Object.keys(state.requests || {}).forEach(function (rid) {
      var r = state.requests[rid];
      if (r.status === 'ACTIVE' && now > Date.parse(r.expiresAt)) {
        r.status = 'EXPIRED';
        Object.keys(r.items).forEach(function (s) { if (r.items[s].status === 'PENDING') r.items[s].status = 'EXPIRED'; });
        log(state, now, 'REQUEST_EXPIRED', { requestId: rid });
        out.push(rid);
      }
    });
    return out;
  }

  /** Called whenever a rendered file or the post copy for a story changes. */
  function onAssetChanged(state, storyId, newAssetHash, newCopyHash, now) {
    supersedeStory(state, storyId, now, 'ASSET_CHANGED');
    var ap = (state.approvals || {})[storyId];
    if (ap && ap.status === 'APPROVED' && (ap.assetHash !== newAssetHash || ap.copyHash !== newCopyHash)) {
      ap.status = 'REVOKED_ASSET_CHANGED';
      // pull it out of the publish queue unless already live
      ['youtube', 'facebook'].forEach(function (p) {
        var q = (state.publish || {})[storyId + ':' + p];
        if (q && (q.status === 'QUEUED')) { q.status = 'CANCELLED_ASSET_CHANGED'; }
      });
      log(state, now, 'APPROVAL_REVOKED', { storyId: storyId, reason: 'asset or copy changed after approval' });
      return true;
    }
    return false;
  }

  // ---------------------------------------------------------------- replies
  var QUOTE_MARKERS = [
    /^On .+wrote:\s*$/i, /^เมื่อ .+เขียนว่า:?\s*$/, /^-{2,}\s*Original Message\s*-{2,}/i,
    /^-{2,}\s*Forwarded message/i, /^From:\s.+/i, /^จาก:\s.+/, /^Sent from my /i, /^ส่งจาก/, /^Get Outlook for/i,
    /^--\s*$/, /^_{5,}$/
  ];

  function newReplyText(body) {
    var lines = String(body || '').replace(/\r/g, '').split('\n');
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i];
      if (/^\s*>/.test(ln)) break;
      var stop = QUOTE_MARKERS.some(function (re) { return re.test(ln.trim()); });
      if (stop) break;
      out.push(ln);
    }
    return out.join('\n').trim();
  }

  /** -> { kind: 'APPROVE_ALL'|'COMMANDS'|'NONE'|'AMBIGUOUS', approve:[], revise:{id:note}, reason } */
  function parseReply(body) {
    var text = newReplyText(body);
    if (!text) return { kind: 'NONE', reason: 'EMPTY' };
    var lines = text.split('\n').map(function (s) { return s.trim(); }).filter(Boolean);
    var approve = [], revise = {}, all = false, unknown = [], current = null;
    lines.forEach(function (ln) {
      var norm = ln.replace(/[.!。]+$/, '').trim();
      var m;
      if (/^(อนุมัติ|approve|approved)(\s*(ทั้งหมด|ทั้งชุด|all))?$/i.test(norm)) { all = true; current = null; return; }
      if ((m = norm.match(/^(อนุมัติ|approve|approved)\s+(.+)$/i))) {
        var ids = (m[2].match(STORY_RE) || []).map(function (s) { return s.toUpperCase(); });
        if (ids.length && m[2].replace(STORY_RE, '').replace(/[\s,และand&]+/gi, '') === '') { approve = approve.concat(ids); current = null; return; }
      }
      if ((m = norm.match(/^(แก้|แก้ไข|revise|reject|fix)\s+([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d{3,})\s*[:：\-–]?\s*(.*)$/i))) {
        current = m[2].toUpperCase(); revise[current] = (m[3] || '').trim(); return;
      }
      if (current) { revise[current] = (revise[current] ? revise[current] + '\n' : '') + ln; return; }
      unknown.push(ln);
    });
    var conflict = approve.filter(function (s) { return revise.hasOwnProperty(s); });
    if (conflict.length) return { kind: 'AMBIGUOUS', reason: 'APPROVE_AND_REVISE_SAME_STORY', stories: conflict };
    if (all && Object.keys(revise).length) return { kind: 'AMBIGUOUS', reason: 'APPROVE_ALL_WITH_REVISE' };
    if (all && approve.length) return { kind: 'AMBIGUOUS', reason: 'APPROVE_ALL_WITH_STORY_LIST' };
    if (!all && !approve.length && !Object.keys(revise).length) return { kind: 'AMBIGUOUS', reason: 'NO_COMMAND', text: text.slice(0, 200) };
    if (all) return { kind: 'APPROVE_ALL', approve: [], revise: {}, ignoredLines: unknown };
    return { kind: 'COMMANDS', approve: dedupe(approve), revise: revise, ignoredLines: unknown };
  }
  function dedupe(a) { return a.filter(function (x, i) { return a.indexOf(x) === i; }); }

  function isAutoReply(headers, subject) {
    var h = {}; Object.keys(headers || {}).forEach(function (k) { h[k.toLowerCase()] = String(headers[k] || '').toLowerCase(); });
    if (h['auto-submitted'] && h['auto-submitted'] !== 'no') return true;
    if (h['x-autoreply'] || h['x-autorespond'] || h['x-auto-response-suppress']) return true;
    if (/^(bulk|auto_reply|junk|list)$/.test(h['precedence'] || '')) return true;
    if (/^(automatic reply|auto(-|\s)?reply|out of office|ตอบกลับอัตโนมัติ)/i.test(subject || '')) return true;
    return false;
  }

  function addrOf(from) {
    var m = String(from || '').match(/<([^>]+)>/);
    return (m ? m[1] : String(from || '')).trim().toLowerCase();
  }

  /**
   * Sender check. Two accepted proofs:
   *  - sentByAccount: the message carries Gmail's SENT label in the approver's own mailbox, i.e. it was
   *    composed while signed in as the approver (the case when approver == script owner);
   *  - Authentication-Results from the receiving Gmail shows dkim=pass and dmarc=pass for the approver's domain.
   */
  function verifySender(o) {
    var from = addrOf(o.from);
    var list = (o.approvers || [o.approver]).filter(Boolean).map(canonAddr);
    if (!list.length || list.indexOf(canonAddr(from)) < 0) return { ok: false, reason: 'NOT_APPROVER', from: from };
    if (o.sentByAccount && o.accountEmail && canonAddr(o.accountEmail) === canonAddr(from)) return { ok: true, proof: 'SENT_BY_ACCOUNT' };
    var ar = String(o.authResults || '').toLowerCase();
    var dom = from.split('@')[1];
    var dkim = new RegExp('dkim=pass[^;]*header\\.(i|d)=@?' + dom.replace(/\./g, '\\.')).test(ar);
    var dmarc = new RegExp('dmarc=pass[^;]*header\\.from=' + dom.replace(/\./g, '\\.')).test(ar);
    if (dkim && dmarc) return { ok: true, proof: 'DKIM_DMARC_PASS' };
    return { ok: false, reason: 'UNVERIFIED_SENDER', from: from };
  }

  /** Find the request an email belongs to: by our Message-ID in In-Reply-To/References, else by thread id. */
  function matchRequest(state, o) {
    var refs = String((o.inReplyTo || '') + ' ' + (o.references || '')).toLowerCase();
    var hits = Object.keys(state.requests || {}).filter(function (rid) {
      var r = state.requests[rid];
      return (r.messageId && refs.indexOf(String(r.messageId).toLowerCase()) >= 0) || (r.threadId && r.threadId === o.threadId);
    });
    if (o.subject) {
      var m = String(o.subject).match(/\[(APR-[0-9A-Z\-]+)\]/i);
      if (m) hits = hits.filter(function (rid) { return rid.toUpperCase() === m[1].toUpperCase(); });
    }
    if (hits.length === 1) return { ok: true, requestId: hits[0] };
    return { ok: false, reason: hits.length ? 'MULTIPLE_REQUESTS' : 'NO_MATCHING_REQUEST' };
  }

  // ---------------------------------------------------------------- decisions
  /**
   * d = { requestId, kind: 'APPROVE_ALL'|'COMMANDS', approve:[], revise:{}, method:'click'|'reply',
   *       actor, now, currentHashes: { storyId: {assetHash, copyHash} } }
   * Returns per-story outcomes. Never throws on user error; state stays unchanged where not valid.
   */
  function applyDecision(state, d) {
    var r = (state.requests || {})[d.requestId];
    var res = { requestId: d.requestId, outcomes: {}, notices: [] };
    if (!r) { res.error = 'UNKNOWN_REQUEST'; return res; }
    if (approverList(r).indexOf(canonAddr(d.actor)) < 0) { res.error = 'NOT_APPROVER'; log(state, d.now, 'DECISION_REJECTED', { requestId: r.requestId, reason: 'NOT_APPROVER' }); return res; }
    if (r.status === 'ACTIVE' && d.now > Date.parse(r.expiresAt)) expireRequests(state, d.now);
    if (r.status === 'EXPIRED') { res.error = 'EXPIRED'; return res; }
    var targets = {};
    if (d.kind === 'APPROVE_ALL') {
      Object.keys(r.items).forEach(function (s) { targets[s] = 'APPROVE'; });
    } else {
      (d.approve || []).forEach(function (s) { targets[s] = 'APPROVE'; });
      Object.keys(d.revise || {}).forEach(function (s) { targets[s] = 'REVISE'; });
    }
    Object.keys(targets).forEach(function (s) {
      var it = r.items[s];
      if (!it) { res.outcomes[s] = 'NOT_IN_REQUEST'; return; }
      if (it.status === 'APPROVED' || it.status === 'REVISION_REQUESTED') { res.outcomes[s] = 'DUPLICATE_NO_CHANGE'; return; }
      if (it.status === 'SUPERSEDED') { res.outcomes[s] = 'SUPERSEDED_NEEDS_NEW_REQUEST'; return; }
      if (it.status !== 'PENDING') { res.outcomes[s] = 'NOT_PENDING_' + it.status; return; }
      var cur = (d.currentHashes || {})[s];
      if (cur && (cur.assetHash !== it.assetHash || cur.copyHash !== it.copyHash)) {
        it.status = 'SUPERSEDED'; res.outcomes[s] = 'ASSET_CHANGED_NEEDS_NEW_REQUEST';
        log(state, d.now, 'ITEM_SUPERSEDED', { requestId: r.requestId, storyId: s, why: 'ASSET_CHANGED_BEFORE_DECISION' });
        return;
      }
      if (targets[s] === 'APPROVE') {
        it.status = 'APPROVED';
        state.approvals = state.approvals || {};
        state.approvals[s] = { status: 'APPROVED', requestId: r.requestId, assetVersion: it.assetVersion, assetHash: it.assetHash,
          copyHash: it.copyHash, approver: r.approver, sentFrom: String(d.actor || '').toLowerCase(), at: nowIso(d.now), method: d.method };
        res.outcomes[s] = 'APPROVED';
        log(state, d.now, 'APPROVED', { requestId: r.requestId, storyId: s, method: d.method, assetVersion: it.assetVersion });
      } else {
        it.status = 'REVISION_REQUESTED'; it.note = d.revise[s] || '';
        res.outcomes[s] = 'REVISION_REQUESTED';
        log(state, d.now, 'REVISION_REQUESTED', { requestId: r.requestId, storyId: s, method: d.method, note: it.note });
      }
    });
    refreshRequestStatus(r);
    return res;
  }

  // ---------------------------------------------------------------- publishing queue
  /** Slots are 'HH:MM' Bangkok time. Returns the first slot >= max(now, proposed) as epoch ms. */
  function nextSlot(now, slots, proposed) {
    var from = Math.max(now, proposed || 0);
    var bkk = new Date(from + BKK_OFFSET_MIN * 60e3);
    for (var day = 0; day < 3; day++) {
      for (var i = 0; i < slots.length; i++) {
        var hm = slots[i].split(':');
        var t = Date.UTC(bkk.getUTCFullYear(), bkk.getUTCMonth(), bkk.getUTCDate() + day, +hm[0], +hm[1]) - BKK_OFFSET_MIN * 60e3;
        if (t >= from) return t;
      }
    }
    return null;
  }

  /** Idempotent: key = storyId:platform. Only an APPROVED story whose hashes still match can be queued. */
  function enqueuePublish(state, storyId, platform, o) {
    state.publish = state.publish || {};
    var key = storyId + ':' + platform;
    var ap = (state.approvals || {})[storyId];
    if (state.paused) return { ok: false, reason: 'QUEUE_PAUSED' };
    if (!ap || ap.status !== 'APPROVED') return { ok: false, reason: 'NO_VALID_APPROVAL' };
    if (o.assetHash !== ap.assetHash || o.copyHash !== ap.copyHash) return { ok: false, reason: 'HASH_MISMATCH' };
    var q = state.publish[key];
    if (q && ['QUEUED', 'UPLOADING', 'PUBLISHED', 'UNCERTAIN'].indexOf(q.status) >= 0) return { ok: false, reason: 'ALREADY_' + q.status, key: key };
    // One clip per slot per platform: skip a slot another story already holds on this platform.
    var taken = {};
    Object.keys(state.publish).forEach(function (k) {
      var p = state.publish[k], parts = k.split(':');
      if (parts[1] === platform && parts[0] !== storyId && ['QUEUED', 'UPLOADING', 'RETRY', 'UNCERTAIN', 'PUBLISHED'].indexOf(p.status) >= 0)
        taken[Date.parse(p.slot)] = true;
    });
    var slot = nextSlot(o.now, o.slots, o.proposed);
    for (var guard = 0; slot !== null && taken[slot] && guard < 50; guard++) slot = nextSlot(slot + 60e3, o.slots, 0);
    state.publish[key] = { status: 'QUEUED', slot: nowIso(slot), attempts: 0, assetHash: ap.assetHash, requestId: ap.requestId,
      movedFromProposed: !!(o.proposed && slot > o.proposed) };
    log(state, o.now, 'QUEUED', { key: key, slot: nowIso(slot) });
    return { ok: true, key: key, slot: slot, moved: state.publish[key].movedFromProposed };
  }

  /** Stories whose preview files in Drive can go: posted (PUBLISHED with a platform id) on every platform it was
   *  queued for, the last post at least graceMs ago, and not cleaned yet. A story still queued, retrying, held,
   *  uncertain or only uploaded privately (test mode) is never returned. */
  var CLEANUP_PLATFORMS = ['youtube', 'facebook'];
  function cleanupCandidates(state, now, graceMs) {
    var out = [];
    Object.keys(state.previews || {}).forEach(function (sid) {
      var pv = state.previews[sid];
      if (!pv || pv.cleaned) return;
      var last = 0;
      var allPosted = CLEANUP_PLATFORMS.every(function (p) {
        var q = (state.publish || {})[sid + ':' + p];
        if (!q || q.status !== 'PUBLISHED' || !q.platformId) return false;
        if (pv.assetHash && q.assetHash && q.assetHash !== pv.assetHash) return false;   // preview is not the posted file
        last = Math.max(last, Date.parse(q.slot) || 0);
        return true;
      });
      if (allPosted && last && now - last >= graceMs) out.push(sid);
    });
    return out;
  }

  function bkkString(ms) {
    var d = new Date(ms + BKK_OFFSET_MIN * 60e3);
    function p(n) { return (n < 10 ? '0' : '') + n; }
    return d.getUTCFullYear() + '-' + p(d.getUTCMonth() + 1) + '-' + p(d.getUTCDate()) + ' ' + p(d.getUTCHours()) + ':' + p(d.getUTCMinutes()) + ' (Asia/Bangkok)';
  }

  return {
    signToken: signToken, verifyToken: verifyToken, createRequest: createRequest, expireRequests: expireRequests,
    onAssetChanged: onAssetChanged, newReplyText: newReplyText, parseReply: parseReply, isAutoReply: isAutoReply,
    verifySender: verifySender, canonAddr: canonAddr, approverList: approverList, matchRequest: matchRequest, applyDecision: applyDecision, nextSlot: nextSlot,
    enqueuePublish: enqueuePublish, cleanupCandidates: cleanupCandidates, bkkString: bkkString, addrOf: addrOf
  };
})();

if (typeof module !== 'undefined') module.exports = ApprovalCore;
