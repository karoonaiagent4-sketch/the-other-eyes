"""R&D test: "First Light" - photoreal ant POV (STORY-004 candidate, 9:16 only).

1. Stills: FLUX.1 [schnell] on Cloudflare Workers AI (free tier), 2 seeds per shot, 8 steps.
   OFFLINE=1 draws placeholder gradients instead (to test the pipeline without a key).
2. Motion (v2): camera window = affine (push-in, tilt-up, crawl bob) + per-pixel motion from motion.py:
   Depth Anything V2 Small parallax, wind field on the grass (synced to the wind sound), pollen, handheld drift.
   One cv2.remap per frame, piped to ffmpeg. Still not generated video: nothing new appears that isn't in the still.
3. Sound: event-driven synthesis (numpy), linear gain to -14 LUFS + true-peak limiter.
4. Captions burned in + SRT; story JSON + manifest; the team's worker/review.py, unchanged.

Usage (repo root):  python3 rnd/ant_pov/make.py            # generate + render
                    PICK="S01:1,S04:2" python3 rnd/ant_pov/make.py   # choose seeds, reuse stills
"""
import glob, hashlib, json, math, os, re, subprocess, sys, time, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motion

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out"); STILLS = os.path.join(OUT, "stills")
os.makedirs(STILLS, exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "worker"))
SID, V = os.environ.get("SID", "ANT-TEST-001"), os.environ.get("VER", "v2")
W, H, FPS = 1080, 1920, 30
OFFLINE = os.environ.get("OFFLINE") == "1"

STYLE = ("extreme macro photograph taken with a probe lens at ground level, natural morning light, "
         "shallow depth of field, photorealistic, true-to-life colours, fine detail, no text, no watermark")
SHOTS = [
    dict(id="S01", start=0.0, end=3.5, scene="tunnel", move="push", focus=(0.5, 0.42), z=(1.0, 1.35),
         prompt="inside a narrow ant tunnel in dark moist soil, looking up a shaft toward a small round opening of bright daylight, soil grains and fine roots on the tunnel walls",
         pov="Ant, 2 mm, inside the nest looking up at the exit", look="the bright exit"),
    dict(id="S02", start=3.5, end=8.0, scene="emerge", move="crawl", focus=(0.5, 0.52), z=(1.0, 1.18),
         prompt="view from the soil surface at the rim of an ant nest hole, crumbs of excavated soil in the foreground, blades of lawn grass towering like a green forest beyond, sun behind the grass, dew drops glowing",
         pov="Ant, eyes 1 mm above the soil, crawling out", look="grass blades taller than trees"),
    dict(id="S03", start=8.0, end=11.5, scene="reveal", move="push", focus=(0.5, 0.55), z=(1.0, 1.25),
         prompt="a single black garden ant standing at the rim of its nest hole in dry soil, head raised and antennae lifted toward the sky, lawn grass blades behind it, seen at the ant's eye level",
         pov="Observer at the ant's eye level, 3 cm away", look="the ant raising its antennae"),
    dict(id="S04", start=11.5, end=16.5, scene="look_up", move="tilt", focus=(0.5, 0.5), z=(1.0, 1.0),
         prompt="looking straight up from the ground between tall blades of lawn grass that converge toward a bright blue morning sky with soft white clouds, sun flare through the blades, dew drops on the grass",
         pov="Ant looking straight up", look="the sky framed by grass"),
    dict(id="S05", start=16.5, end=21.0, scene="sky", move="drift", focus=(0.5, 0.64), z=(1.0, 1.1),
         prompt="looking up from the ground through a circle of lawn grass blades at a huge open blue sky, a single dandelion seed drifting high above in sunlight",
         pov="Ant looking up, sky everywhere", look="the open sky"),
]
CAPTIONS = [
    dict(s="[soil grains trickle in the dark]", start=0.4, end=3.3),
    dict(s="[dry soil crumbles underfoot]", start=3.8, end=6.0),
    dict(s="[wind moves through the grass]", start=11.6, end=14.0),
]
TITLE = dict(s="First Light", start=18.0, end=21.0)
EV = dict(step_out=4.0, look_up=11.5)          # key sound events (seconds)
DUR = SHOTS[-1]["end"]


# ---------------------------------------------------------------- stills
def gen_stills():
    picks = dict(p.split(":") for p in os.environ.get("PICK", "").split(",") if ":" in p)
    meta = {}
    for k, sh in enumerate(SHOTS):
        sh["files"] = []
        for j, seed in enumerate((1000 + 17 * k, 2000 + 31 * k), 1):
            fn = os.path.join(STILLS, f"{sh['id']}_s{j}.png")
            if not os.path.exists(fn):
                if OFFLINE:
                    a = np.linspace(0, 1, 1024)[:, None] * np.ones((1, 1024))
                    rgb = np.stack([60 + 120 * a, 90 + 100 * a * (k % 2), 40 + 160 * a * (k > 2)], -1)
                    Image.fromarray(rgb.astype(np.uint8)).save(fn)
                else:
                    cf_flux(f"{sh['prompt']}. {STYLE}", fn, seed)
            sh["files"].append(fn)
            meta[os.path.basename(fn)] = dict(prompt=sh["prompt"] + ". " + STYLE, seed=None, model="@cf/black-forest-labs/flux-1-schnell" if not OFFLINE else "placeholder", steps=8)
        sh["use"] = sh["files"][int(picks.get(sh["id"], "1")) - 1]
    json.dump(meta, open(os.path.join(OUT, "stills_manifest.json"), "w"), indent=1)


def cf_flux(prompt, out_path, seed):
    import base64, llm
    acct, tok = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]
    llm._budget(llm.NEURONS_PER_IMAGE * 2)
    # Workers AI's FLUX.1 schnell schema rejects "seed" (error 5006, checked 2026-12-07), so stills cannot be
    # re-made identically: keep the generated files as assets and pick between candidates instead.
    body = {"prompt": prompt, "steps": 8}
    for attempt in range(3):
        try:
            out = llm._req(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell", body, {"Authorization": f"Bearer {tok}"})
            break
        except Exception as e:
            detail = e.read()[:600].decode("utf-8", "replace") if hasattr(e, "read") else ""
            print("flux retry", attempt, str(e)[:200], detail); time.sleep(5)
            if False and attempt == 0 and getattr(e, "code", 0) == 400:      # diagnose: does a minimal request work?
                try:
                    llm._req(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell", {"prompt": "a green leaf"}, {"Authorization": f"Bearer {tok}"})
                    print("minimal request OK -> the problem is in our body (steps/seed/prompt)")
                    body = {"prompt": prompt[:2000], "steps": 4}
                except Exception as e2:
                    print("minimal request also fails:", str(e2)[:200], e2.read()[:600].decode("utf-8", "replace") if hasattr(e2, "read") else "")
    else:
        raise RuntimeError("FLUX request failed 3 times")
    llm._count("cf_images"); llm._count("cf_neurons", llm.NEURONS_PER_IMAGE * 2)
    open(out_path, "wb").write(base64.b64decode(out["result"]["image"]))
    print("still", os.path.basename(out_path), "seed", seed)


# ---------------------------------------------------------------- picture
def font(px, bold=False):
    c = glob.glob(f"/usr/share/fonts/**/Inter-{'Bold' if bold else 'SemiBold'}.otf", recursive=True) or glob.glob("/usr/share/fonts/**/DejaVuSans-Bold.ttf", recursive=True)
    return ImageFont.truetype(c[0], px)


def ease(x):
    x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)


def prepare_base(fn):
    """Upscale the 1024x1024 still so a 9:16 window can move inside it; gentle unsharp after the upscale."""
    im = Image.open(fn).convert("RGB")
    s = 2200 / im.width
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def window(sh, t):
    """Centre (fx, fy as fraction of base) and zoom for shot sh at absolute time t."""
    k = (t - sh["start"]) / (sh["end"] - sh["start"]); e = ease(k)
    fx, fy = sh["focus"]; z = sh["z"][0] + (sh["z"][1] - sh["z"][0]) * e
    if sh["move"] == "crawl":                    # ant steps: small vertical bob at ~3 steps/s, fading as it stops
        fy += 0.004 * math.sin(2 * math.pi * 3.0 * (t - sh["start"])) * (1 - e)
        fx += 0.03 * (e - 0.5)
    if sh["move"] == "tilt":                     # tilt up: window travels from bottom (grass) to top (sky)
        fy = 0.66 - 0.32 * ease(k * 1.25)
    if sh["move"] == "drift":
        fx += 0.02 * math.sin(k * math.pi)
    return fx, fy, z


def render_frame(base, sh, t):
    fx, fy, z = window(sh, t)
    bw, bh = base.size
    ch = bh / z * 0.98; cw = ch * W / H              # window in base pixels (9:16)
    cx = min(max(fx * bw, cw / 2), bw - cw / 2); cy = min(max(fy * bh, ch / 2), bh - ch / 2)
    a = cw / W                                     # base px per output px
    rot = 0.0
    if sh["move"] == "drift":
        rot = math.radians(2.0 * ((t - sh["start"]) / (sh["end"] - sh["start"]) - 0.5))
    c, s = math.cos(rot), math.sin(rot)
    # affine: output (x,y) -> base (a*(c*(x-W/2) - s*(y-H/2)) + cx, ...)
    coeffs = (a * c, -a * s, cx - a * c * W / 2 + a * s * H / 2, a * s, a * c, cy - a * s * W / 2 - a * c * H / 2)
    return coeffs


def parallax(sh, t):
    """How far near pixels move relative to the median depth (base px; z = extra zoom for near pixels)."""
    k = (t - sh["start"]) / (sh["end"] - sh["start"]); e = ease(k)
    m = sh["move"]
    if m == "push":   return dict(z=(0.10 if sh["id"] == "S01" else 0.07) * e)
    if m == "crawl":  return dict(x=70 * (e - 0.5), y=12 * math.sin(2 * math.pi * 3.0 * (t - sh["start"])) * (1 - e), z=0.04 * e)
    if m == "tilt":   return dict(y=-50 * (ease(k * 1.25) - 0.5))
    if m == "drift":  return dict(x=45 * math.sin(k * math.pi - math.pi / 2), z=0.02 * e)
    return {}


def wind_at(t):
    """Gust envelope shared by the grass sway, pollen and (by timing) the wind sound cue at look_up."""
    if t < SHOTS[1]["start"]: return 0.0
    g = EV["look_up"]
    w = 0.35
    if t >= g - 0.3: w += 0.65 * min(1, (t - g + 0.3) / 0.5) * math.exp(-max(0, t - g - 0.8) / 2.5)
    return w


def overlay(img, t, layout):
    d = ImageDraw.Draw(img, "RGBA")
    for c in CAPTIONS:
        if c["start"] <= t <= c["end"]:
            al = min(1, (t - c["start"]) / 0.15, (c["end"] - t) / 0.2)
            f = font(52); tw = d.textlength(c["s"], font=f); x = (W - 140 - tw) / 2 + 30; y = 1480
            d.rounded_rectangle([x - 22, y - 10, x + tw + 22, y + 62], 14, fill=(0, 0, 0, int(140 * al)))
            d.text((x, y), c["s"], font=f, fill=(255, 255, 255, int(255 * al)))
    if t >= TITLE["start"]:
        al = min(1, (t - TITLE["start"]) / 0.6); f = font(96, True)
        tw = d.textlength(TITLE["s"], font=f); x = (W - tw) / 2
        y = 1080                                     # over the dark grass, not the sun
        sh_ = Image.new("RGBA", img.size, (0, 0, 0, 0)); ImageDraw.Draw(sh_).text((x, y + 4), TITLE["s"], font=f, fill=(0, 0, 0, int(200 * al)))
        img.paste(sh_.filter(ImageFilter.GaussianBlur(10)), (0, 0), sh_.filter(ImageFilter.GaussianBlur(10)))
        d = ImageDraw.Draw(img, "RGBA")
        d.text((x, y), TITLE["s"], font=f, fill=(255, 255, 255, int(255 * al)))
    return img


def grade(arr, t, sh):
    """Vignette, film grain, and the light-burst as the ant leaves the tunnel."""
    out = arr.astype(np.float32) * VIG[..., None]
    rng = np.random.default_rng(int(t * FPS))
    out += rng.normal(0, 1.6, out.shape[:2])[..., None]
    if 3.1 <= t < 3.5:                               # exit glare up to the cut
        out = out + (255 - out) * ease((t - 3.1) / 0.4)
    if 3.5 <= t < 3.9:                               # eyes adjust after the cut
        out = out + (255 - out) * (1 - ease((t - 3.5) / 0.4))
    return np.clip(out, 0, 255).astype(np.uint8)


VIG = None
TIMES = {}


def render_video(path):
    global VIG
    yy, xx = np.mgrid[0:H, 0:W]
    VIG = (1 - 0.28 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 2).astype(np.float32)
    t0 = time.time()
    warp = {sh["id"]: motion.Warper(prepare_base(sh["use"]), motion.depth_for(sh["use"]), W, H) for sh in SHOTS}
    TIMES["depth_s"] = round(time.time() - t0, 1)
    for l in motion.LOG: print("  ", l)
    pollen = motion.Pollen(W, H)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", "9M", "-bufsize", "18M", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    n = int(DUR * FPS)
    for i in range(n):
        t = i / FPS
        sh = next(s for s in SHOTS if s["start"] <= t < s["end"]) if t < DUR else SHOTS[-1]
        wd = wind_at(t)
        img = Image.fromarray(warp[sh["id"]].frame(render_frame(warp[sh["id"]].sz, sh, t), parallax(sh, t), wd, t))
        # whip between ground and sky (S03 -> S04): 5 frames of vertical motion blur
        if sh["id"] == "S04" and t - sh["start"] < 5 / FPS:
            img = img.filter(ImageFilter.BoxBlur(6))
        arr = grade(np.asarray(img), t, sh)
        if sh["id"] != "S01": arr = pollen.draw(arr, t, wd, alpha=min(1, (t - 3.6) / 1.0))
        img = overlay(Image.fromarray(arr), t, None)
        ff.stdin.write(img.tobytes())
    ff.stdin.close(); ff.wait()


# ---------------------------------------------------------------- sound
SR = 48000


def lp_fast(x, n):
    return np.convolve(x, np.ones(n) / n, mode="same")


def place(buf, sig, t0, pan=0.0, g=1.0):
    i0 = int(t0 * SR); i1 = min(len(buf), i0 + len(sig))
    if i0 >= len(buf) or i1 <= i0: return
    l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    buf[i0:i1, 0] += sig[: i1 - i0] * g * l; buf[i0:i1, 1] += sig[: i1 - i0] * g * r


def grain(rng, dur=0.012, bright=0.7):
    n = int(dur * SR); x = rng.standard_normal(n) * np.exp(-np.arange(n) / (n / 5))
    # band 1.6-9.6 kHz (moving-average nulls): audible on phone speakers and inside review.py's 16 kHz check;
    # a plain high-pass put most of the energy above 8 kHz, where neither hears it
    return lp_fast(x, 5 if bright > 0.5 else 8) - lp_fast(x, 30)


def rms_to(x, db):
    """Scale a signal so its RMS (over its non-silent part) sits at db dBFS: levels are set on purpose, not by accident."""
    r = np.sqrt(np.mean(x[np.abs(x) > 1e-6] ** 2)) if np.any(np.abs(x) > 1e-6) else 1
    return x / r * 10 ** (db / 20)


def make_sound(raw):
    rng = np.random.default_rng(4)
    N = int(DUR * SR); t = np.arange(N) / SR; buf = np.zeros((N, 2))
    fade = lambda a, b, w=0.3: np.clip((t - a) / w, 0, 1) * np.clip((b - t) / w, 0, 1)
    # tunnel: muffled low room tone + sparse grains trickling down the walls
    rumble = rms_to(lp_fast(rng.standard_normal(N), 300), -42) * fade(0, 3.7, 0.4)
    buf += rumble[:, None]
    for _ in range(30):
        place(buf, rms_to(grain(rng, 0.01, 0.4), -36), rng.uniform(0.2, 3.3), rng.uniform(-0.5, 0.5), rng.uniform(0.5, 1.0))
    # outside: wind in the grass (slow gusts), dips under the first steps, a little wider when looking up
    gust = 0.7 + 0.3 * np.sin(2 * np.pi * 0.23 * t) * np.sin(2 * np.pi * 0.07 * t + 1)
    env = np.clip((t - 3.5) / 0.6, 0, 1) * (1 - 0.6 * np.exp(-((t - EV["step_out"] - 0.3) ** 2) / 0.25)) * (1 + 0.4 * np.clip((t - EV["look_up"]) / 0.6, 0, 1))
    for ch in (0, 1):
        n1 = rng.standard_normal(N)
        wind = rms_to(lp_fast(n1, 3) - lp_fast(n1, 40), -34) + rms_to(lp_fast(rng.standard_normal(N), 90), -30)
        buf[:, ch] += wind * gust * env
    # KEY: dry soil crumbles under the ant's first steps out (contact), starts exactly at EV["step_out"]
    # (a crumble is a burst of many micro-grains, not one click: a single spike gets crushed by the limiter)
    for k in range(9):
        t0 = EV["step_out"] + k * 0.11 + (rng.uniform(0, 0.02) if k else 0)
        for j in range(14 if k == 0 else 7):
            place(buf, rms_to(grain(rng, 0.012, 0.6), -27 if k == 0 else -31), t0 + (j * 0.005 if k == 0 else rng.uniform(0, 0.05)), rng.uniform(-0.2, 0.2))
    # crawl steps (tiny, close) during S02
    for k in range(int((7.8 - 4.9) * 6)):
        place(buf, rms_to(grain(rng, 0.008, 0.9), -28), 4.9 + k / 6 + rng.uniform(0, 0.02), rng.uniform(-0.3, 0.3))
    # KEY: wind gust swells as the view tilts up to the sky
    n = int(1.6 * SR); a = np.arange(n) / SR
    gsig = rms_to(lp_fast(rng.standard_normal(n), 8), -20) * np.minimum(1, a / 0.04) * np.exp(-a / 0.9)
    place(buf, gsig, EV["look_up"], 0.1)
    # dandelion seed: one soft high shimmer (no music)
    n = int(2.5 * SR); a = np.arange(n) / SR
    place(buf, rms_to(np.sin(2 * np.pi * 2200 * a + 3 * np.sin(2 * np.pi * 5 * a)), -36) * np.sin(np.pi * a / 2.5), 17.0, 0.3)
    buf /= np.abs(buf).max() / 0.8
    with wave.open(raw, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((buf * 32767).astype(np.int16).tobytes())
    m = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    I = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", m)[-1]); g = -13.1 - I
    norm = raw.replace(".wav", "_norm.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af",
                    f"aresample=192000,volume={g:.2f}dB,alimiter=limit=0.72:attack=0.5:release=60:level=false,alimiter=limit=0.72:attack=0.1:release=20:level=false,aresample=48000", norm], check=True)
    return norm


# ---------------------------------------------------------------- package + QA
def ts(x):
    ms = int(round(x * 1000)); return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def package(mp4):
    def cue(sh, t_abs, **k): return {"t": round(t_abs - sh["start"], 3), **k}
    S = {s["id"]: s for s in SHOTS}
    cues = {
        "S01": [cue(S["S01"], 0.0, synth="soil", src="soil grains trickling down the tunnel walls", role="ambient", pan=0, dist="close", key=False, dur=3.5)],
        "S02": [cue(S["S02"], EV["step_out"], synth="crumble", src="dry soil crumbling under the ant's first steps", role="contact", pan=0, dist="close", key=True, dur=1.0),
                cue(S["S02"], 4.9, synth="steps", src="tiny steps on soil", role="protagonist", pan=0, dist="close", key=False, dur=2.9)],
        "S03": [cue(S["S03"], 8.0, synth="wind", src="breeze in the grass", role="ambient", pan=0, dist="mid", key=False, dur=3.5)],
        "S04": [cue(S["S04"], EV["look_up"], synth="gust", src="wind gust through the grass as the ant looks up", role="clue", pan=0.1, dist="close", key=True, dur=1.6)],
        "S05": [cue(S["S05"], 16.5, synth="wind", src="open-sky wind, a seed drifting", role="ambient", pan=0, dist="far", key=False, dur=4.5)],
    }
    story = {"story_id": SID, "title": TITLE["s"], "kind": "R&D test: photoreal POV (stills + 2.5D motion)",
             "protagonist": {"type": "animal", "name": "black garden ant", "pov_height_cm": 0.2},
             "central_question": "What does the world look like the first time an ant comes out of the nest?",
             "answer": "Grass like a forest, then a sky bigger than anything.",
             "shots": [{"id": s["id"], "dur": round(s["end"] - s["start"], 3), "scene": "ant_" + s["scene"], "pov": s["pov"],
                        "camera": s["move"], "action": s["look"], "sound_cues": cues[s["id"]], "must_see": [[0.3, 0.3, 0.7, 0.62]]} for s in SHOTS]}
    json.dump(story, open(os.path.join(OUT, f"{SID}.json"), "w"), indent=1)
    with open(os.path.join(OUT, f"{SID}_{V}.en.srt"), "w") as f:
        for i, c in enumerate(CAPTIONS, 1):
            f.write(f"{i}\n{ts(c['start'])} --> {ts(c['end'])}\n{c['s']}\n\n")
    layout = []
    for s in SHOTS:
        row = {"shot": s["id"], "crop": [0, 0, W, H], "must_see_visible": [1.0]}
        cs = [c for c in CAPTIONS if s["start"] <= c["start"] < s["end"]]
        if cs: row["captions"] = [{"s": c["s"], "font_px": 52, "y0": 1480, "y1": 1542, "lines": 1} for c in cs]
        if s["id"] == "S05": row["text"] = [{"s": TITLE["s"], "font_px": 96, "y0": 1080, "y1": 1196, "lines": 1}]
        layout.append(row)
    man = {"story_id": SID, "version": V, "files": {"9x16": {"path": os.path.basename(mp4), "sha256": hashlib.sha256(open(mp4, "rb").read()).hexdigest(), "bytes": os.path.getsize(mp4)}},
           "srt": f"{SID}_{V}.en.srt", "layout": {"9x16": layout}, "stills": "stills_manifest.json"}
    json.dump(man, open(os.path.join(OUT, f"{SID}_{V}_manifest.json"), "w"), indent=1)
    import review
    rep = review.run(os.path.join(OUT, f"{SID}.json"), OUT, V, None)
    for a, f in rep["files"].items():
        print(a, f["verdict"], json.dumps(f["checks"].get("loudness")), "key cues", f["checks"].get("key_sound_cues_checked"), "failed", f["checks"].get("key_sound_cues_failed"))
        for i in f["issues"]: print("  ", i.get("severity"), i.get("timecode"), i.get("problem") or i.get("issue"))
        for r in f["hold_reasons"]: print("  HOLD:", r)


if __name__ == "__main__":
    t0 = time.time(); os.environ.setdefault("QUOTA_FILE", os.path.join(ROOT, "state", "quota.json"))
    gen_stills(); t1 = time.time()
    video = os.path.join(OUT, "picture.mp4"); render_video(video); t2 = time.time()
    norm = make_sound(os.path.join(OUT, "mix_raw.wav"))
    mp4 = os.path.join(OUT, f"{SID}_9x16_{V}.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", norm, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest", mp4], check=True)
    for f in (video, os.path.join(OUT, "mix_raw.wav")): os.remove(f)
    os.replace(norm, os.path.join(OUT, "mix.wav"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf", "fps=2,scale=180:320,tile=7x6", "-frames:v", "1", os.path.join(OUT, "contact_sheet.jpg")])
    for sh in SHOTS:   # side-by-side of both seeds per shot, so a human can pick with PICK=
        ims = [Image.open(f).resize((384, 384)) for f in sh["files"]]
        o = Image.new("RGB", (776, 384)); [o.paste(im, (i * 392, 0)) for i, im in enumerate(ims)]; o.save(os.path.join(STILLS, f"{sh['id']}_pick.jpg"), quality=85)
    package(mp4); t3 = time.time()
    json.dump({"stills_s": round(t1 - t0, 1), "render_s": round(t2 - t1, 1), "sound_mux_qa_s": round(t3 - t2, 1), **TIMES, "frames": int(DUR * FPS),
               "runner": os.environ.get("RUNNER_NAME", "local"), "nproc": os.cpu_count()}, open(os.path.join(OUT, "timings.json"), "w"), indent=1)
    print("done", json.load(open(os.path.join(OUT, "timings.json"))))
