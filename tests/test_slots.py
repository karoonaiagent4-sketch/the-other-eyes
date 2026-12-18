import datetime as dt, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))
import slots as S

now = dt.datetime(2026, 12, 19, 1, 0, tzinfo=dt.timezone.utc)   # 08:00 Bangkok
ready = lambda *ids: {"stories": [{"story_id": i, "review": "PASS", "qc": {"youtube": "PASS", "facebook": "PASS"}} for i in ids]}

r = ready("CX-010", "CX-011"); out = S.assign(r, {}, ["18:50", "19:00"], now)
assert out == {"CX-010": "2026-12-19T11:50:00.000Z", "CX-011": "2026-12-19T12:00:00.000Z"}, out

# a story already queued keeps its slot and its slot is skipped
pub = {"CX-009:youtube": {"status": "QUEUED", "slot": "2026-12-19T11:50:00.000Z"}}
r = ready("CX-009", "CX-010", "CX-011"); out = S.assign(r, pub, ["18:50", "19:00"], now)
assert "proposed_slot" not in r["stories"][0]
assert out == {"CX-010": "2026-12-19T12:00:00.000Z", "CX-011": "2026-12-20T11:50:00.000Z"}, out

# after today's slots have passed, start tomorrow
late = dt.datetime(2026, 12, 19, 12, 30, tzinfo=dt.timezone.utc)
out = S.assign(ready("A", "B"), {}, ["18:50", "19:00"], late)
assert out == {"A": "2026-12-20T11:50:00.000Z", "B": "2026-12-20T12:00:00.000Z"}, out
# a story that is not ready for approval does not take a slot
r = ready("H", "OK"); r["stories"][0]["review"] = "REVISE"
assert S.assign(r, {}, ["18:50", "19:00"], now) == {"OK": "2026-12-19T11:50:00.000Z"}
print("slot tests: 4 checks passed")
