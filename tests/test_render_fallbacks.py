"""Regression tests for the two RENDER crashes of 2026-12-09. Run: python3 tests/test_render_fallbacks.py
STORY-006: a 0.5 s thunder cue crashed env() (release longer than the sound).
STORY-007: shot S09 kept the free-text scene "hive_rest" because the visual plan skipped it: KeyError in scenes.paint."""
import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
import numpy as np
from PIL import Image
import sound, scenes, pipeline

ok = 0
# 1. every cue synth survives very short durations (the mixer clamps to >= 0.05 s)
for name, fn in sound.CUE_SYNTH.items():
    for d in (0.05, 0.3, 0.5):
        x = fn(d); assert np.isfinite(x).all(), (name, d)
ok += 1
e = sound.env(int(0.5 * sound.SR), 0.25, 0.8)
assert len(e) == int(0.5 * sound.SR) and e.max() <= 1.0 and e[0] == 0 and e[-1] == 0; ok += 1
# 2. the STORY-006 shape: a short thunder cue inside a full mix
d = tempfile.mkdtemp()
story = {"shots": [{"id": "S01", "dur": 2.0, "scene": "still",
                    "sound_cues": [{"t": 0.5, "synth": "thunder", "src": "distant storm", "dur": 0.5, "dist": "far"}]}]}
sound.mix(story, os.path.join(d, "a.wav")); ok += 1
# 3. the STORY-007 shape: an unpainted scene borrows the nearest still, no new image
img = os.path.join(d, "S08.jpg"); Image.new("RGB", (640, 480), (90, 60, 20)).save(img)
st = {"shots": [{"id": "S08", "dur": 6, "scene": "still", "params": {"image": img, "prompt": "bees", "move": "push_in"}},
                {"id": "S09", "dur": 5, "scene": "hive_rest", "params": {}},
                {"id": "S10", "dur": 3, "scene": "title", "params": {}}]}
st = pipeline.fill_missing_visuals(pipeline.normalize_story(st))
s9 = st["shots"][1]
assert s9["scene"] == "still" and s9["params"]["image"] == img and s9["params"]["borrowed_from"] == "S08", s9
assert s9["params"]["move"] == "pull_out" and s9["params"]["missing_scene"] == "hive_rest"; ok += 1
assert st["shots"][0]["params"]["move"] == "push_in" and st["shots"][2]["scene"] == "title"; ok += 1
scenes.paint(s9["scene"], 1.0, s9["dur"], s9["params"]); ok += 1
# 4. no still anywhere: falls back to a title card instead of crashing
lone = pipeline.fill_missing_visuals({"shots": [{"id": "S01", "dur": 4, "scene": "hive_rest", "params": {}}]})
assert lone["shots"][0]["scene"] == "title"; scenes.paint("title", 0.5, 4, {}); ok += 1
# 5. a still whose image file is missing also borrows instead of crashing at render
gone = pipeline.fill_missing_visuals({"shots": [st["shots"][0], {"id": "S02", "dur": 4, "scene": "still", "params": {"image": "/nope.jpg"}}]})
assert gone["shots"][1]["params"]["image"] == img; ok += 1
print(f"render fallback checks: {ok}/8 passed")
