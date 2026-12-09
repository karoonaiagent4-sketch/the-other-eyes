"""Editing & Sound Agent: renders one story into 16:9 (YouTube) and 9:16 (Facebook Reels).

Every shot is drawn once on a 4:3 master canvas and then cropped twice. The crop for each
aspect ratio is chosen so that every `must_see` box of the shot stays inside the frame,
which is how "key details appear in both versions" is enforced (and later re-checked by
review.py). In production a shot carries `image` (an AI still from images.py) and gets a
camera move; the pilot uses procedural scene painters in scenes.py as an animatic.
"""
import json, math, os, subprocess, sys, hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, os.path.dirname(__file__))
import scenes, sound

FPS = 24
MW, MH = 2400, 1800                     # master canvas (4:3)
OUT = {"16x9": (1920, 1080), "9x16": (1080, 1920)}
FONT = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FONT_TITLE = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
# Safe zones as fraction of output height (top, bottom) kept clear of platform UI.
SAFE = {"16x9": (0.06, 0.10), "9x16": (0.14, 0.35)}


def crop_box(aspect, must_see, pan=None, k=0.5):
    """Return (x, y, w, h) in master px for this aspect, containing every must_see box.
    If the boxes cannot all fit in this aspect at once, the camera pans from the first box to
    the last over the shot (k = 0..1), so each key detail is fully shown at some moment."""
    ow, oh = OUT[aspect]
    if aspect == "16x9":
        w, h = MW, int(MW * 9 / 16)
    else:
        h = MH; w = int(MH * 9 / 16)
    xs0 = min(b[0] for b in must_see) * MW; xs1 = max(b[2] for b in must_see) * MW
    ys0 = min(b[1] for b in must_see) * MH; ys1 = max(b[3] for b in must_see) * MH
    cx = (xs0 + xs1) / 2 if pan is None else pan * MW
    cy = (ys0 + ys1) / 2
    if (xs1 - xs0 > w or ys1 - ys0 > h) and len(must_see) > 1:
        a, b = must_see[0], must_see[-1]
        e = k * k * (3 - 2 * k)
        cx = ((a[0] + a[2]) / 2 * (1 - e) + (b[0] + b[2]) / 2 * e) * MW
        cy = ((a[1] + a[3]) / 2 * (1 - e) + (b[1] + b[3]) / 2 * e) * MH
        x = min(max(cx - w / 2, 0), MW - w); y = min(max(cy - h / 2, 0), MH - h)
        return int(x), int(y), int(w), int(h)
    x = min(max(cx - w / 2, 0), MW - w)
    y = min(max(cy - h / 2, 0), MH - h)
    # shift so the union box is inside if it fits
    if xs1 - xs0 <= w:
        x = min(max(x, xs1 - w), xs0)
    if ys1 - ys0 <= h:
        y = min(max(y, ys1 - h), ys0)
    x = min(max(x, 0), MW - w); y = min(max(y, 0), MH - h)
    return int(x), int(y), int(w), int(h)


def visible_fraction(box, crop):
    """Fraction of a must_see box (normalised) that is inside crop (px)."""
    bx0, by0, bx1, by1 = box[0] * MW, box[1] * MH, box[2] * MW, box[3] * MH
    x, y, w, h = crop
    ix = max(0, min(bx1, x + w) - max(bx0, x)); iy = max(0, min(by1, y + h) - max(by0, y))
    return (ix * iy) / max(1, (bx1 - bx0) * (by1 - by0))


def font(sz, title=False):
    return ImageFont.truetype(FONT_TITLE if title else FONT, sz)


def draw_text(img, aspect, text, pos, size="body", alpha=1.0):
    ow, oh = img.size
    top, bot = SAFE[aspect]
    if size == "title":
        sz = int(oh * (0.075 if aspect == "16x9" else 0.045))
    elif size == "caption":
        sz = int(oh * (0.042 if aspect == "16x9" else 0.026))
    else:
        sz = int(oh * (0.05 if aspect == "16x9" else 0.032))
    f = font(sz, size == "title")
    d = ImageDraw.Draw(img, "RGBA")
    # wrap to 86% width
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=f) > ow * 0.86 and cur:
            lines.append(cur); cur = wd
        else:
            cur = t
    lines.append(cur)
    lh = int(sz * 1.25)
    block = lh * len(lines)
    if pos == "top":
        y0 = int(oh * top) + int(oh * 0.02)
    elif pos == "center":
        y0 = (oh - block) // 2
    else:  # bottom caption, above platform UI
        y0 = int(oh * (1 - bot)) - block - int(oh * 0.02)
    a = int(255 * alpha)
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        x = (ow - tw) / 2; y = y0 + i * lh
        if size != "title":
            pad = sz * 0.35
            d.rounded_rectangle([x - pad, y - pad * 0.4, x + tw + pad, y + sz * 1.05 + pad * 0.4], radius=int(pad), fill=(0, 0, 0, int(150 * alpha)))
        d.text((x, y), ln, font=f, fill=(255, 255, 255, a))
    return {"font_px": sz, "y0": y0, "y1": y0 + block, "lines": len(lines)}


def text_alpha(t, t0, t1, fade=0.35):
    if t < t0 or t > t1:
        return 0.0
    return min(1.0, (t - t0) / fade, (t1 - t) / fade)


def measure_encoded(wav):
    """Integrated loudness and true peak of the mix AFTER the AAC encode used for the final files
    (the encode moves the true peak, so measuring the wav alone let -0.6 dBTP through)."""
    import re, tempfile
    with tempfile.TemporaryDirectory() as d:
        m4a = os.path.join(d, "probe.m4a")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "48000", "-c:a", "aac", "-b:a", "192k", m4a], check=True)
        out = subprocess.run(["ffmpeg", "-nostats", "-i", m4a, "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", out)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)[-1])


def master_audio(wav, I=-14.0, TP=-1.5, tries=3, tol=1.0):
    """Master the mix to I LUFS / TP dBTP as measured on the encoded file: gain + oversampled peak limiter,
    corrected from the measurement at most `tries` times (bounded, no open-ended retry). Returns the new wav path."""
    dst = wav.replace(".wav", "_master.wav")
    i0, _ = measure_encoded(wav)
    gain, lim = I - i0, TP - 1.0   # limiter ceiling starts 1 dB under target: AAC adds overshoot
    for k in range(tries):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
                        f"volume={gain:.2f}dB,aresample=192000,alimiter=limit={10 ** (lim / 20):.4f}:attack=2:release=60:level=false,aresample=48000",
                        "-ar", "48000", dst], check=True)
        mi, mtp = measure_encoded(dst)
        print(f"  master pass {k + 1}: {mi:.1f} LUFS, {mtp:.1f} dBTP (gain {gain:+.1f} dB, ceiling {lim:.1f} dB)", flush=True)
        if abs(mi - I) <= tol and mtp <= TP:
            break
        gain += I - mi
        if mtp > TP:
            lim -= (mtp - TP) + 0.2
    return dst


def render(story_path, out_dir, version="v1"):
    story = json.load(open(story_path))
    os.makedirs(out_dir, exist_ok=True)
    sid = story["story_id"]
    total = sum(s["dur"] for s in story["shots"])
    layout_log = {"16x9": [], "9x16": []}
    procs = {}
    files = {}
    for a, (ow, oh) in OUT.items():
        fn = os.path.join(out_dir, f"{sid}_{a}_{version}_video.mp4")
        files[a] = fn
        procs[a] = subprocess.Popen([
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{ow}x{oh}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-maxrate", "3500k", "-bufsize", "7000k", "-g", "48", "-pix_fmt", "yuv420p", fn],
            stdin=subprocess.PIPE)
    t_global = 0.0
    caps = story.get("captions", [])
    for shot in story["shots"]:
        n = int(round(shot["dur"] * FPS))
        p = shot.get("params", {})
        for i in range(n):
            t = i / FPS
            master = scenes.paint(shot["scene"], t, shot["dur"], p)
            for a, (ow, oh) in OUT.items():
                pan = None
                if "pan" in p:
                    k = t / shot["dur"]
                    pan = p["pan"][0] + (p["pan"][1] - p["pan"][0]) * (k * k * (3 - 2 * k))
                cb = crop_box(a, shot["must_see"], pan, t / shot["dur"])
                x, y, w, h = cb
                zoom = p.get("zoom", 1.0)
                if "zoom_range" in p:
                    z0, z1 = p["zoom_range"]; k = t / shot["dur"]
                    zoom = z0 + (z1 - z0) * (k * k * (3 - 2 * k))
                if zoom != 1.0:
                    nw, nh = w / zoom, h / zoom
                    # keep must_see union centred
                    cxm = x + w / 2; cym = y + h / 2
                    x, y, w, h = cxm - nw / 2, cym - nh / 2, nw, nh
                frame = master.crop((int(x), int(y), int(x + w), int(y + h))).resize((ow, oh), Image.BILINEAR)
                vis = [round(visible_fraction(b, (x, y, w, h)), 3) for b in shot["must_see"]]
                if i == 0:
                    layout_log[a].append({"shot": shot["id"], "crop": [int(x), int(y), int(w), int(h)], "must_see_visible": vis})
                else:
                    row = layout_log[a][-1]
                    row["must_see_visible"] = [max(o, v) for o, v in zip(row["must_see_visible"], vis)]
                for tx in shot.get("text", []):
                    al = text_alpha(t, tx["t"][0], tx["t"][1])
                    if al > 0:
                        info = draw_text(frame, a, tx["s"], tx["pos"], tx.get("size", "body"), al)
                        if i == n // 2:
                            layout_log[a][-1].setdefault("text", []).append({"s": tx["s"], **info})
                tg = t_global + t
                for c in caps:
                    al = text_alpha(tg, c["t"][0], c["t"][1])
                    if al > 0:
                        info = draw_text(frame, a, c["s"], "bottom", "caption", al)
                        if i == n // 2:
                            layout_log[a][-1].setdefault("captions", []).append({"s": c["s"], **info})
                # fade from/to black at story start/end
                fg = min(1.0, tg / 0.6, (total - tg) / 0.8)
                if fg < 1.0:
                    arr = (np.asarray(frame, dtype=np.float32) * max(fg, 0)).astype(np.uint8)
                    procs[a].stdin.write(arr.tobytes())
                else:
                    procs[a].stdin.write(frame.tobytes())
        t_global += shot["dur"]
        print(f"  rendered {shot['id']} ({t_global:.0f}/{total}s)", flush=True)
    for pr in procs.values():
        pr.stdin.close(); pr.wait()
    # sound design (same mix for both, stereo; panning follows the 16:9 geography)
    wav = os.path.join(out_dir, f"{sid}_{version}_mix.wav")
    sound.mix(story, wav)
    wav = master_audio(wav)
    finals = {}
    for a, fn in files.items():
        out = os.path.join(out_dir, f"{sid}_{a}_{version}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", fn, "-i", wav,
                        "-ar", "48000",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                        "-movflags", "+faststart", out], check=True)
        os.remove(fn)
        finals[a] = out
    # sidecar captions (SRT) for both platforms
    srt = os.path.join(out_dir, f"{sid}_{version}.en.srt")
    with open(srt, "w") as fh:
        for k, c in enumerate(caps, 1):
            def ts(v):
                h = int(v // 3600); m = int(v % 3600 // 60); s = v % 60
                return f"{h:02d}:{m:02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
            fh.write(f"{k}\n{ts(c['t'][0])} --> {ts(c['t'][1])}\n{c['s']}\n\n")
    manifest = {"story_id": sid, "version": version, "files": {}, "srt": os.path.basename(srt),
                "layout": layout_log, "story_sha256": hashlib.sha256(open(story_path, 'rb').read()).hexdigest()}
    for a, fn in finals.items():
        manifest["files"][a] = {"path": os.path.basename(fn), "sha256": hashlib.sha256(open(fn, 'rb').read()).hexdigest(),
                                "bytes": os.path.getsize(fn)}
    json.dump(manifest, open(os.path.join(out_dir, f"{sid}_{version}_manifest.json"), "w"), indent=2)
    return manifest


if __name__ == "__main__":
    m = render(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "v1")
    print(json.dumps(m["files"], indent=2))
