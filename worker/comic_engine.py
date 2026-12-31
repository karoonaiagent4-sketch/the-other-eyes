"""Daily comic format (owner-approved 2026-12-10): an animal narrates what it sees humans do, drawn in comic style B,
voiced by Chatterbox (open source) with the approved female voice ("voice 2"), one vertical clip for YouTube Shorts
and Facebook Reels.

An episode is a hand-written JSON file in episodes/comic/ (see episodes/comic/README.md):
  lines   - the narration, one sentence each; scene timing follows the voice
  scenes  - from which line each scene starts, its background, and what is in it
  fact    - the real fact card, with its source; sources[] go into the description
"""
import hashlib, json, math, os, re, subprocess, sys
import numpy as np, cairo, soundfile as sf

sys.path.insert(0, os.path.dirname(__file__))
import comic_art as A
import comic_zoo as Z
A.BACKGROUNDS.update(Z.BACKGROUNDS)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS = A.W, A.H, A.FPS
SR = 48000
VOICE_REF = os.path.join(ROOT, "assets", "voice", "ref_heart.wav")   # synthetic reference (Kokoro af_heart), no real person's voice
VOICE_ENGINE = os.environ.get("TOE_TTS", "chatterbox")                # "kokoro" only for local layout tests
TAIL = 1.8


# ------------------------------------------------------------------ voice
_cb = None


def _chatterbox(text):
    global _cb
    if _cb is None:
        from chatterbox.tts import ChatterboxTTS
        _cb = ChatterboxTTS.from_pretrained(device="cpu")
    wav = _cb.generate(text, audio_prompt_path=VOICE_REF, exaggeration=0.6, cfg_weight=0.4)
    return wav.squeeze(0).numpy().astype(np.float64), _cb.sr


def _kokoro(text):
    from kokoro_onnx import Kokoro
    d = os.path.expanduser("~/.cache/toe/kokoro")
    k = Kokoro(os.path.join(d, "kokoro-v1.0.onnx"), os.path.join(d, "voices-v1.0.bin"))
    a, sr = k.create(text, voice="af_heart", speed=1.0, lang="en-us")
    return np.asarray(a, np.float64), sr


def _trim(a, sr):
    idx = np.where(np.abs(a) > 0.01)[0]
    if not len(idx): return a
    return a[max(0, idx[0] - int(0.03 * sr)): idx[-1] + int(0.08 * sr)]


def _max_len(text):   # a generous ceiling: ~2.6 words/s plus a second; longer means the model rambled
    return 1.0 + len(text.split()) / 2.6 * 1.6


def voice(lines, pauses, wd):
    """One take per line (cached by text), trimmed, joined with pauses. Returns (wav_path, [[start, end, text], ...])."""
    vd = os.path.join(wd, "vo"); os.makedirs(vd, exist_ok=True)
    segs, tim, t, sr0 = [], [], 0.0, None
    for i, line in enumerate(lines):
        key = hashlib.sha1(f"{VOICE_ENGINE}|{line}".encode()).hexdigest()[:12]
        p = os.path.join(vd, f"{i:02d}_{key}.wav")
        if not os.path.exists(p):
            best = None
            for attempt in range(3):
                a, sr = (_chatterbox if VOICE_ENGINE == "chatterbox" else _kokoro)(line)
                a = _trim(a, sr)
                if best is None or len(a) < len(best[0]): best = (a, sr)
                if len(a) / sr <= _max_len(line): break
                print(f"voice: line {i} ran long ({len(a) / sr:.1f}s), retrying", flush=True)
            a, sr = best
            if len(a) / sr > _max_len(line): raise RuntimeError(f"voice line {i} still too long after 3 takes: {line!r}")
            sf.write(p, a, sr)
        a, sr = sf.read(p)
        if sr != SR: a = np.interp(np.arange(int(len(a) * SR / sr)) / SR, np.arange(len(a)) / sr, a)
        gap = float(pauses.get(str(i), 0.30))
        tim.append([round(t, 3), round(t + len(a) / SR, 3), line]); segs += [a, np.zeros(int(SR * gap))]; t += len(a) / SR + gap
    out = os.path.join(wd, "vo.wav"); sf.write(out, np.concatenate(segs), SR)
    return out, tim


# ------------------------------------------------------------------ sound (all generated here: original, free)
def tone(f, dur, amp=0.3, decay=6.0):
    t = np.arange(int(SR * dur)) / SR
    return amp * np.sin(2 * np.pi * f * t) * np.exp(-decay * t)


def music(total):
    out = np.zeros(int(SR * (total + 1))); beat = 60 / 112
    mel = [0, 4, 7, 9, 7, 4, 2, 4, 0, 2, 4, 7, 9, 12, 9, 7]; bass = [-12, -12, -5, -5, -7, -7, -5, -5]
    n = 0; t = 0.0
    while t < total:
        i = int(t * SR); f = 523.25 * 2 ** (mel[n % 16] / 12)
        s = tone(f, 0.35, 0.10, 9); s[:int(SR * 0.2)] += tone(f * 2, 0.2, 0.03, 14)
        out[i:i + len(s)] += s[:len(out) - i]
        if n % 2 == 0:
            s = tone(130.81 * 2 ** (bass[(n // 2) % 8] / 12), 0.5, 0.12, 5); out[i:i + len(s)] += s[:len(out) - i]
        n += 1; t += beat / 2
    return out


def sfx_pop():
    t = np.arange(int(SR * 0.18)) / SR; f = 900 * np.exp(-t * 18) + 200
    return 0.45 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 20)


def sfx_record():
    t = np.arange(int(SR * 0.45)) / SR; f = 700 * np.exp(-t * 6)
    return 0.25 * np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.exp(-t * 4)


def sfx_keys():
    out = np.zeros(int(SR * 0.9)); rng = np.random.default_rng(3)
    for k in range(9):
        i = int(SR * (0.08 * k + rng.uniform(0, 0.03))); n = int(SR * 0.03)
        out[i:i + n] += 0.35 * rng.standard_normal(n) * np.exp(-np.arange(n) / (SR * 0.006))
    return out


def sfx_whoosh(dur=0.45):
    n = int(SR * dur); x = np.random.default_rng(3).standard_normal(n)
    X = np.fft.rfft(x); f = np.fft.rfftfreq(n, 1 / SR); X *= np.exp(-((np.log(f + 1) - np.log(1400)) ** 2) / 0.9)
    y = np.fft.irfft(X, n); y /= np.abs(y).max(); tt = np.linspace(0, 1, n)
    return 0.22 * y * np.sin(np.pi * tt ** 0.7) ** 2


def sfx_jingle():   # keys
    out = np.zeros(int(SR * 0.6))
    for k, f in enumerate((2400, 3100, 2700, 3500, 2900)):
        s = tone(f, 0.3, 0.08, 18); i = int(SR * 0.07 * k); out[i:i + len(s)] += s[:len(out) - i]
    return out


SFX = {"pop": sfx_pop, "record": sfx_record, "keys": sfx_keys, "jingle": sfx_jingle,
       "boop": lambda: tone(380, 0.12, 0.25, 18), "ding": lambda: tone(1320, 0.6, 0.18, 5)}


# ------------------------------------------------------------------ post (halftone shading, comic style B)
_DOTS = None


def _dots():
    global _DOTS
    if _DOTS is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); P = 14.0
        d = np.hypot((xx % P) - P / 2, (yy % P) - P / 2); light = (xx / W) * 0.45 + (yy / H) * 0.55
        _DOTS = (1 - 0.28 * (d < (light.clip(0.35, 1.0) - 0.35) / 0.65 * P * 0.42)).astype(np.float32)[..., None]
    return _DOTS


# ------------------------------------------------------------------ episode
CHAR = {"cat": A.cat, "dog": A.dog, "pigeon": A.pigeon, "woman": A.woman, "man": A.man, **Z.ZOO}
PROP = {"cake": A.cake, "ball": A.ball, "mat": A.mat, "treats": A.treats, "sandwich": A.sandwich, "laptop": A.laptop, "sofa": A.sofa, "shoes": A.shoes, "keys": A.keys, "book": A.book,
        "bowl": A.bowl, "lamppost": A.lamppost, "desk": A.desk, "box": A.box, "catbed": A.catbed, "pillow": A.pillow, "easel": A.easel, **Z.PROPS}


def _fit(fn, kw):
    """Drop keywords a drawing function does not take (e.g. smug for the dog), so one template fits the whole cast."""
    import inspect
    ps = inspect.signature(fn).parameters
    if any(p.kind == p.VAR_KEYWORD for p in ps.values()): return kw
    kw = {k: v for k, v in kw.items() if k in ps}
    if "look" in kw and isinstance(ps["look"].default, int) and isinstance(kw["look"], (tuple, list)):
        kw["look"] = -1 if kw["look"][0] < 0 else 1          # the pigeon only faces left or right
    return kw


class Episode:
    def __init__(self, ep, wd):
        self.ep = ep; self.wd = wd
        self.validate()

    def validate(self):
        ep = self.ep
        for k in ("id", "series", "issue", "title", "description", "lines", "scenes", "fact", "sources"):
            if not ep.get(k): raise ValueError(f"{ep.get('id')}: missing {k}")
        n = len(ep["lines"])
        # Story rules (owner, 2026-12-12: clips must be easy to follow for a global audience). Only new-style episodes
        # (with "beats") are checked, so clips already made stay valid.
        if ep.get("hook"):
            # Retention rules, v3 format (owner, 2026-12-12: "make clips people don't swipe away"):
            # a hook from frame 0, who is talking by line 1, a tease of the payoff by line 2, short, and an ending that loops.
            b = ep.get("beats", {}); order = ["hook", "setup", "tease", "problem", "attempt", "twist", "fact", "ending"]
            if any(k not in b for k in order): raise ValueError(f"{ep['id']}: beats needs {order}")
            if b["hook"] != 0 or b["setup"] > 1 or b["tease"] > 2 or b["ending"] != n - 1: raise ValueError(f"{ep['id']}: hook is line 0, setup by line 1, tease by line 2, ending last")
            if [b[k] for k in order] != sorted(b[k] for k in order) or len({b[k] for k in order[1:]}) != len(order) - 1:
                raise ValueError(f"{ep['id']}: beats must be in order {' < '.join(order)}")
            if not re.match(r"I'm ", ep["lines"][b["setup"]]): raise ValueError(f"{ep['id']}: the setup line must say who is talking (\"I'm ...\")")
            if not ep["lines"][b["fact"]].startswith("Real fact:"): raise ValueError(f"{ep['id']}: the fact line must start with 'Real fact:'")
            if not ep.get("premise"): raise ValueError(f"{ep['id']}: premise is required")
            if n > 12: raise ValueError(f"{ep['id']}: {n} lines; keep it to 12 or fewer")
            if sum(len(l.split()) for l in ep["lines"]) > 80: raise ValueError(f"{ep['id']}: over 80 words; cut the script (aim for 25-30 s)")
            for i, l in enumerate(ep["lines"]):
                if len(l.split()) > (24 if i == b["fact"] else 14): raise ValueError(f"{ep['id']}: line {i} is too long")
        elif "beats" in ep:
            b = ep["beats"]; order = ["setup", "problem", "attempt", "twist", "fact", "ending"]
            if any(k not in b for k in order): raise ValueError(f"{ep['id']}: beats needs {order}")
            if b["setup"] != 0 or b["ending"] != n - 1: raise ValueError(f"{ep['id']}: setup must be line 0 and ending the last line")
            if [b[k] for k in order] != sorted(b[k] for k in order) or len({b[k] for k in order}) != len(order):
                raise ValueError(f"{ep['id']}: beats must be in order setup < problem < attempt < twist < fact < ending")
            if not re.match(r"I'm an? ", ep["lines"][0]): raise ValueError(f"{ep['id']}: line 0 must say who is talking (\"I'm a ...\")")
            if not ep["lines"][b["fact"]].startswith("Real fact:"): raise ValueError(f"{ep['id']}: the fact line must start with 'Real fact:'")
            if not ep.get("premise"): raise ValueError(f"{ep['id']}: premise (the banner under the title) is required")
            if n > 12: raise ValueError(f"{ep['id']}: {n} lines; keep it to 12 or fewer (one idea per clip)")
            for i, l in enumerate(ep["lines"]):
                if len(l.split()) > (24 if i == b["fact"] else 16): raise ValueError(f"{ep['id']}: line {i} is too long for one caption")
        for sc in ep["scenes"]:
            if not 0 <= sc["at"] < n: raise ValueError(f"scene at line {sc['at']} out of range")
            if sc.get("bg", "burst") not in list(A.BACKGROUNDS) + ["burst"]: raise ValueError(f"unknown background {sc['bg']}")
            for it in sc.get("items", []):
                k = it["kind"]
                if k not in CHAR and k not in PROP and k not in ("text", "tag", "bubble", "counter", "dots", "spotlight", "plinth", "leash", "fact", "stars"):
                    raise ValueError(f"unknown item kind {k}")

    def prepare(self):
        ep = self.ep
        self.vo, self.tim = voice(ep["lines"], ep.get("pauses", {}), self.wd)
        self.L = [a for a, b, s in self.tim]
        self.v3 = bool(ep.get("hook"))
        self.total = self.tim[-1][1] + (0.35 if self.v3 and ep.get("loop") else TAIL)   # a loop ends right on the last word
        sc = sorted(ep["scenes"], key=lambda s: s["at"]); self.scenes = sc
        self.cuts = [self.L[s["at"]] for s in sc[1:]]
        self.hits = sorted(self.T(s["sticker"]["at"], s["sticker"].get("dt", 0)) for s in sc if s.get("sticker"))
        self.punches = []
        if self.v3:
            self.hits = sorted(self.hits + [0.02])                       # frame 0 opens on a pop and a shake
            edges = [0.0] + self.cuts + [self.total]
            for a, b in zip(edges, edges[1:]):                           # a new framing at least every ~2.5 s
                k = a + 2.4
                while k < b - 0.9: self.punches.append(k); k += 2.4
            self.hook_until = self.tim[0][1] + 0.15

    def T(self, line, dt=0.0):
        return self.L[min(int(line), len(self.L) - 1)] + float(dt)

    # ---- items
    def _kw(self, it, t, t0):
        kw = dict(it.get("kw", {})); x, y, s = it.get("x", W / 2), it.get("y", 1000), it.get("s", 1.0)
        for ch in it.get("set", []):
            if t >= self.T(ch["at"], ch.get("dt", 0)):
                c = dict(ch.get("kw", {})); x = ch.get("x", x); y = ch.get("y", y); s = ch.get("s", s); kw.update(c)
        mv = it.get("move")
        if mv:
            ts = self.T(mv["at"], mv.get("dt", 0)); k = A.ease((t - ts) / mv.get("dur", 1.0)) if t >= ts else 0.0
            fx, fy = mv.get("from", [x, y]); tx, ty = mv["to"]; x = fx + (tx - fx) * k; y = fy + (ty - fy) * k
            if 0 < k < 1 and "walk" in it.get("anim", []): kw["step"] = t * 14
        for a in it.get("anim", []):
            if a == "bob": kw["bob"] = math.sin(t * 6) * 0.3
            elif a == "bobfast": kw["bob"] = math.sin(t * 12) * 0.6
            elif a == "tail": kw["tail"] = math.sin(t * 2.2) * 0.8 if it["kind"] == "cat" else t * 9
            elif a == "wag": kw["tail"] = t * 16
            elif a == "blink": kw["blink"] = (t % 3.1) < 0.12
            elif a == "breathe": y += math.sin(t * 3) * 6
            elif a == "shake" and t - t0 < 0.4: x += math.sin(t * 60) * 5
            elif a == "jiggle": x += math.sin(t * 40) * 8
            elif a == "glow": kw["glow"] = 0.8 + 0.2 * math.sin(t * 5)
            elif a == "type": kw["typed"] = it["typed"][:int(max(0.0, t - self.T(it["type_at"], it.get("type_dt", 0))) * 40)]
        if "look" in kw and isinstance(kw["look"], list): kw["look"] = tuple(kw["look"])
        return x, y, s, kw

    def item(self, ctx, it, t, t0):
        if "from" in it and t < self.T(it["from"], it.get("dt", 0)): return
        if "until" in it and t >= self.T(it["until"], it.get("until_dt", 0)): return
        k = it["kind"]; x, y, s, kw = self._kw(it, t, t0)
        rot = kw.pop("rot", it.get("rot", 0.0))
        if rot:
            ctx.save(); ctx.translate(x, y); ctx.rotate(rot); ctx.translate(-x, -y)
        self._draw(ctx, it, k, x, y, s, kw, t, t0)
        if rot: ctx.restore()

    def _draw(self, ctx, it, k, x, y, s, kw, t, t0):
        if k in CHAR:
            fn = CHAR[k]; kw = _fit(fn, kw)
            if it.get("shadow", True): A.shadow(ctx, fn, x, y, s, **kw)
            else: fn(ctx, x, y, s, **kw)
        elif k in PROP:
            fn = PROP[k]
            if k in ("lamppost",): fn(ctx, x, y)
            elif k == "desk": fn(ctx, y)
            elif k == "sofa": fn(ctx, y)
            elif k == "pillow": A.shadow(ctx, fn, x, y, s, t=t, **kw)
            else: A.shadow(ctx, fn, x, y, s, **kw)
        elif k == "text":
            if it.get("pop"):
                p = A.ease((t - self.T(it.get("from", 0), it.get("dt", 0))) / 0.2); ctx.save(); ctx.translate(x, y); ctx.scale(max(p, 0.02), max(p, 0.02)); x = y = 0
            A.text(ctx, it["s"], x, y, it.get("size", 70), A.COLORS[it.get("color", "white")], outline=it.get("outline", 10))
            if it.get("pop"): ctx.restore()
        elif k == "tag":
            A.tag(ctx, it["s"], x, y, it.get("size", 40), A.COLORS[it.get("bg", "white")])
            if it.get("arrow"): A.arrow(ctx, *it["arrow"])
        elif k == "bubble":
            A.bubble(ctx, it["s"], x, y, *it["tail"], size=it.get("size", 50))
        elif k == "counter":
            a, b = self.T(it["over"][0]), self.T(it["over"][1]); n = it["n0"] + (it["n1"] - it["n0"]) * min(1, max(0, (t - a) / max(0.1, b - a)))
            A.counter_box(ctx, it["fmt"].format(int(n)), x, y)
        elif k == "dots":
            n = int((t - t0) / 0.3) % 4; A.text(ctx, "." * n, x, y, 90, A.INK, outline=0)
        elif k == "spotlight":
            g = cairo.RadialGradient(x, y, 40, x, y, it.get("r", 360)); g.add_color_stop_rgba(0, 1, 1, 0.8, 0.0); g.add_color_stop_rgba(1, 0, 0, 0, 0.55)
            ctx.set_source(g); ctx.paint()
        elif k == "plinth":
            A.plinth(ctx, x, y, it.get("s", "STATUE"))
        elif k == "leash":
            A.leash(ctx, *it["from_xy"], *it["to_xy"], it.get("slack", 80))
        elif k == "fact":
            p = max(0.02, A.ease((t - t0) / 0.4)); f = self.ep["fact"]
            ctx.save(); ctx.translate(W / 2, y); ctx.scale(p, p); ctx.translate(-W / 2, -y)
            A.fact_card(ctx, f.get("head", "REAL FACT"), f["rows"], f["cite"], y); ctx.restore()
        elif k == "stars":
            ts = self.T(it["from"], it.get("dt", 0))
            for i in range(it.get("n", 5)):
                if t > ts + i * 0.12: A.star(ctx, W / 2 + (i - 2) * 150, y, 62)

    def frame(self, t):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); ctx = cairo.Context(surf)
        A.cam(ctx, t, self.cuts, self.hits, self.total, self.punches)
        sc = [s for s in self.scenes if self.L[s["at"]] <= t + 1e-6] or self.scenes[:1]; sc = sc[-1]
        t0 = self.L[sc["at"]]
        bg = sc.get("bg", "burst")
        if bg == "burst": A.action_bg(ctx, t, cy=sc.get("cy", 1050))
        else: A.BACKGROUNDS[bg](ctx)
        for it in sc.get("items", []): self.item(ctx, it, t, t0)
        st = sc.get("sticker")
        top = 560 if self.ep.get("premise") else 450          # keep stickers clear of the premise banner
        if st:
            sy = max(top, st.get("y", 560))
            if self.v3: sy = min(sy, 1260)                               # stay above the captions
            A.burst(ctx, st["text"], self.T(st["at"], st.get("dt", 0)), t, y=sy)
        ctx.restore()
        A.border(ctx)
        if self.v3:
            if t >= self.hook_until:                                     # frame 0 is image + hook only
                A.title(ctx, t, self.ep["series"], self.ep["issue"]); A.premise(ctx, self.ep["premise"])
                A.captions(ctx, t, self.tim)
            A.hook(ctx, t, self.ep["hook"], self.hook_until)
            if t > self.total - 2.6: A.text(ctx, self.ep.get("outro", "Follow for more"), W / 2, 1600, 46, (1, 1, 1), outline=10)
        else:
            A.title(ctx, t, self.ep["series"], self.ep["issue"])
            if self.ep.get("premise"): A.premise(ctx, self.ep["premise"])
            A.narration(ctx, t, self.tim)
            if t > self.total - 2.6: A.text(ctx, self.ep.get("outro", "Follow for more"), W / 2, 1700, 46, (1, 1, 1), outline=10)
        a = np.frombuffer(surf.get_data(), np.uint8).reshape(H, W, 4)[:, :, [2, 1, 0]].astype(np.float32) * _dots()
        return a.clip(0, 255).astype(np.uint8)

    # ---- audio
    def mix(self, out):
        vo, _ = sf.read(self.vo); n = int(SR * (self.total + 0.5)); m = np.zeros(n); m[:len(vo)] += vo[:n]
        env = np.convolve(np.abs(np.pad(vo, (0, max(0, n - len(vo))))[:n]), np.ones(SR // 10) / (SR // 10), mode="same")
        duck = np.convolve(np.where(env > 0.01, 0.35, 1.0), np.ones(SR // 20) / (SR // 20), mode="same")
        put = lambda s, at: (lambda i: m.__setitem__(slice(i, i + len(s[:n - i])), m[i:i + len(s[:n - i])] + s[:n - i]))(max(0, int(at * SR)))
        for a, b in self.ep.get("silence", []):
            duck[int((self.T(a) - 0.1) * SR):int(self.T(b) * SR)] = 0.0; put(sfx_record(), self.T(a) - 0.45)
        m += music(self.total)[:n] * duck[:n]
        for c in self.cuts: put(sfx_whoosh(), c - 0.25)
        for c in getattr(self, "punches", []): put(tone(1800, 0.06, 0.06, 40), c)   # tiny tick on each punch-in
        for h in self.hits: put(sfx_pop(), h)
        for fx in self.ep.get("sfx", []):
            for k in range(fx.get("n", 1)): put(SFX[fx["kind"]](), self.T(fx["at"], fx.get("dt", 0)) + k * fx.get("gap", 0.3))
        sf.write(out, np.clip(m, -1, 1), SR)

    def render(self, out):
        wav = os.path.join(self.wd, "mix.wav"); self.mix(wav)
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                              "-i", wav, "-af", "apad,loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.84:level=false", "-t", f"{self.total:.2f}",
                              "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                              "-movflags", "+faststart", out], stdin=subprocess.PIPE)
        for i in range(int(self.total * FPS)): p.stdin.write(self.frame(i / FPS).tobytes())
        p.stdin.close()
        if p.wait(): raise RuntimeError("ffmpeg failed")

    def copy(self):
        ep = self.ep
        src = "\n".join(f"• {s}" for s in ep["sources"]); tags = " ".join(ep.get("hashtags", []))
        body = (f"{ep['description']}\n\nReal fact: {' '.join(ep['fact']['rows'])}\nSources:\n{src}\n\n"
                "Story and drawings are original. Narration voice is AI-generated (open-source Chatterbox). Music and sound effects are made in-house.\n\n"
                f"{tags}").strip()
        return {"youtube": {"title": ep["title"][:95], "description": body[:4900]},
                "facebook": {"description": f"{ep['title']}\n\n{body}"[:4900]}}

    credits = {}


def qc(path, total):
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=width,height", "-of", "json", path], capture_output=True, text=True).stdout)
    dur = float(pr["format"]["duration"]); wh = [(s.get("width"), s.get("height")) for s in pr["streams"] if s.get("width")][0]
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", subprocess.run(["ffmpeg", "-i", path, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr)
    lufs = float(lufs[-1]) if lufs else None; mb = int(pr["format"]["size"]) / 1e6
    issues = []
    if not 20 <= dur <= 60: issues.append(f"duration {dur:.1f}s outside 20-60s")
    if wh != (1080, 1920): issues.append(f"size {wh}")
    if lufs is None or abs(lufs + 14) > 2: issues.append(f"loudness {lufs} LUFS")
    if mb > 45: issues.append(f"file {mb:.0f} MB (email preview limit)")
    return {"verdict": "PASS" if not issues else "HOLD", "issues": issues, "duration_s": round(dur, 2), "lufs": lufs, "size_mb": round(mb, 1)}


def produce(ep_path, wd, version="v1"):
    ep = json.load(open(ep_path)); os.makedirs(wd, exist_ok=True)
    e = Episode(ep, wd); e.prepare()
    out = os.path.join(wd, f"{ep['id']}_9x16_{version}.mp4"); e.render(out)
    return e, out, qc(out, e.total)


if __name__ == "__main__":
    # python worker/comic_engine.py episodes/comic/CX-001.json work/CX-001 [stills]
    ep = json.load(open(sys.argv[1])); wd = sys.argv[2]; os.makedirs(wd, exist_ok=True)
    e = Episode(ep, wd); e.prepare()
    if len(sys.argv) > 3 and sys.argv[3] == "stills":
        from PIL import Image
        ts = [e.L[s["at"]] + 0.9 for s in e.scenes]
        ts += [e.T(s["sticker"]["at"], s["sticker"].get("dt", 0)) + 0.5 for s in e.scenes if s.get("sticker")] + [e.total - 0.4]
        ts = sorted(ts)[:18]; cols = 6; rows = (len(ts) + cols - 1) // cols
        sh = Image.new("RGB", (270 * cols, 480 * rows))
        for i, t in enumerate(ts): sh.paste(Image.fromarray(e.frame(t)).resize((270, 480)), ((i % cols) * 270, (i // cols) * 480))
        p = os.path.join(wd, "stills.jpg"); sh.save(p, quality=85); print(p)
    else:
        out = os.path.join(wd, f"{ep['id']}_9x16_v1.mp4"); e.render(out); print(out, qc(out, e.total)); print(json.dumps(e.copy(), indent=1))
