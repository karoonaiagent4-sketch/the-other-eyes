"""Remove work/<ID>/ for clips already posted, so the GitHub Actions cache of work/ stops growing.
Owner, 2026-12-15: posted clips are deleted to save storage. A clip counts as posted only when every platform
in state/approvals.json is PUBLISHED with a post id and the last post is at least GRACE_H hours old.
Anything queued, retrying, held, private (test mode) or never approved is kept. Usage: python worker/prune_work.py [--dry-run]"""
import json, os, shutil, sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLATFORMS = ("youtube", "facebook")
GRACE_H = 24


def posted_ids(approvals, now, grace_h=GRACE_H):
    pub = approvals.get("publish", {}) or {}
    out = set()
    for sid in {k.split(":")[0] for k in pub}:
        qs = [pub.get(f"{sid}:{p}") for p in PLATFORMS]
        if not all(q and q.get("status") == "PUBLISHED" and q.get("platformId") for q in qs):
            continue
        try:
            last = max(datetime.fromisoformat(q["slot"].replace("Z", "+00:00")) for q in qs)
        except (KeyError, ValueError):
            continue
        if (now - last).total_seconds() >= grace_h * 3600:
            out.add(sid)
    return out


def prune(root=ROOT, now=None, dry=False):
    now = now or datetime.now(timezone.utc)
    p = os.path.join(root, "state", "approvals.json")
    if not os.path.exists(p):
        return []
    ids = posted_ids(json.load(open(p)), now)
    gone = []
    for sid in sorted(ids):
        d = os.path.join(root, "work", sid)
        if os.path.isdir(d) and os.path.basename(os.path.realpath(d)) == sid:
            if not dry:
                shutil.rmtree(d)
            gone.append(sid)
    return gone


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    g = prune(dry=dry)
    print(("would remove" if dry else "removed") + f" work/ for posted clips: {', '.join(g) or 'none'}")
