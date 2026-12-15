"""python3 tests/test_prune_work.py : work/ of posted clips is removed, everything else is kept."""
import json, os, sys, tempfile
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "worker"))
import prune_work as pw

P = lambda slot, st="PUBLISHED", pid="x": {"status": st, "slot": slot, "platformId": pid}
with tempfile.TemporaryDirectory() as root:
    os.makedirs(os.path.join(root, "state"))
    pub = {"CX-001:youtube": P("2026-12-13T05:00:00.000Z"), "CX-001:facebook": P("2026-12-13T05:30:00.000Z"),
           "CX-002:youtube": P("2026-12-15T05:00:00.000Z"), "CX-002:facebook": P("2026-12-15T05:30:00.000Z"),
           "CX-003:youtube": P("2026-12-13T05:00:00.000Z"), "CX-003:facebook": P("2026-12-13T05:30:00.000Z", "RETRY", None),
           "CX-004:youtube": P("2026-12-13T05:00:00.000Z", "UPLOADED_PRIVATE"), "CX-004:facebook": P("2026-12-13T05:30:00.000Z", "UPLOADED_PRIVATE")}
    json.dump({"publish": pub}, open(os.path.join(root, "state", "approvals.json"), "w"))
    for sid in ("CX-001", "CX-002", "CX-003", "CX-004", "CX-009"):
        os.makedirs(os.path.join(root, "work", sid)); open(os.path.join(root, "work", sid, f"{sid}_9x16_v1.mp4"), "w").write("x")
    now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    assert pw.prune(root, now, dry=True) == ["CX-001"] and os.path.isdir(os.path.join(root, "work", "CX-001"))
    assert pw.prune(root, now) == ["CX-001"]
    left = sorted(os.listdir(os.path.join(root, "work")))
    assert left == ["CX-002", "CX-003", "CX-004", "CX-009"], left
    assert pw.prune(root, datetime(2026, 12, 16, 6, tzinfo=timezone.utc)) == ["CX-002"]
print("prune_work OK")
