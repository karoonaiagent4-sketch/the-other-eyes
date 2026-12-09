"""Final QC keeps the rule checks when the model also runs, and skips the model call when a rule already fails.
Run: python3 tests/test_final_qc.py"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
os.environ.update(CF_ACCOUNT_ID="acct", CF_API_TOKEN="tok"); os.environ.pop("GEMINI_API_KEY", None)
import pipeline


def story(title="Rain Lane", disclosure=True, ai=True):
    return {"title": title, "sources": [], "platform_copy": {
        "youtube": {"title": title, "description": "A short film.", "synthetic_media_disclosure": disclosure},
        "facebook": {"description": "A short film.", "is_ai_generated": ai}}}


def review(dur=80):
    return {"files": {"9x16": {"checks": {"format": {"dur": dur}}}}}


def make(model_out):
    pl = pipeline.Pipeline.__new__(pipeline.Pipeline); pl.offline = False; pl.calls = 0
    def agent(role, user, schema):
        pl.calls += 1; return model_out
    pl.agent = agent
    return pl

ok = 0
# 1. rules pass, model passes -> PASS, one model call
pl = make({"youtube": {"verdict": "PASS", "issues": []}, "facebook": {"verdict": "PASS", "issues": []}})
q = pl.qc(story(), review())
assert q["youtube"]["verdict"] == "PASS" and q["facebook"]["verdict"] == "PASS" and pl.calls == 1, q; ok += 1
# 2. rule fails (no disclosure, Reels too long) -> FAIL, model not called, rule issues kept
pl = make({"youtube": {"verdict": "PASS", "issues": []}, "facebook": {"verdict": "PASS", "issues": []}})
q = pl.qc(story(disclosure=False), review(dur=95))
assert pl.calls == 0, pl.calls
assert q["youtube"]["verdict"] == "FAIL" and "synthetic media disclosure missing" in q["youtube"]["issues"], q
assert q["facebook"]["verdict"] == "FAIL" and "Reels > 90 s" in q["facebook"]["issues"], q; ok += 1
# 3. rules pass, model fails one platform -> its issue kept, verdict FAIL
pl = make({"youtube": {"verdict": "FAIL", "issues": ["title does not match story"]}, "facebook": {"verdict": "PASS", "issues": []}})
q = pl.qc(story(), review())
assert q["youtube"]["verdict"] == "FAIL" and q["youtube"]["issues"] == ["title does not match story"] and q["facebook"]["verdict"] == "PASS", q; ok += 1
# 4. model FAIL with no issue text still fails
pl = make({"youtube": {"verdict": "FAIL"}, "facebook": {"verdict": "PASS", "issues": []}})
assert pl.qc(story(), review())["youtube"]["verdict"] == "FAIL"; ok += 1
# 5. model leaves a platform out -> FAIL, not a crash and not a silent PASS
pl = make({"youtube": {"verdict": "PASS", "issues": []}})
assert pl.qc(story(), review())["facebook"]["verdict"] == "FAIL"; ok += 1
# 6. offline keeps rule-only behaviour
pl = make({}); pl.offline = True
q = pl.qc(story(), review())
assert q["youtube"]["verdict"] == "PASS" and pl.calls == 0; ok += 1
# 7. model-written copy in today's broken shapes (STORY-006: plain strings, STORY-007: no disclosure flags) passes the rule checks
for pc in ({"youtube": "Bee in the Rain - watch #Bee", "facebook": "A honeybee spots a flower."},
           {"youtube": {"title": "Bee in the Rain", "description": "d"}, "facebook": {"title": "Bee", "description": "d"}}):
    s = pipeline.normalize_copy({"title": "Bee in the Rain", "platform_copy": pc})
    pl = make({}); pl.offline = True
    q = pl.qc(s, review())
    assert q["youtube"]["verdict"] == "PASS" and q["facebook"]["verdict"] == "PASS", q
    assert s["platform_copy"]["youtube"]["title"] == "Bee in the Rain"
ok += 1
print(f"final_qc: {ok}/7 OK")
