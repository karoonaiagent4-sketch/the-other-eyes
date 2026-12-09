"""Review blocks only hard failures; everything else reaches the approver as a NOTE. Render masters loudness itself.
Run: python3 tests/test_review_policy.py   (needs ffmpeg for the mastering case)"""
import json, os, shutil, subprocess, sys, tempfile, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
import review, pipeline

ok = 0
STORY = {"story_id": "STORY-T", "shots": [{"id": "S01", "scene": "still", "dur": 30.0}, {"id": "S02", "scene": "still", "dur": 40.0}]}
MANIFEST = {"layout": {"9x16": [{"shot": "S01", "must_see_visible": [0.53]}, {"shot": "S02", "must_see_visible": [1.0]}]}}


def fake_file(I=-14.0, TP=-2.0, dur=70.0, black=False, audio="aac"):
    """Patch review's probes so review_file sees a clip with these properties (no real video needed)."""
    review.probe = lambda fn: {"dur": dur, "w": 1080, "h": 1920, "fps": 10.0, "vcodec": "h264", "acodec": audio, "bytes": 10e6}
    review.loudness = lambda fn: (I, TP, 8.0, [])
    n = int(dur * 10); fr = np.full((n, 4, 4), 120, np.float32)
    fr += (np.arange(n) % 2)[:, None, None] * 3   # gentle motion: no freeze, no flicker spike
    if black:
        fr[300:310] = 0
    review.luma_series = lambda fn: fr


def severities(issues):
    return {i["problem"].split(" ")[0] + ("/" + i.get("source", "")): i["severity"] for i in issues}


# 1. today's STORY-006 numbers (-18.5 LUFS, 53% framing) are notes, not blockers
fake_file(I=-18.5, TP=-1.2)
checks, issues = review.review_file("x.mp4", "9x16", STORY, MANIFEST)
assert all(i["severity"] == "NOTE" for i in issues), issues
assert any("53%" in i["problem"] and i.get("serious") for i in issues), "framing under 60% is flagged serious for the approver"
assert review.verdict(issues) == "PASS"; ok += 1

# 2. STORY-007's true peak -0.6 dBFS is a note; real clipping (> 0 dBFS) blocks
fake_file(TP=-0.6); _, issues = review.review_file("x.mp4", "9x16", STORY, MANIFEST)
assert review.verdict(issues) == "PASS", issues
fake_file(TP=0.8); _, issues = review.review_file("x.mp4", "9x16", STORY, MANIFEST)
assert review.verdict(issues) == "REVISE"; ok += 1

# 3. hard failures still block: far-off loudness, black frames, no audio, over the platform runtime
for kw in ({"I": -24.0}, {"black": True}, {"audio": None}, {"dur": 95.0}):
    fake_file(**kw); _, issues = review.review_file("x.mp4", "9x16", STORY, MANIFEST)
    assert review.verdict(issues) == "REVISE", (kw, issues)
ok += 1

# 4. short of the 60 s series minimum is a note (still postable), under the 3 s platform minimum blocks
fake_file(dur=45.0); _, issues = review.review_file("x.mp4", "9x16", {**STORY, "shots": [{"id": "S01", "scene": "still", "dur": 45.0}]},
                                                   {"layout": {"9x16": [{"shot": "S01", "must_see_visible": [1.0]}]}})
assert review.verdict(issues) == "PASS" and any("series minimum" in i["problem"] for i in issues); ok += 1

# 5. run(): vision REVISE opinions become serious NOTES; a missing vision model is a NOTE, not a HOLD
d = tempfile.mkdtemp()
try:
    json.dump(STORY, open(os.path.join(d, "story.json"), "w"))
    json.dump({**MANIFEST, "files": {"9x16": {"path": "x.mp4", "sha256": "h"}}}, open(os.path.join(d, "STORY-T_v1_manifest.json"), "w"))
    fake_file()
    review.ai_review = lambda fn, a, s: [{"timecode": "00:07", "problem": "S02 bee wings missing", "owner": "Visual Design", "severity": "REVISE"}]
    rv = review.run(os.path.join(d, "story.json"), d, "v1")
    f = rv["files"]["9x16"]
    assert f["verdict"] == "PASS", f
    v = [i for i in f["issues"] if i.get("source") == "vision"][0]
    assert v["severity"] == "NOTE" and v["serious"] is True; ok += 1

    review.ai_review = lambda fn, a, s: None
    f = review.run(os.path.join(d, "story.json"), d, "v1")["files"]["9x16"]
    assert f["verdict"] == "PASS" and any("did not run" in i["problem"] and i["serious"] for i in f["issues"]); ok += 1

    # a person's explicit hold still holds
    hr = {"9x16": {"issues": [], "hold": ["owner wants to rewatch"]}}
    review.ai_review = lambda fn, a, s: []
    assert review.run(os.path.join(d, "story.json"), d, "v1", hr)["files"]["9x16"]["verdict"] == "HOLD"; ok += 1
finally:
    shutil.rmtree(d)

# 6. approval-email notes: de-duplicated across aspects, serious first
rv = {"files": {"16x9": {"issues": [{"timecode": "all", "problem": "loud", "severity": "NOTE"},
                                    {"timecode": "S02", "problem": "wings", "severity": "NOTE", "serious": True},
                                    {"timecode": "x", "problem": "blocker", "severity": "REVISE"}]},
                "9x16": {"issues": [{"timecode": "S02", "problem": "wings", "severity": "NOTE", "serious": True}]}}}
notes, total = pipeline.review_notes(rv)
assert total == 2 and notes[0]["problem"] == "wings" and notes[0]["aspect"] == "16x9+9x16"; ok += 1

# 7. render masters the mix to -14 LUFS / <= -1.5 dBTP measured after the AAC encode (both of today's failure modes)
if shutil.which("ffmpeg"):
    import render
    sr = 48000; t = np.arange(sr * 20) / sr; rng = np.random.default_rng(1)
    d = tempfile.mkdtemp()
    try:
        for bed, hit in ((0.004, 0.95), (0.05, 0.99)):   # quiet bed + loud hits (too quiet), dense mix with peaks (too hot)
            x = bed * rng.standard_normal(len(t))
            for c in range(2, 19, 3):
                n = int(sr * 0.4); x[c * sr:c * sr + n] += hit * np.sin(2 * np.pi * 180 * t[:n]) * np.exp(-t[:n] * 4)
            x = np.clip(x, -1, 1); fn = os.path.join(d, "mix.wav")
            w = wave.open(fn, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((np.stack([x, x], 1) * 32767).astype("<i2").tobytes()); w.close()
            I, TP = render.measure_encoded(render.master_audio(fn))
            assert abs(I + 14) <= 1.0 and TP <= -1.5, (bed, I, TP)
        ok += 1
    finally:
        shutil.rmtree(d)
else:
    print("skip mastering case: no ffmpeg")

print(f"{ok} review-policy checks passed")
