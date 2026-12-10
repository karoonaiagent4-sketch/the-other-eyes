"""Animal-vision explainers: one animal, one key fact, 30-45 s vertical (9:16), English female voice-over.

An episode is a hand-checked JSON file in episodes/ (facts carry their sources). This module:
  1. downloads the episode's real photos (Wikimedia Commons by file title, or a direct free-licence URL) and records credits,
  2. simulates the animal's view of each photo (colour transform + optional acuity blur),
  3. records the voice-over with Kokoro (free, Apache-2.0, runs on CPU),
  4. renders 1080x1920 frames with PIL and muxes with ffmpeg (-14 LUFS / -1.5 dBTP).
Used by `python worker/pipeline.py animal` (and `animal EP-ID` for one episode).
"""
import hashlib, json, os, re, subprocess, time, urllib.parse, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS = 1080, 1920, 30
YELLOW, WHITE, CARD = (255, 214, 0), (255, 255, 255), (12, 14, 20)
FONT_DIR = os.environ.get("TOE_FONT_DIR", "/usr/share/fonts/opentype/inter/")
UA = {"User-Agent": "TheOtherEyesBot/1.0 (educational shorts; https://github.com/karoonaiagent4-sketch/the-other-eyes)"}
TTS_DIR = os.environ.get("TOE_TTS_DIR", os.path.expanduser("~/.cache/toe/kokoro"))
VOICE = os.environ.get("TOE_VOICE", "af_heart")
FREE_LICENCES = ("cc0", "public domain", "pdm", "cc by", "cc-by", "attribution")   # never NC / ND


def F(sz, w="Bold"):
    return ImageFont.truetype(os.path.join(FONT_DIR, f"Inter-{w}.otf"), sz)


# ------------------------------------------------------------------ colour science
# Dichromat simulations, Machado, Oliveira & Fernandes 2009 (severity 1.0), applied in linear RGB.
MATRICES = {
    "deutan": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "protan": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
}


def lin(a): return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
def srgb(a): a = np.clip(a, 0, 1); return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)


def transform_arr(arr, tf):
    """arr uint8 HxWx3 -> uint8, the animal's view (colour only)."""
    x = lin(arr.astype(np.float32) / 255.0)
    t = tf.get("type", "dichromat")
    if t == "dichromat":
        x = x @ np.array(MATRICES[tf.get("matrix", "deutan")]).T
    elif t == "desaturate":       # weak colour discrimination: keep luminance, scale chroma
        y = (x @ np.array([0.2126, 0.7152, 0.0722]))[..., None]
        x = y + (x @ np.array(MATRICES[tf.get("matrix", "deutan")]).T - y) * tf.get("chroma", 0.45)
    elif t == "bee":              # false-colour illustration: bee green->red, blue->green, UV->blue (UV estimated, labelled on screen)
        r, g, b = x[..., 0], x[..., 1], x[..., 2]
        bee_g = 0.25 * r + 0.75 * g
        x = np.stack([bee_g, b, 0.6 * b + 0.15 * g], -1)
    x = x * tf.get("gain", 1.0)
    return (srgb(x) * 255 + 0.5).astype(np.uint8)


def animal_view(img, tf, blur=True):
    out = Image.fromarray(transform_arr(np.asarray(img.convert("RGB")), tf))
    b = tf.get("blur", 0) if blur else 0
    return out.filter(ImageFilter.GaussianBlur(b)) if b else out


# ------------------------------------------------------------------ photos
def _get(url, raw=False, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                b = r.read()
            return b if raw else json.loads(b)
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(4 * (i + 1)); print("retry", url[:80], e)


def fetch_photo(spec, dest):
    """spec: {"commons": "File:..."} or {"url", "page", "license", "author"}. Returns credit dict; image saved at dest."""
    if "commons" in spec:
        p = {"action": "query", "format": "json", "titles": spec["commons"], "prop": "imageinfo",
             "iiprop": "url|extmetadata", "iiurlwidth": 1600}
        pg = next(iter(_get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(p))["query"]["pages"].values()))
        ii = pg["imageinfo"][0]; m = ii.get("extmetadata", {})
        cred = {"title": spec["commons"], "page": ii["descriptionurl"], "license": m.get("LicenseShortName", {}).get("value", ""),
                "author": re.sub(r"<[^>]+>", "", m.get("Artist", {}).get("value", "")).strip()[:80], "url": ii.get("thumburl") or ii["url"]}
    else:
        cred = {k: spec.get(k, "") for k in ("title", "page", "license", "author", "url")}
    if spec.get("author"): cred["author"] = spec["author"]          # episode may give a cleaner author name
    lic = cred["license"].lower()
    if not any(x in lic for x in FREE_LICENCES) or re.search(r"\bnc\b|\bnd\b|noncommercial|noderiv", lic):
        raise ValueError(f"licence not allowed for commercial reuse: {cred['license']} ({cred['page']})")
    if not os.path.exists(dest):
        time.sleep(1.0)
        open(dest, "wb").write(_get(cred["url"], raw=True))
    return cred


# ------------------------------------------------------------------ voice
def tts(lines, out_wav):
    import soundfile as sf
    from kokoro_onnx import Kokoro
    k = Kokoro(os.path.join(TTS_DIR, "kokoro-v1.0.onnx"), os.path.join(TTS_DIR, "voices-v1.0.bin"))
    segs, t, timing, sr = [], 0.0, [], 24000
    for ln in lines:
        a, sr = k.create(ln, voice=VOICE, speed=1.0, lang="en-us")
        timing.append([round(t, 2), round(t + len(a) / sr, 2), ln]); segs.append(a)
        gap = np.zeros(int(sr * 0.35), dtype=a.dtype); segs.append(gap); t += (len(a) + len(gap)) / sr
    sf.write(out_wav, np.concatenate(segs), sr)
    return timing


# ------------------------------------------------------------------ drawing helpers
def ease(x): x = min(max(x, 0.0), 1.0); return x * x * (3 - 2 * x)
def cover(img, w, h, scale=1.12):
    r = max(w / img.width, h / img.height) * scale
    return img.resize((int(img.width * r + 1), int(img.height * r + 1)), Image.LANCZOS)
def kb(big, t, w=W, h=H, z0=1.0, z1=1.08, cx=0.5, cy=0.5):
    z = z0 + (z1 - z0) * t
    cw = min(big.width, int(w * 1.10 / z)); ch = min(big.height, int(h * 1.10 / z))
    x = int((big.width - cw) * cx); y = int((big.height - ch) * cy)
    return big.crop((x, y, x + cw, y + ch)).resize((w, h), Image.BILINEAR)
def dim(img, k=0.45): return Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), k)
def text_c(dr, xy, s, f, fill=WHITE, stroke=6): dr.text(xy, s, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0), anchor="mm")
def wrap(s, f, maxw, dr):
    lines, cur = [], ""
    for w_ in s.split():
        t = (cur + " " + w_).strip()
        if dr.textlength(t, font=f) > maxw and cur: lines.append(cur); cur = w_
        else: cur = t
    return lines + [cur]
def tag(fr, xy, s, bg=YELLOW, fg=(0, 0, 0), sz=44):
    dr = ImageDraw.Draw(fr); f = F(sz, "Black"); tw = dr.textlength(s, font=f); x, y = xy
    dr.rounded_rectangle((x - tw / 2 - 24, y - sz * 0.75, x + tw / 2 + 24, y + sz * 0.75), radius=18, fill=bg)
    dr.text((x, y), s, font=f, fill=fg, anchor="mm")
def card(dr, box): dr.rounded_rectangle(box, radius=36, fill=CARD)
def small(dr, y, s, col=(140, 140, 140), sz=26): dr.text((W // 2, y), s, font=F(sz, "Regular"), fill=col, anchor="mm")


def spectrum_rgb(nm):
    if nm < 440: r, g, b = -(nm - 440) / 60, 0, 1
    elif nm < 490: r, g, b = 0, (nm - 440) / 50, 1
    elif nm < 510: r, g, b = 0, 1, -(nm - 510) / 20
    elif nm < 580: r, g, b = (nm - 510) / 70, 1, 0
    elif nm < 645: r, g, b = 1, -(nm - 645) / 65, 0
    else: r, g, b = 1, 0, 0
    f = 0.3 + 0.7 * (nm - 380) / 40 if nm < 420 else (0.3 + 0.7 * (700 - nm) / 50 if nm > 650 else 1)
    return np.array([r * f, g * f, b * f])


PEAK_COL = lambda nm: (150, 90, 255) if nm < 400 else (90, 120, 255) if nm < 470 else (60, 220, 90) if nm < 545 else (240, 210, 40) if nm < 560 else (255, 70, 60)


# ------------------------------------------------------------------ episode renderer
class Episode:
    def __init__(self, ep, workdir):
        self.ep, self.wd = ep, workdir
        os.makedirs(os.path.join(workdir, "img"), exist_ok=True)
        self.tf = ep["transform"]
        self.credits, self.photos = {}, {}

    # --- assets
    def prepare(self):
        for key, spec in self.ep["photos"].items():
            dest = os.path.join(self.wd, "img", key + ".jpg"); cj = dest[:-4] + ".credit.json"
            if os.path.exists(dest) and os.path.exists(cj): self.credits[key] = json.load(open(cj)); continue
            self.credits[key] = fetch_photo(spec, dest); json.dump(self.credits[key], open(cj, "w"), ensure_ascii=False)
        for b in self.ep["beats"]:
            k = b.get("photo")
            if k and k not in self.photos:
                im = Image.open(os.path.join(self.wd, "img", k + ".jpg")).convert("RGB")
                full = cover(im, W, H)
                half = cover(im, W, H // 2)
                self.photos[k] = {"h": full, "a": animal_view(full, self.tf, blur=False), "ab": animal_view(full, self.tf),
                                  "hh": half, "ah": animal_view(half, self.tf)}
        lines = [ln for b in self.ep["beats"] for ln in b["vo"]]
        wav = os.path.join(self.wd, "vo.wav")
        cache = os.path.join(self.wd, "vo.json")
        key = hashlib.sha256((VOICE + "\n".join(lines)).encode()).hexdigest()
        if os.path.exists(cache) and json.load(open(cache)).get("key") == key:
            self.timing = json.load(open(cache))["timing"]
        else:
            self.timing = tts(lines, wav); json.dump({"key": key, "timing": self.timing}, open(cache, "w"))
        # beat spans from the voice timing
        i, self.spans = 0, []
        for b in self.ep["beats"]:
            n = len(b["vo"]); a = self.timing[i][0]; z = self.timing[i + n - 1][1] + 0.35
            self.spans.append((a, z, [x[0] for x in self.timing[i:i + n]])); i += n
        self.total = self.timing[-1][1] + 1.8
        self.spans[-1] = (self.spans[-1][0], self.total, self.spans[-1][2])

    # --- beat painters: each returns a frame for local time u (seconds into beat), d = beat length, starts = line starts (relative)
    def _bg(self, b, lt, view="h", darken=0.0):
        p = self.photos[b["photo"]][view]
        fr = kb(p, lt, z0=b.get("z0", 1.0), z1=b.get("z1", 1.08), cx=b.get("cx", 0.5), cy=b.get("cy", 0.5))
        return dim(fr, darken) if darken else fr

    def beat_wipe(self, b, u, d, starts):
        t0 = starts[min(b.get("wipe_line", 1), len(starts) - 1)] if len(starts) > 1 else 0.6
        p = ease((u - t0 + 0.1) / 1.6); lt = u / d
        hum = self._bg(b, lt); ani = self._bg(b, lt, "ab" if b.get("blur") else "a")
        if p <= 0: fr = hum
        elif p >= 1: fr = ani
        else:
            fr = hum.copy(); x = int(W * p); fr.paste(ani.crop((0, 0, x, H)), (0, 0))
            ImageDraw.Draw(fr).rectangle((x - 4, 0, x + 4, H), fill=YELLOW)
        if p < 0.5: tag(fr, (W // 2, 330), "YOU SEE", bg=WHITE)
        else: tag(fr, (W // 2, 330), self.ep["you_label"], sz=44)
        return fr

    def beat_split(self, b, u, d, starts):
        lt = u / d; P = self.photos[b["photo"]]
        top = kb(P["hh"], lt, W, H // 2, cx=b.get("cx", 0.5), cy=b.get("cy", 0.5))
        bot = kb(P["ah"], lt, W, H // 2, cx=b.get("cx", 0.5), cy=b.get("cy", 0.5))
        fr = Image.new("RGB", (W, H)); fr.paste(top, (0, 0)); fr.paste(bot, (0, H // 2))
        ImageDraw.Draw(fr).rectangle((0, H // 2 - 4, W, H // 2 + 4), fill=YELLOW)
        tag(fr, (W // 2, 330), "YOU", bg=WHITE); tag(fr, (W // 2, H // 2 + 80), self.ep["animal"].upper(), sz=44)
        return fr

    def beat_chart(self, b, u, d, starts):
        fr = self._bg(b, u / d, darken=0.35); dr = ImageDraw.Draw(fr)
        sw = starts[min(b.get("switch_line", 1), len(starts) - 1)] if len(starts) > 1 else d / 2
        human = u < sw; p = ease((u if human else u - sw) / 1.6)
        peaks = b["human_peaks"] if human else b["animal_peaks"]
        title = b.get("title_human", "YOU: 3 colour cones") if human else b["title_animal"]
        x0, x1, gy0, gy1 = 110, 970, 520, 900
        lo, hi = b.get("range", [400, 700]); nms = np.arange(lo, hi + 1)
        card(dr, (70, 380, 1010, 1240)); dr.text((W // 2, 440), title, font=F(50, "Black"), fill=WHITE, anchor="mm")
        xs = x0 + (nms - lo) / (hi - lo) * (x1 - x0)
        for j, pk in enumerate(peaks):
            w = 38 if pk < 450 else 52
            ys = gy1 - np.exp(-0.5 * ((nms - pk) / w) ** 2) * (gy1 - gy0)
            n = max(2, int(len(nms) * p)); col = PEAK_COL(pk)
            dr.line(list(zip(xs[:n], ys[:n])), fill=col, width=9, joint="curve")
            if p > 0.95:
                close = [q for q in peaks if q != pk and abs(q - pk) < 45]
                off = (-34 if pk < close[0] else 34) if close else 0
                dr.text((x0 + (pk - lo) / (hi - lo) * (x1 - x0) + off, gy0 - 18), f"{pk} nm", font=F(30, "Bold"), fill=col, anchor="mb")
        spec = (np.array([spectrum_rgb(max(400, min(700, n))) for n in nms]) * 255).astype(np.uint8)
        if lo < 400:   # UV part of the axis: we cannot see it, draw it dark violet hatched
            spec[nms < 400] = (40, 0, 60)
        bar = spec if human else transform_arr(spec[None], self.tf)[0]
        fr.paste(Image.fromarray(np.repeat(bar[None], 70, 0)).resize((x1 - x0, 70)), (x0, 930))
        dr.text((x0, 1030), f"{lo} nm", font=F(28, "Medium"), fill=(170, 170, 170), anchor="lm")
        dr.text((x1, 1030), f"{hi} nm", font=F(28, "Medium"), fill=(170, 170, 170), anchor="rm")
        lab = b.get("bar_human", "The rainbow, as you see it") if human else b.get("bar_animal", f"The same rainbow, simulated for a {self.ep['animal']}")
        dr.text((W // 2, 1100), lab, font=F(36, "SemiBold"), fill=(220, 220, 220), anchor="mm")
        small(dr, 1170, b["source"], sz=24)
        return fr

    def beat_bars(self, b, u, d, starts):
        view = b.get("view", "h")
        if b.get("blur_in"):
            a = ease((u - 0.3) / 1.5); fr = Image.blend(self._bg(b, u / d, "a"), self._bg(b, u / d, "ab"), a)
        else:
            fr = self._bg(b, u / d, view)
        t0 = b.get("card_at", 1.2)
        if u < t0: return fr
        p = ease((u - t0) / 1.5); dr = ImageDraw.Draw(fr)
        rows = b["rows"]; hgt = 200 + 110 * len(rows)
        card(dr, (90, 330, 990, 330 + hgt)); dr.text((W // 2, 400), b["title"], font=F(48, "Black"), fill=WHITE, anchor="mm")
        mx = max(r[1] for r in rows)
        for i, (lab, val, disp) in enumerate(rows):
            y = 500 + i * 110; L = int(440 * val / mx * p); col = YELLOW if i else WHITE
            dr.text((140, y), lab, font=F(38, "Black"), fill=col, anchor="lm")
            dr.rounded_rectangle((300, y - 18, 300 + max(L, 6), y + 18), radius=18, fill=col)
            if p > 0.6: dr.text((312 + L, y), disp, font=F(34, "Bold"), fill=col, anchor="lm")
        small(dr, 330 + hgt - 45, b["source"])
        return fr

    def beat_fov(self, b, u, d, starts):
        fr = self._bg(b, u / d, darken=0.45); dr = ImageDraw.Draw(fr)
        card(dr, (90, 330, 990, 1160)); dr.text((W // 2, 400), b["title"], font=F(48, "Black"), fill=WHITE, anchor="mm")
        p = ease((u - 0.4) / 1.8)
        for i, (lab, deg, cx) in enumerate([("YOU", b["human_deg"], 300), (self.ep["animal"].upper(), b["animal_deg"], 780)]):
            cy, r = 760, 190; col = WHITE if i == 0 else YELLOW
            a = deg * p
            dr.pieslice((cx - r, cy - r, cx + r, cy + r), -90 - a / 2, -90 + a / 2, fill=col + (0,) if False else tuple(int(c * 0.55) for c in col))
            dr.ellipse((cx - 26, cy - 34, cx + 26, cy + 34), fill=(230, 230, 230))      # head, looking up
            dr.text((cx, cy + r + 50), lab, font=F(38, "Black"), fill=col, anchor="mm")
            dr.text((cx, cy + r + 100), f"~{deg}°", font=F(38, "Bold"), fill=col, anchor="mm")
        small(dr, 1120, b["source"])
        return fr

    def beat_eye(self, b, u, d, starts):
        bg = self._bg(b, u / d)
        if u > b.get("card_until", d): return bg
        fr = dim(bg, 0.25); dr = ImageDraw.Draw(fr); p = (u - 0.8) / 3.0
        card(dr, (90, 330, 990, 1010)); cx, cy, r = 600, 690, 230
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(230, 230, 230), width=8)
        dr.arc((cx - r + 16, cy - r + 16, cx + r - 16, cy + r - 16), 125, 235, fill=(80, 230, 230), width=10)
        dr.arc((cx - r + 34, cy - r + 34, cx + r - 34, cy + r - 34), 120, 240, fill=(255, 120, 120), width=12)
        dr.ellipse((cx + r - 70, cy - 70, cx + r - 10, cy + 70), outline=(200, 200, 255), width=6)
        dr.text((cx - r - 10, cy - r + 10), "retina", font=F(32, "Bold"), fill=(255, 140, 140), anchor="rm")
        dr.text((cx - r - 10, cy + r - 20), "tapetum", font=F(32, "Bold"), fill=(80, 230, 230), anchor="rm")
        dr.text((cx + r - 40, cy - 100), "lens", font=F(28, "Bold"), fill=(200, 200, 255), anchor="mm")
        sx, ex = 1000, cx - r + 40; q1, q2 = ease(p * 2), ease(p * 2 - 1)
        dr.line((sx, cy - 30, sx + (ex - sx) * q1, cy - 30), fill=(255, 230, 80), width=10)
        if q2 > 0:
            bx = ex + (sx - ex) * q2
            dr.line((ex, cy + 30, bx, cy + 30), fill=(255, 230, 80), width=10)
            dr.polygon([(bx + 22, cy + 30), (bx - 4, cy + 14), (bx - 4, cy + 46)], fill=(255, 230, 80))
        dr.text((W // 2, 400), b.get("title", "A built-in mirror"), font=F(50, "Black"), fill=WHITE, anchor="mm")
        dr.text((W // 2, 960), b.get("subtitle", "Light gets a second pass through the retina"), font=F(32, "SemiBold"), fill=(210, 210, 210), anchor="mm")
        return fr

    def beat_swatches(self, b, u, d, starts):
        fr = self._bg(b, u / d, "a", darken=0.55); dr = ImageDraw.Draw(fr); p = u / 2.0
        card(dr, (70, 380, 1010, 1180)); dr.text((W // 2, 450), b["title"], font=F(50, "Black"), fill=WHITE, anchor="mm")
        cols = [tuple(c) for c in b["colors"]]
        ani = transform_arr(np.array([cols], dtype=np.uint8), self.tf)[0]
        n = len(cols); gap = 760 / n; x0 = 300 + gap / 2
        for row, (lab, cs, y) in enumerate([("YOU", cols, 620), (self.ep["animal"].upper(), ani, 860)]):
            dr.text((110, y), lab, font=F(36 if len(lab) > 4 else 40, "Black"), fill=YELLOW if row else WHITE, anchor="lm")
            for i, c in enumerate(cs):
                x = x0 + i * gap; rr = min(58, gap / 2 - 10)
                dr.ellipse((x - rr, y - rr, x + rr, y + rr), fill=tuple(int(v) for v in c))
        if p > 0.5:
            for i in b.get("highlight", []):
                x = x0 + i * gap; rr = min(72, gap / 2 - 2)
                dr.rounded_rectangle((x - rr, 535, x + rr, 945), radius=30, outline=YELLOW, width=8)
            dr.text((W // 2, 1060), b["line1"], font=F(38, "Bold"), fill=YELLOW, anchor="mm")
            dr.text((W // 2, 1130), b["line2"], font=F(34, "SemiBold"), fill=(200, 200, 200), anchor="mm")
        if b.get("source"): small(dr, 1240, b["source"], col=(220, 220, 220))
        return fr

    def beat_fact(self, b, u, d, starts):
        fr = self._bg(b, u / d, b.get("view", "h"), darken=0.3 if b.get("card") else 0.0)
        if b.get("label"): tag(fr, (W // 2, 330), b["label"], bg=WHITE if b.get("view", "h") == "h" else YELLOW, sz=44)
        if not b.get("card"): return fr
        dr = ImageDraw.Draw(fr); f = F(40, "SemiBold")
        body = [l for s in b["card"]["lines"] for l in wrap(s, f, 820, dr)]
        hgt = 170 + 60 * len(body) + (50 if b["card"].get("source") else 0)
        card(dr, (90, 380, 990, 380 + hgt)); dr.text((W // 2, 450), b["card"]["title"], font=F(50, "Black"), fill=YELLOW, anchor="mm")
        for i, l in enumerate(body): dr.text((W // 2, 530 + i * 60), l, font=f, fill=WHITE, anchor="mm")
        if b["card"].get("source"): small(dr, 380 + hgt - 40, b["card"]["source"])
        return fr

    # --- frame
    def frame_at(self, t):
        for bi, (a, z, st) in enumerate(self.spans):
            if t < z or bi == len(self.spans) - 1: break
        b = self.ep["beats"][bi]
        a = self.spans[bi][0] if bi else 0.0
        z = self.spans[bi + 1][0] if bi + 1 < len(self.spans) else self.total
        starts = [s - a for s in self.spans[bi][2]]
        fr = getattr(self, "beat_" + b["type"])(b, t - a, z - a, starts)
        if b.get("headline"): tag(fr, (W // 2, 230), b["headline"], sz=50)
        if bi == len(self.spans) - 1 and t > self.total - 2.6:
            dr = ImageDraw.Draw(fr)
            dr.text((W // 2, 1290), "THE OTHER EYES", font=F(48, "Black"), fill=WHITE, anchor="mm", stroke_width=5, stroke_fill=(0, 0, 0))
            dr.multiline_text((W // 2, 1760), self.credit_line(), font=F(22, "Regular"), fill=(190, 190, 190), anchor="mm", align="center",
                              stroke_width=2, stroke_fill=(0, 0, 0))
        self.caption(fr, t)
        return fr

    def caption(self, fr, t):
        dr = ImageDraw.Draw(fr); f = F(58, "ExtraBold")
        for a, b, s in self.timing:
            if a - 0.05 <= t <= b + 0.3:
                ls = wrap(s, f, 920, dr); y0 = 1430 - (len(ls) - 1) * 36
                for i, l in enumerate(ls): text_c(dr, (W // 2, y0 + i * 72), l, f, stroke=7)
                break

    def credit_line(self):
        parts = [f"{c['author'] or 'Unknown'} ({c['license']})" for c in self.credits.values()]
        rows, cur = [], "Photos: "
        for p_ in parts:
            if len(cur) + len(p_) > 80: rows.append(cur.rstrip(", ")); cur = ""
            cur += p_ + ", "
        rows.append(cur.rstrip(", ")); rows.append(self.ep.get("sim_note", "Animal views are simulations based on published eye research."))
        return "\n".join(rows)

    def render(self, out):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
               "-i", os.path.join(self.wd, "vo.wav"), "-af", "apad,loudnorm=I=-14:TP=-1.5:LRA=11", "-t", f"{self.total:.2f}",
               "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
               "-ar", "48000", "-movflags", "+faststart", out]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(int(self.total * FPS)): p.stdin.write(self.frame_at(i / FPS).tobytes())
        p.stdin.close()
        if p.wait(): raise RuntimeError("ffmpeg failed")

    # --- post copy
    def copy(self):
        ep = self.ep
        cred = "\n".join(f"• {c['author'] or 'Unknown'}, {c['license']}: {c['page']}" for c in self.credits.values())
        src = "\n".join(f"• {s}" for s in ep["sources"])
        tags = " ".join(ep.get("hashtags", []))
        body = (f"{ep['description']}\n\nAnimal views are simulations based on published research, applied to real photos.\n\n"
                f"Sources:\n{src}\n\nPhotos (free licences, via Wikimedia Commons / Openverse):\n{cred}\n\n{tags}").strip()
        return {"youtube": {"title": ep["title"][:95], "description": body[:4900]},
                "facebook": {"description": f"{ep['title']}\n\n{body}"[:4900]}}


def qc(path, total):
    """Rule checks on the rendered file: duration, size, loudness."""
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                                    "-of", "json", path], capture_output=True, text=True).stdout)
    dur = float(pr["format"]["duration"]); v = [s for s in pr["streams"] if s["codec_type"] == "video"][0]
    lu = subprocess.run(["ffmpeg", "-i", path, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", lu); lufs = float(m[-1]) if m else None
    issues = []
    if not 25 <= dur <= 60: issues.append(f"duration {dur:.1f}s outside 25-60 s")
    if (v["width"], v["height"]) != (W, H): issues.append(f"size {v['width']}x{v['height']}")
    if lufs is None or abs(lufs + 14) > 2: issues.append(f"loudness {lufs} LUFS")
    return {"duration_s": round(dur, 2), "lufs": lufs, "issues": issues, "verdict": "PASS" if not issues else "REVISE"}


def produce(ep_path, workdir, version="v1"):
    ep = json.load(open(ep_path)); sid = ep["id"]
    e = Episode(ep, workdir); e.prepare()
    out = os.path.join(workdir, f"{sid}_9x16_{version}.mp4")
    e.render(out)
    q = qc(out, e.total)
    return e, out, q


if __name__ == "__main__":
    import sys
    ep = json.load(open(sys.argv[1])); wd = sys.argv[2]
    e = Episode(ep, wd); e.prepare()
    if len(sys.argv) > 3 and sys.argv[3] == "stills":
        ts = [a + 1.5 for a, z, s in e.spans] + [e.total - 0.4]
        ims = [e.frame_at(t).resize((360, 640)) for t in ts]
        sh = Image.new("RGB", (360 * len(ims), 640))
        for i, im in enumerate(ims): sh.paste(im, (360 * i, 0))
        sh.save(os.path.join(wd, "stills.jpg"), quality=85); print(os.path.join(wd, "stills.jpg"))
    else:
        out = os.path.join(wd, f"{ep['id']}_9x16_v1.mp4"); e.render(out); print(out, qc(out, e.total)); print(json.dumps(e.copy(), indent=1)[:1500])
