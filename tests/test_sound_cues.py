"""Rendered-audio checks for key sound cues: present, in sync, not masked. Run: python3 tests/test_sound_cues.py"""
import copy, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
import sound, review

def cue(t, synth, src, key=True, role="contact", dist="close", pan=0.0, gain=1.0):
    return {"t": t, "synth": synth, "src": src, "key": key, "role": role, "dist": dist, "pan": pan, "dur": 0.4 if synth != "rain" else 6, "gain": gain}

plan = {"shots": [
    {"id": "A", "dur": 6, "scene": "still", "sound_cues": [cue(0, "rain", "rain on glass", key=False, role="ambient", dist="far"), cue(3.0, "drop_tick", "drop hits glass by the eye", role="clue")]},
    {"id": "B", "dur": 6, "scene": "still", "sound_cues": [cue(0, "rain", "rain on glass", key=False, role="ambient", dist="far"), cue(2.0, "slip", "toe skids", role="protagonist"), cue(4.0, "toe_peel", "toe peels", role="protagonist")]},
]}
# what was actually mixed: slip placed 0.4 s late, toe_peel buried under loud rain at 2% gain
mixed = copy.deepcopy(plan)
mixed["shots"][1]["sound_cues"][1]["t"] = 2.4
mixed["shots"][1]["sound_cues"][2]["gain"] = 0.02
d = tempfile.mkdtemp(); wav = os.path.join(d, "a.wav"); mp4 = os.path.join(d, "a.m4a")
sound.mix(mixed, wav)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-c:a", "aac", "-b:a", "160k", mp4], check=True)
issues, n = review.sound_cue_issues(mp4, plan)
txt = [i["timecode"] + " " + i["problem"] for i in issues]
ok = 0
assert n == 3, n; ok += 1
assert not any("drop hits glass" in t for t in txt), txt; ok += 1               # correct cue passes
assert any("toe skids" in t and "off its action" in t for t in txt), txt; ok += 1  # late cue caught
assert any("toe peels" in t and "not audible" in t for t in txt), txt; ok += 1     # masked cue caught
assert all(i["owner"] == "Editing & Sound" for i in issues); ok += 1
bad = copy.deepcopy(plan); bad["shots"][1]["sound_cues"] = []; [c.update(role="ambient") for c in bad["shots"][0]["sound_cues"]]
pi = review.sound_plan_issues(bad)
assert any("no declared sound source" in i["problem"] for i in pi) and any("protagonist" in i["problem"] for i in pi); ok += 1
print(f"sound cue checks: {ok}/6 passed"); [print("  ", t) for t in txt]
