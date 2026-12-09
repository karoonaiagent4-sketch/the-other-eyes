"""Post-Production Review Agent — checks the RENDERED files, one verdict per file/version.

Layer 1 (deterministic, always runs): container/format, duration per platform, loudness
(EBU R128 integrated, true peak, loudness jumps), unexpected black/freeze, frame-flicker
spikes away from cuts, must_see visibility in each crop, caption size and safe zones.
Layer 2 (vision model, runs when a provider in LLM_VISION_PROVIDERS has a key): watches the file with sound, then
muted, and returns timecoded issues (AI artefacts, scale, continuity, POV logic).
Policy (2026-12-09): the owner's email approval is the real gate, so review blocks (REVISE) only on hard
failures that make a file unpostable or visibly broken: runtime outside platform limits, wrong resolution, no
audio, file too large, black or frozen picture mid-story, loudness far off after auto-mastering. Everything else
(AI visual opinions, framing, caption size, sound-cue balance, mild loudness drift) becomes a NOTE that is listed
for the approver in the approval email; serious ones are flagged `serious` and listed first.
If layer 2 cannot run, a NOTE tells the approver to watch the clip, since nothing machine-checked the picture.
"""
import json, os, re, subprocess, sys
import numpy as np

SERIES_MIN_S = 60   # show bible: 60-90 s per story
PLATFORM_MIN_S = 3   # FB Reels / Shorts lower bound
HARD_LUFS = (-20.0, -9.0)   # render masters to -14; outside this band the master step failed -> block
HARD_TP = 0.0               # clipping
LIMITS = {"16x9": {"max_s": 120, "w": 1920, "h": 1080}, "9x16": {"max_s": 90, "w": 1080, "h": 1920}}  # FB Reels API: 3-90 s


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(fn):
    j = json.loads(sh(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", fn]).stdout)
    v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    a = [s for s in j["streams"] if s["codec_type"] == "audio"]
    return {"dur": float(j["format"]["duration"]), "w": v["width"], "h": v["height"], "fps": eval(v["r_frame_rate"]),
            "vcodec": v["codec_name"], "acodec": a[0]["codec_name"] if a else None, "bytes": int(j["format"]["size"])}


def loudness(fn):
    out = sh(["ffmpeg", "-nostats", "-i", fn, "-filter_complex", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"]).stderr
    mom = [(float(t), float(m)) for t, m in re.findall(r"t:\s*([\d.]+)\s+TARGET.*?M:\s*(-?[\d.]+)", out)]
    I = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", out)[-1]); LRA = float(re.findall(r"LRA:\s+([\d.]+) LU", out)[-1])
    TP = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)[-1])
    return I, TP, LRA, mom


def luma_series(fn, w=64, h=36):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", fn, "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)
    return fr


def tc(s):
    return f"{int(s // 60):02d}:{s % 60:05.2f}"


def review_file(fn, aspect, story, manifest):
    issues, checks = [], {}
    p = probe(fn); lim = LIMITS[aspect]
    checks["format"] = p
    cuts = np.cumsum([0] + [s["dur"] for s in story["shots"]])
    if p["dur"] > lim["max_s"]:
        issues.append(dict(timecode=tc(lim["max_s"]), problem=f"Runtime {p['dur']:.1f}s over {lim['max_s']}s platform limit", viewer_impact="Upload rejected or cut", fix="Trim to limit", owner="Editing & Sound", severity="REVISE"))
    if p["dur"] < PLATFORM_MIN_S:
        issues.append(dict(timecode="all", problem=f"Runtime {p['dur']:.1f}s under the {PLATFORM_MIN_S} s platform minimum", viewer_impact="Upload rejected", fix="Re-render", owner="Editing & Sound", severity="REVISE"))
    elif p["dur"] < SERIES_MIN_S:
        issues.append(dict(timecode="all", problem=f"Runtime {p['dur']:.1f}s under the {SERIES_MIN_S} s series minimum", viewer_impact="Too thin to carry a story arc; off-format for the channel", fix="Rewrite with more beats (60-90 s)", owner="Story Director", severity="NOTE"))
    if (p["w"], p["h"]) != (lim["w"], lim["h"]):
        issues.append(dict(timecode="00:00.00", problem=f"Resolution {p['w']}x{p['h']}", viewer_impact="Letterboxing/blur", fix=f"Render {lim['w']}x{lim['h']}", owner="Editing & Sound", severity="REVISE"))
    if not p["acodec"]:
        issues.append(dict(timecode="00:00.00", problem="No audio track", viewer_impact="No sound design", fix="Mux mix", owner="Editing & Sound", severity="REVISE"))
    if p["bytes"] > 45e6:
        issues.append(dict(timecode="-", problem=f"File {p['bytes']/1e6:.0f} MB > 45 MB transfer limit of the free control plane", viewer_impact="Cannot be previewed/published", fix="Lower bitrate", owner="Editing & Sound", severity="REVISE"))
    # loudness
    I, TP, LRA, mom = loudness(fn)
    checks["loudness"] = {"integrated_lufs": I, "true_peak_dbfs": TP, "lra_lu": LRA}
    if not (-16.5 <= I <= -11.5):
        hard = not (HARD_LUFS[0] <= I <= HARD_LUFS[1])
        issues.append(dict(timecode="all", problem=f"Integrated loudness {I} LUFS outside -14±2.5", viewer_impact="Too quiet/loud vs other videos", fix="loudnorm to -14", owner="Editing & Sound", severity="REVISE" if hard else "NOTE"))
    if TP > -1.0:
        issues.append(dict(timecode="all", problem=f"True peak {TP} dBFS", viewer_impact="Clipping on phones", fix="Limit to -1.5 dBTP", owner="Editing & Sound", severity="REVISE" if TP > HARD_TP else "NOTE"))
    jumps = []
    for (t0, m0), (t1, m1) in zip(mom, mom[1:]):
        if m0 > -60 and m1 - m0 > 10 and min(abs(t1 - c) for c in cuts) > 0.5:
            jumps.append(t1)
    for t in jumps[:5]:
        issues.append(dict(timecode=tc(t), problem="Sudden loudness jump (>10 LU in 0.1 s) away from a cut", viewer_impact="Startles viewer, feels like an error", fix="Ease the attack / lower the layer", owner="Editing & Sound", severity="NOTE"))
    checks["loudness_jumps_off_cut"] = len(jumps)
    # picture: black, freeze, flicker
    fr = luma_series(fn); fps = p["fps"]
    mean = fr.mean(axis=(1, 2)); diff = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    black = np.where(mean < 6)[0] / fps
    title_spans = [(cuts[k], cuts[k + 1]) for k, s in enumerate(story["shots"]) if s["scene"] == "title"]
    unexpected_black = [t for t in black if 0.7 < t < p["dur"] - 0.9 and not any(a <= t < b for a, b in title_spans)]
    if unexpected_black:
        issues.append(dict(timecode=tc(unexpected_black[0]), problem="Black frames mid-story", viewer_impact="Looks broken", fix="Check shot render", owner="Visual Design", severity="REVISE"))
    flick = []
    for i, d in enumerate(diff):
        t = (i + 1) / fps
        if min(abs(t - c) for c in cuts) < 0.1:
            continue
        local = np.median(diff[max(0, i - 12): i + 12]) + 1e-3
        if d > 18 and d > 6 * local:
            flick.append(t)
    for t in flick[:5]:
        issues.append(dict(timecode=tc(t), problem="Single-frame flicker / pop inside a shot", viewer_impact="Distracting glitch", fix="Re-render shot or smooth element", owner="Visual Design", severity="NOTE"))
    checks["flicker_events"] = len(flick)
    # freeze: inside a shot that is supposed to move
    still = diff < 0.02
    run = 0; frozen = []
    for i, s in enumerate(still):
        run = run + 1 if s else 0
        if run == int(2.5 * fps):
            frozen.append((i + 1) / fps)
    for t in frozen:
        shot = next(s for k, s in enumerate(story["shots"]) if cuts[k] <= t < cuts[k + 1]) if t < cuts[-1] else story["shots"][-1]
        if shot["scene"] != "title":
            issues.append(dict(timecode=tc(t), problem=f"Picture frozen > 2.5 s in {shot['id']}", viewer_impact="Feels stalled", fix="Add camera drift or cut earlier", owner="Editing & Sound", severity="REVISE"))
    # must_see in crop + text layout
    for row in manifest["layout"][aspect]:
        for k, v in enumerate(row["must_see_visible"]):
            if v < 0.98:
                issues.append(dict(timecode=f"{row['shot']}", problem=f"Key detail #{k+1} only {v*100:.0f}% inside the {aspect} frame", viewer_impact="Viewer misses a story beat", fix="Re-frame crop / widen shot", owner="Story Director", severity="NOTE", serious=v < 0.6))
        for t in row.get("text", []) + row.get("captions", []):
            min_px = 0.022 * lim["h"] if aspect == "9x16" else 0.035 * lim["h"]
            if t["font_px"] < min_px:
                issues.append(dict(timecode=row["shot"], problem=f"Text '{t['s']}' {t['font_px']}px too small for phones", viewer_impact="Unreadable on mobile", fix="Increase size", owner="Editing & Sound", severity="NOTE"))
    checks["must_see_min_visible"] = min(v for r in manifest["layout"][aspect] for v in r["must_see_visible"])
    return checks, issues


def audio_env(fn, hop=0.02):
    """Mono 16 kHz RMS envelope (dB) of the rendered file's own audio track."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", fn, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32); h = int(16000 * hop)
    n = len(x) // h
    rms = np.sqrt((x[: n * h].reshape(n, h) ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(rms), hop


def sound_plan_issues(story):
    """Shot-list rules from the show bible: every shot names its sound source(s), direction and
    distance; the protagonist makes or touches something audible; at least one cue is a clue/reveal."""
    issues = []
    cues_all = [c for s in story["shots"] for c in s.get("sound_cues", [])]
    if not cues_all:
        return [dict(timecode="plan", problem="Shot list has no sound_cues", viewer_impact="Sound cannot be checked against picture",
                     fix="Story Director adds source, direction and role per shot", owner="Story Director", severity="REVISE")]
    for s in story["shots"]:
        if s.get("scene") == "title":
            continue
        cs = s.get("sound_cues", [])
        if not cs:
            issues.append(dict(timecode=s["id"], problem="Shot has no declared sound source", viewer_impact="Silent or unexplained audio", fix="Name the source, direction and distance", owner="Story Director", severity="REVISE"))
        for c in cs:
            if not c.get("src") or "pan" not in c or not c.get("dist"):
                issues.append(dict(timecode=s["id"], problem=f"Cue '{c.get('synth')}' lacks src/pan/dist", viewer_impact="Mixer cannot place it from the POV", fix="Complete the cue", owner="Story Director", severity="REVISE"))
    if not any(c.get("role") in ("protagonist", "contact") for c in cues_all):
        issues.append(dict(timecode="plan", problem="No sound made by the protagonist or by its contact with the world", viewer_impact="Protagonist feels pasted in", fix="Add body/mechanism/contact sounds", owner="Story Director", severity="REVISE"))
    if not any(c.get("role") == "clue" for c in cues_all):
        issues.append(dict(timecode="plan", problem="No sound marked as clue or reveal", viewer_impact="Sound does not help the story", fix="Mark the sound that sets up or pays off the question", owner="Story Director", severity="NOTE"))
    return issues


def sound_cue_issues(fn, story, sync_tol=0.15, min_rise_db=3.0):
    """Listen to the RENDERED file: each key cue must rise above the bed around it (audible, not masked)
    and start within sync_tol of the frame it belongs to."""
    import numpy as np
    sys.path.insert(0, os.path.dirname(__file__))
    import sound
    db, hop = audio_env(fn)
    issues, checked = [], 0
    for c in sound.cue_times(story):
        if not c.get("key") or c["synth"] == "silence":
            continue
        checked += 1
        T = c["abs_t"]; i = int(T / hop)
        look = 0.5                                     # search +-0.5 s so a late or early cue is still found and measured
        bed = np.median(db[max(0, i - int(1.5 / hop)): max(1, i - int(look / hop))]) if i > int(look / hop) + 5 else db[: max(1, i)].min()
        w0 = max(0, i - int(look / hop))
        win = db[w0: i + int((max(0.3, c.get("dur", 0.3)) + look) / hop)]
        if len(win) == 0 or win.max() - bed < min_rise_db:
            issues.append(dict(timecode=tc(T), problem=f"Key sound '{c['src']}' not audible above the bed (+{(win.max() - bed) if len(win) else 0:.1f} dB)",
                               viewer_impact="Viewer misses a story clue", fix="Raise the cue or duck the bed around it", owner="Editing & Sound", severity="REVISE"))
            continue
        thr = bed + min_rise_db
        above = win > thr
        edges = [k for k in range(1, len(win)) if above[k] and not above[k - 1]]
        if not edges:                                   # already loud before the cue: it does not stand out on its own
            issues.append(dict(timecode=tc(T), problem=f"Key sound '{c['src']}' does not stand apart from the sound just before it",
                               viewer_impact="Two events blur into one", fix="Leave a gap or lower the earlier sound", owner="Editing & Sound", severity="NOTE"))
            continue
        onset = (min(edges, key=lambda k: abs((k + w0) * hop - T)) + w0) * hop
        if abs(onset - T) > sync_tol:
            issues.append(dict(timecode=tc(T), problem=f"Key sound '{c['src']}' starts {onset - T:+.2f} s off its action",
                               viewer_impact="Sound feels out of sync", fix="Re-sync the cue to the frame", owner="Editing & Sound", severity="REVISE"))
    return issues, checked


def ai_review(fn, aspect, story):
    """Layer 2: vision model on a timecoded frame grid, through the LLM_VISION_PROVIDERS chain
    (default Cloudflare Llama 4 Scout). Returns list of issues, or None if no model is available."""
    sys.path.insert(0, os.path.dirname(__file__))
    import llm
    if not llm.chain("vision"):
        return None
    return llm.review_video(fn, aspect, story)


def as_note(issue, why, serious_if_revise=True):
    """Keep an issue on the record for the approver without blocking the story."""
    if serious_if_revise and issue.get("severity") == "REVISE":
        issue["serious"] = True
    issue["severity"] = "NOTE"; issue["note_reason"] = why
    return issue


def verdict(issues, ai_ran=True, extra_hold=None):
    """REVISE only for hard failures; HOLD only when a person put a hold on the file; NOTEs never block."""
    if any(i["severity"] == "REVISE" for i in issues):
        return "REVISE"
    if extra_hold:
        return "HOLD"
    return "PASS"


def run(story_path, out_dir, version="v1", human_review=None):
    story = json.load(open(story_path))
    sid = story["story_id"]
    manifest = json.load(open(os.path.join(out_dir, f"{sid}_{version}_manifest.json")))
    report = {"story_id": sid, "version": version, "files": {}}
    for aspect, meta in manifest["files"].items():
        fn = os.path.join(out_dir, meta["path"])
        checks, issues = review_file(fn, aspect, story, manifest)
        if any(sh.get("sound_cues") for sh in story["shots"]):
            si, n = sound_cue_issues(fn, story)
            issues += [as_note(i, "sound-cue balance is a judgement call for the approver", False) for i in si + sound_plan_issues(story)]
            checks["key_sound_cues_checked"] = n
            checks["key_sound_cues_failed"] = len(si)
        ai = ai_review(fn, aspect, story)
        if ai:
            issues += [as_note({**i, "source": "vision"}, "AI visual opinion: the approver decides") for i in ai]
        hold = []
        if ai is None:
            issues.append(dict(timecode="all", problem="Vision-model review did not run: AI artefacts, continuity and muted comprehension not machine-checked. Watch the clip before approving.",
                               viewer_impact="-", fix="-", owner="Visual Design", severity="NOTE", serious=True))
        if human_review and aspect in human_review:
            issues += human_review[aspect]["issues"]
            hold += human_review[aspect].get("hold", [])
        report["files"][aspect] = {"file": meta["path"], "sha256": meta["sha256"], "verdict": verdict(issues, ai is not None, hold),
                                   "notes": sum(i.get("severity") == "NOTE" for i in issues),
                                   "checks": checks, "issues": issues, "hold_reasons": hold}
    json.dump(report, open(os.path.join(out_dir, f"{sid}_{version}_review.json"), "w"), indent=2, ensure_ascii=False)
    return report


if __name__ == "__main__":
    hr = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else None
    r = run(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "v1", hr)
    for a, f in r["files"].items():
        print(a, f["verdict"], json.dumps(f["checks"]["loudness"]), len(f["issues"]), "issues")
