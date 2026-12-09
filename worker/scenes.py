"""Procedural scene painters for the pilot animatic (stand-ins for AI-generated stills).

All painters draw on the 2400x1800 master. Static layers are cached; only moving elements
are drawn per frame. Coordinates are written as fractions of the master so that must_see
boxes in the story file can refer to the same geometry.
"""
import math, functools
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

MW, MH = 2400, 1800
RNG = np.random.default_rng(7)
GRAIN = [RNG.integers(-14, 15, size=(MH // 2, MW // 2, 1), dtype=np.int16) for _ in range(4)]


def X(f): return int(f * MW)
def Y(f): return int(f * MH)
def ease(k): k = max(0.0, min(1.0, k)); return k * k * (3 - 2 * k)
def lerp(a, b, k): return a + (b - a) * k
def hexrgb(h): h = h.lstrip('#'); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def vgrad(c0, c1, h, w):
    k = np.linspace(0, 1, h)[:, None, None]
    return (np.array(c0)[None, None, :] * (1 - k) + np.array(c1)[None, None, :] * k).repeat(w, axis=1)


def vignette(strength=0.55):
    yy, xx = np.mgrid[0:MH, 0:MW]
    r = np.sqrt(((xx - MW / 2) / (MW / 2)) ** 2 + ((yy - MH / 2) / (MH / 2)) ** 2)
    return np.clip(1 - strength * np.clip(r - 0.45, 0, None) ** 1.6, 0, 1)[:, :, None].astype(np.float32)


VIG = vignette()


def finish(img, grain=True, vig=True, tint=None, t=0.0):
    a = np.asarray(img).astype(np.float32)
    if tint is not None:
        lum = a.mean(axis=2, keepdims=True)
        a = lum * np.array(tint, dtype=np.float32)[None, None, :]
    if vig:
        a *= VIG
    if grain:
        g = GRAIN[0] // 2
        g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)
        a += g
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def sock(d, cx, cy, w, h, color, angle=0.0, stripes=True):
    """A bunched sock: body ellipse + cuff + heel, with stripes."""
    c = hexrgb(color) if isinstance(color, str) else color
    dark = tuple(int(v * 0.72) for v in c)
    light = tuple(min(255, int(v * 1.18 + 20)) for v in c)
    d.ellipse([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], fill=c, outline=dark, width=max(2, int(w * 0.02)))
    d.ellipse([cx + w * 0.18, cy - h * 0.55, cx + w * 0.55, cy + h * 0.05], fill=light, outline=dark, width=max(2, int(w * 0.015)))
    d.ellipse([cx - w * 0.5, cy - h * 0.1, cx - w * 0.15, cy + h * 0.5], fill=dark)
    if stripes:
        for k in range(-2, 3):
            xs = cx + k * w * 0.14
            d.line([xs - w * 0.04, cy - h * 0.42, xs + w * 0.04, cy + h * 0.42], fill=(245, 240, 230), width=max(3, int(w * 0.03)))


# ---------------------------------------------------------------- floor POV
@functools.lru_cache(maxsize=8)
def _floor_bg(floor, target):
    hz = 0.42
    img = np.zeros((MH, MW, 3), np.float32)
    img[:Y(hz)] = vgrad((14, 18, 30), (34, 38, 52), Y(hz), MW)
    base = {"wood": ((60, 40, 28), (128, 88, 56)), "tile": ((44, 50, 58), (112, 118, 126)), "carpet": ((40, 44, 70), (86, 92, 130))}[floor]
    img[Y(hz):] = vgrad(base[0], base[1], MH - Y(hz), MW)
    im = Image.fromarray(img.astype(np.uint8))
    d = ImageDraw.Draw(im, "RGBA")
    vp = (MW / 2, Y(hz))
    if floor in ("wood", "tile"):
        for k in range(-24, 25):
            xb = MW / 2 + k * (MW / 9 if floor == "wood" else MW / 6)
            d.line([vp, (xb, MH)], fill=(20, 12, 8, 120) if floor == "wood" else (230, 230, 230, 90), width=3)
    else:
        a = np.asarray(im).astype(np.int16)
        n = RNG.integers(-10, 11, size=(MH - Y(hz), MW, 1))
        a[Y(hz):] += n
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
    if target == "sock":
        # skirting board / bed edge / tub
        col = {"wood": (52, 46, 44), "tile": (210, 214, 216), "carpet": (70, 50, 40)}[floor]
        d.rectangle([0, Y(hz) - Y(0.14), MW, Y(hz)], fill=col)
        d.rectangle([0, Y(hz) - Y(0.02), MW, Y(hz)], fill=tuple(int(v * 0.7) for v in col))
    # moonlight pool
    d.polygon([(X(0.55), Y(hz)), (X(0.8), Y(hz)), (X(1.0), MH), (X(0.6), MH)], fill=(170, 190, 255, 22))
    return im


def floor_pov(t, dur, p):
    floor = p.get("floor", "wood"); target = p.get("target", "sofa"); speed = p.get("speed", 1.0)
    im = _floor_bg(floor, target).copy()
    d = ImageDraw.Draw(im, "RGBA")
    hz = Y(0.42)
    # moving seams give forward motion
    spacing = 1.0
    off = (t * speed * 1.4) % spacing
    for k in range(1, 40):
        z = k * spacing - off
        if z <= 0.15: continue
        y = hz + 520 / z
        if y > MH: continue
        if floor != "carpet":
            d.line([(0, y), (MW, y)], fill=(15, 10, 8, 90) if floor == "wood" else (230, 230, 230, 80), width=max(1, int(6 / z)))
    k = ease(t / dur)
    if target == "sofa":
        # sofa underside looms closer: a dark slot with legs, growing
        s = lerp(0.55, 1.25, k)
        top = hz - Y(0.20) * s; bot = hz + Y(0.015) * s
        d.rectangle([X(0.5) - X(0.42) * s, top, X(0.5) + X(0.42) * s, bot], fill=(52, 34, 42))
        d.rectangle([X(0.5) - X(0.40) * s, bot - Y(0.055) * s, X(0.5) + X(0.40) * s, bot + Y(0.02) * s], fill=(6, 6, 10))
        for lx in (-0.38, 0.38):
            d.rectangle([X(0.5) + X(lx) * s - 14 * s, bot - 4, X(0.5) + X(lx) * s + 14 * s, bot + Y(0.03) * s], fill=(40, 26, 18))
        # carried sock at bumper
        bob = math.sin(t * 9) * 6
        sock(d, X(0.5), Y(0.80) + bob, X(0.20), Y(0.16), p["sock"])
    else:
        # sock on the floor approaching, grabbed near the end
        kk = min(1.0, t / (dur * 0.8))
        sy = lerp(0.56, 0.80, ease(kk)); sw = lerp(0.07, 0.20, ease(kk))
        sock(d, X(0.5) + math.sin(t * 2) * 8, Y(sy), X(sw), X(sw) * 0.62, p["sock"])
    # bumper edge of the vacuum (the protagonist's "chin")
    d.ellipse([X(-0.15), Y(0.935), X(1.15), Y(1.35)], fill=(22, 22, 26))
    d.arc([X(-0.15), Y(0.935), X(1.15), Y(1.35)], 200, 340, fill=(85, 195, 255, 140), width=6)
    return finish(im, t=t)


# ---------------------------------------------------------------- under sofa (night vision)
@functools.lru_cache(maxsize=2)
def _under_bg():
    img = vgrad((4, 6, 5), (40, 52, 42), MH, MW).astype(np.float32)
    im = Image.fromarray(img.astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, MW, Y(0.26)], fill=(26, 30, 26))                  # sofa base above
    for k in range(0, MW, 26):
        d.line([(k, 0), (k + 60, Y(0.26))], fill=(36, 42, 36), width=4)   # fabric weave
    d.rectangle([X(0.04), Y(0.20), X(0.10), Y(0.86)], fill=(18, 20, 18))  # legs
    d.rectangle([X(0.90), Y(0.20), X(0.96), Y(0.86)], fill=(18, 20, 18))
    d.rectangle([0, Y(0.26), MW, Y(0.52)], fill=(12, 15, 12))            # back wall
    d.polygon([(0, Y(0.86)), (MW, Y(0.86)), (MW, MH), (0, MH)], fill=(30, 36, 30))
    for k in range(-12, 13):
        d.line([(MW / 2, Y(0.52)), (MW / 2 + k * 260, MH)], fill=(22, 26, 22), width=3)
    return im


def kitten(d, cx, cy, s, col, eye_open=1.0, eye_col=(230, 255, 230), curled=False, breath=0.0):
    if curled:
        rx, ry = 150 * s * (1 + breath * 0.03), 92 * s * (1 + breath * 0.05)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=col)
        # tail wrapping
        d.arc([cx - rx * 1.05, cy - ry * 0.6, cx + rx * 1.05, cy + ry * 1.15], 20, 170, fill=tuple(int(v * 0.8) for v in col), width=int(26 * s))
        hx, hy = cx - rx * 0.55, cy - ry * 0.35
        d.ellipse([hx - 62 * s, hy - 52 * s, hx + 62 * s, hy + 52 * s], fill=col)
        for ex in (-1, 1):
            d.polygon([(hx + ex * 50 * s, hy - 30 * s), (hx + ex * 22 * s, hy - 92 * s), (hx + ex * 4 * s, hy - 40 * s)], fill=col)
        # closed eyes
        for ex in (-1, 1):
            d.arc([hx + ex * 26 * s - 14 * s, hy - 10 * s, hx + ex * 26 * s + 14 * s, hy + 8 * s], 10, 170, fill=(40, 30, 30), width=int(5 * s))
        return
    rx, ry = 120 * s, 88 * s
    d.ellipse([cx - rx, cy - ry * 0.2, cx + rx, cy + ry * 1.3], fill=col)          # body
    d.ellipse([cx - 78 * s, cy - 120 * s, cx + 78 * s, cy + 20 * s], fill=col)       # head
    for ex in (-1, 1):
        d.polygon([(cx + ex * 66 * s, cy - 70 * s), (cx + ex * 34 * s, cy - 175 * s), (cx + ex * 8 * s, cy - 100 * s)], fill=col)
    if eye_open > 0:
        for ex in (-1, 1):
            h = 22 * s * eye_open
            d.ellipse([cx + ex * 32 * s - 18 * s, cy - 62 * s - h, cx + ex * 32 * s + 18 * s, cy - 62 * s + h], fill=eye_col)


def under_sofa(t, dur, p):
    im = _under_bg().copy(); d = ImageDraw.Draw(im, "RGBA")
    shiver = p.get("shiver", 0) * math.sin(t * 46) * 7
    n = p.get("socks", 0)
    cols = [(150, 170, 150), (120, 140, 120), (175, 195, 175), (135, 155, 135), (190, 205, 190)]
    for k in range(n):
        sock(d, X(0.36 + 0.07 * k), Y(0.70 + 0.03 * (k % 2)), X(0.16), Y(0.10), cols[k % 5], stripes=(k % 2 == 0))
    reveal = 1.0 if p.get("reveal_at", 0) == 0 else ease((t - p["reveal_at"]) / 1.5)
    eyes = 1.0 if p.get("eyes_at", 0) == 0 else (1.0 if t > p["eyes_at"] else 0.0)
    blink = 0.15 if (t % 3.1) < 0.12 else 1.0
    if reveal > 0:
        c = tuple(int(lerp(14, 128, reveal)) + o for o in (0, 18, 2))
        kitten(d, X(0.5) + shiver, Y(0.58), 1.35, c, eye_open=eyes * blink)
        if p.get("knead"):
            for k2, ex in enumerate((-1, 1)):
                up = max(0, math.sin(t * 5 + k2 * math.pi)) * 22
                d.ellipse([X(0.5) + ex * 70 - 34, Y(0.70) - up - 26, X(0.5) + ex * 70 + 34, Y(0.70) - up + 26], fill=c)
    elif eyes:
        for ex in (-1, 1):
            h = 30 * blink
            d.ellipse([X(0.5) + ex * 43 + shiver - 24, Y(0.50) - h, X(0.5) + ex * 43 + shiver + 24, Y(0.50) + h], fill=(220, 255, 220))
    # forward creep: slight scale handled by tiny vertical drift
    return finish(im, tint=(0.55, 1.05, 0.6), t=t)


# ---------------------------------------------------------------- wide room cross-section
@functools.lru_cache(maxsize=4)
def _room_bg(dock_glow):
    img = vgrad((18, 22, 40), (38, 42, 62), Y(0.78), MW)
    full = np.zeros((MH, MW, 3), np.float32); full[:Y(0.78)] = img
    full[Y(0.78):] = vgrad((70, 48, 32), (40, 28, 20), MH - Y(0.78), MW)
    im = Image.fromarray(full.astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, Y(0.765), MW, Y(0.78)], fill=(210, 205, 196))         # skirting
    # window with frost
    d.rectangle([X(0.26), Y(0.14), X(0.44), Y(0.44)], fill=(16, 26, 54), outline=(200, 196, 186), width=14)
    d.line([X(0.35), Y(0.14), X(0.35), Y(0.44)], fill=(200, 196, 186), width=10)
    d.line([X(0.26), Y(0.29), X(0.44), Y(0.29)], fill=(200, 196, 186), width=10)
    for cx, cy in ((0.26, 0.44), (0.44, 0.44), (0.26, 0.14), (0.44, 0.14)):
        d.ellipse([X(cx) - 90, Y(cy) - 70, X(cx) + 90, Y(cy) + 70], fill=(220, 232, 255, 28))
    # moon shaft on floor
    d.polygon([(X(0.26), Y(0.44)), (X(0.44), Y(0.44)), (X(0.56), Y(1.0)), (X(0.30), Y(1.0))], fill=(160, 180, 255, 18))
    # thermostat
    d.rounded_rectangle([X(0.462), Y(0.33), X(0.535), Y(0.42)], radius=14, fill=(226, 222, 214))
    d.rounded_rectangle([X(0.469), Y(0.343), X(0.528), Y(0.387)], radius=6, fill=(20, 30, 26))
    f = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 46)
    d.text((X(0.476), Y(0.346)), "16°C", font=f, fill=(255, 150, 90))
    d.text((X(0.474), Y(0.392)), "HEAT OFF", font=ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 20), fill=(60, 60, 60))
    # laundry basket
    d.rounded_rectangle([X(0.13), Y(0.60), X(0.23), Y(0.78)], radius=18, fill=(150, 118, 80))
    for k in range(8):
        d.line([X(0.13), Y(0.62 + 0.02 * k), X(0.23), Y(0.62 + 0.02 * k)], fill=(120, 92, 60), width=6)
    # dock
    d.rounded_rectangle([X(0.05), Y(0.70), X(0.09), Y(0.78)], radius=10, fill=(30, 30, 34))
    if dock_glow:
        for r, a in ((140, 26), (90, 40), (50, 70)):
            d.ellipse([X(0.07) - r, Y(0.72) - r, X(0.07) + r, Y(0.72) + r], fill=(120, 255, 170, a))
    d.ellipse([X(0.066), Y(0.715), X(0.074), Y(0.727)], fill=(150, 255, 190))
    # sofa (gap underneath 0.70-0.78)
    sc = (92, 54, 66)
    d.rounded_rectangle([X(0.58), Y(0.38), X(0.95), Y(0.56)], radius=40, fill=tuple(int(v * 0.85) for v in sc))
    d.rounded_rectangle([X(0.56), Y(0.52), X(0.97), Y(0.70)], radius=34, fill=sc)
    d.rounded_rectangle([X(0.55), Y(0.46), X(0.60), Y(0.70)], radius=24, fill=tuple(int(v * 0.92) for v in sc))
    d.rounded_rectangle([X(0.93), Y(0.46), X(0.98), Y(0.70)], radius=24, fill=tuple(int(v * 0.92) for v in sc))
    d.rectangle([X(0.565), Y(0.70), X(0.96), Y(0.715)], fill=(30, 20, 24))
    for lx in (0.575, 0.945):
        d.rectangle([X(lx) - 12, Y(0.70), X(lx) + 12, Y(0.78)], fill=(60, 40, 28))
    d.rectangle([X(0.585), Y(0.715), X(0.935), Y(0.78)], fill=(8, 7, 10))   # darkness under sofa
    return im


SNOW = RNG.random((60, 3))


def vacuum_side(d, cx, ring, ring_alpha=1.0, facing=1, sock_col=None):
    base = Y(0.78)
    w, h = X(0.11), Y(0.042)
    d.rounded_rectangle([cx - w / 2, base - h, cx + w / 2, base - 6], radius=int(h / 2.2), fill=(34, 34, 38))
    d.rectangle([cx - w / 2 + 10, base - h, cx + w / 2 - 10, base - h + 12], fill=(54, 54, 60))
    rc = hexrgb(ring) + (int(255 * ring_alpha),)
    d.line([cx - w * 0.32, base - h + 4, cx + w * 0.32, base - h + 4], fill=rc, width=10)
    if ring_alpha > 0.05:
        d.ellipse([cx - w * 0.4, base - h - 30, cx + w * 0.4, base - h + 30], fill=rc[:3] + (int(40 * ring_alpha),))
    d.ellipse([cx - w * 0.36 - 9, base - 16, cx - w * 0.36 + 9, base + 2], fill=(10, 10, 10))
    d.ellipse([cx + w * 0.36 - 9, base - 16, cx + w * 0.36 + 9, base + 2], fill=(10, 10, 10))
    if sock_col:
        sock(d, cx + facing * (w / 2 + 34), base - 30, 92, 56, sock_col)


def wide_room(t, dur, p):
    im = _room_bg(bool(p.get("dock_glow"))).copy(); d = ImageDraw.Draw(im, "RGBA")
    # snow in window
    for sx, sy, sp in SNOW:
        yy = (sy + t * (0.05 + 0.05 * sp)) % 1.0
        x = X(0.27 + 0.16 * ((sx + 0.02 * math.sin(t + sy * 9)) % 1.0)); y = Y(0.15 + 0.28 * yy)
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(235, 240, 255, 200))
    ring = p.get("ring", "#55c3ff")
    ra = 1.0
    if p.get("blink"):
        ra = 0.25 + 0.75 * (1 if (t % 1.0) < 0.5 else 0)
    k = t / dur
    facing = 1
    if "turn_at" in p:
        ta = p["turn_at"]
        if t < ta:   # hesitates toward the dock, then turns
            cx = X(lerp(p["vac_from"], p["vac_from"] - 0.04, ease(t / ta))); facing = -1
        else:
            cx = X(lerp(p["vac_from"] - 0.04, p["vac_to"], ease((t - ta) / (dur - ta))))
        # white sock pushed into the gap
        sx = max(X(0.50), cx + X(0.055) + 40) if t >= ta else X(0.50)
        if t >= ta and sx > X(0.50):
            sx = cx + X(0.055) + 40
        sock(d, min(sx, X(0.66)), Y(0.78) - 30, 92, 56, p["sock"])
        vacuum_side(d, cx, ring, ra, facing)
    else:
        cx = X(lerp(p["vac_from"], p["vac_to"], ease(k)))
        vacuum_side(d, cx, ring, ra, 1, p.get("sock"))
    return finish(im, t=t)


# ---------------------------------------------------------------- nest reveal
@functools.lru_cache(maxsize=1)
def _nest_bg():
    full = np.zeros((MH, MW, 3), np.float32)
    full[:Y(0.82)] = vgrad((10, 10, 16), (22, 20, 28), Y(0.82), MW)
    full[Y(0.82):] = vgrad((66, 46, 32), (38, 26, 18), MH - Y(0.82), MW)
    im = Image.fromarray(full.astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, MW, Y(0.40)], fill=(70, 40, 50))
    d.rectangle([0, Y(0.38), MW, Y(0.42)], fill=(40, 24, 30))
    d.rectangle([X(0.08), Y(0.40), X(0.12), Y(0.82)], fill=(60, 40, 28))
    cols = ["#c8423b", "#e2b53a", "#3f6fc9", "#4f9a58", "#eeeeee"]
    pos = [(0.40, 0.74), (0.56, 0.76), (0.48, 0.79), (0.64, 0.72), (0.33, 0.78)]
    for c, (px, py) in zip(cols, pos):
        sock(d, X(px), Y(py), X(0.17), Y(0.10), c)
    return im


def nest_reveal(t, dur, p):
    im = _nest_bg().copy(); d = ImageDraw.Draw(im, "RGBA")
    br = math.sin(t * 2 * math.pi / 2.6)
    kitten(d, X(0.50), Y(0.66), 1.25, (196, 140, 84), curled=True, breath=br)
    fa = 1.0 - ease((t - p.get("fade_at", 99)) / 2.5) if t > p.get("fade_at", 99) else 1.0
    # parked vacuum (larger, closer)
    cx = X(0.76); base = Y(0.82); w, h = X(0.16), Y(0.06)
    d.rounded_rectangle([cx - w / 2, base - h, cx + w / 2, base - 6], radius=int(h / 2.2), fill=(58, 58, 66), outline=(110, 110, 120), width=4)
    d.line([cx - w * 0.3, base - h + 5, cx + w * 0.3, base - h + 5], fill=(85, 195, 255, int(255 * fa)), width=12)
    if fa > 0.02:
        d.ellipse([cx - w * 0.5, base - h - 60, cx + w * 0.5, base - h + 50], fill=(85, 195, 255, int(34 * fa)))
        d.ellipse([X(0.40), Y(0.55), X(0.72), Y(0.86)], fill=(85, 195, 255, int(14 * fa)))
    # warm glow on kitten = safety
    d.ellipse([X(0.36), Y(0.52), X(0.64), Y(0.84)], fill=(255, 190, 120, 18))
    return finish(im, t=t)


def title(t, dur, p):
    im = Image.new("RGB", (MW, MH), (8, 8, 12)); d = ImageDraw.Draw(im)
    w = int(X(0.3) * ease(t / 1.2))
    for k, c in enumerate(["#c8423b", "#e2b53a", "#3f6fc9", "#4f9a58", "#eeeeee"]):
        d.rectangle([X(0.5) - w // 2, Y(0.585) + k * 10, X(0.5) + w // 2, Y(0.585) + k * 10 + 6], fill=hexrgb(c))
    return im


PAINTERS = {"floor_pov": floor_pov, "under_sofa": under_sofa, "wide_room": wide_room, "nest_reveal": nest_reveal, "title": title}


def paint(scene, t, dur, p):
    return PAINTERS[scene](t, dur, p)


# ---------------------------------------------------------------- production path: AI still + camera move
@functools.lru_cache(maxsize=4)
def _load_still(path):
    im = Image.open(path).convert("RGB")
    # cover-fit to 4:3 master with 10% overscan so moves never reveal an edge
    s = max(MW * 1.1 / im.width, MH * 1.1 / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    return im


# ---------------------------------------------------------------- POV camera (animal flies / walks through the still)
# Ported from rnd/bee_pov/make.py (branch claude/project-thread-8juq2t, proven on STORY-006 stills):
# depth parallax during forward travel + banking roll + bob + micro-shake + rain streaks + speed blur.
# Depth = Depth Anything V2 Small (ONNX, CPU, free). If it cannot load we fall back to the old move
# and print DEPTH_FALLBACK, never silently.
import os, sys, urllib.request

DEPTH_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
DEPTH_MODEL = os.path.expanduser("~/.cache/toe/depth_anything_v2_small.onnx")
POV_PRESETS = {
    "fly":  dict(z=(1.08, 1.55), par=34, roll=4.0, bob=0.0042, drift=(0.0, 0.02), blur=0.6, shake="wing"),
    "dart": dict(z=(1.08, 1.65), par=40, roll=6.0, bob=0.0060, drift=(-0.03, 0.04), blur=1.0, shake="wing", dart=True),
    "walk": dict(z=(1.06, 1.30), par=28, roll=1.5, bob=0.0060, drift=(0.0, 0.0), blur=0.2, shake="step"),
}
_FLY = ("fly", "flies", "flying", "flight", "glide", "gliding", "dart", "darts", "darting", "hover", "hovers", "hovering", "soar", "swoop", "buzz")
_WALK = ("walk", "walks", "walking", "step", "steps", "stepping", "crawl", "crawls", "crawling", "handheld", "creep", "scurry", "trot", "pad", "pads")
_RAIN = ("rain", "raining", "drizzle", "downpour", "storm", "raindrop")


def pov_preset(p):
    """Pick a POV camera from the shot's free-text camera/pov notes. None = keep the old move."""
    if p.get("pov_mode") in POV_PRESETS:
        return p["pov_mode"]
    txt = " ".join(str(p.get(k, "")) for k in ("camera", "pov")).lower()
    words = set("".join(c if c.isalpha() else " " for c in txt).split())
    if words & {"dart", "darts", "darting", "swoop"}:
        return "dart"
    if words & set(_FLY):
        return "fly"
    if words & set(_WALK):
        return "walk"
    return None


_DEPTH_FAILED = set()


@functools.lru_cache(maxsize=4)
def _depth(path):
    """Normalised depth (0 far .. 1 near) for the cover-fitted still, or None (DEPTH_FALLBACK logged)."""
    try:
        import cv2, onnxruntime as ort
        if not os.path.exists(DEPTH_MODEL):
            os.makedirs(os.path.dirname(DEPTH_MODEL), exist_ok=True)
            urllib.request.urlretrieve(DEPTH_URL, DEPTH_MODEL + ".part"); os.replace(DEPTH_MODEL + ".part", DEPTH_MODEL)
        img = _load_still(path)
        s = ort.InferenceSession(DEPTH_MODEL, providers=["CPUExecutionProvider"])
        x = np.asarray(img.resize((518, 518), Image.BICUBIC), np.float32) / 255.0
        x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
        d = s.run(None, {s.get_inputs()[0].name: x})[0].squeeze().astype(np.float32)
        lo, hi = np.percentile(d, 2), np.percentile(d, 98)
        d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
        d = cv2.resize(d, (img.width, img.height), interpolation=cv2.INTER_CUBIC)
        return cv2.GaussianBlur(d, (0, 0), 4.0)
    except Exception as e:  # noqa: BLE001 - any failure means: old move, loudly
        if path not in _DEPTH_FAILED:
            _DEPTH_FAILED.add(path)
            print(f"DEPTH_FALLBACK {os.path.basename(str(path))}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return None


@functools.lru_cache(maxsize=1)
def _grid():
    yy, xx = np.mgrid[0:MH, 0:MW].astype(np.float32)
    return (xx - MW / 2) / MW, (yy - MH / 2) / MW


class _Rain:
    """Drops very close to the lens streak outward from the flight direction (centre)."""
    def __init__(self, seed, n=90):
        r = np.random.default_rng(seed)
        self.a = r.uniform(0, 2 * math.pi, n); self.r0 = r.uniform(0.02, 1.0, n)
        self.sp = r.uniform(0.6, 1.6, n); self.w = r.integers(2, 6, n)

    def draw(self, a, t, amt, speed):
        import cv2
        if amt <= 0: return a
        ov = np.zeros_like(a, np.float32)
        cx, cy, R = MW / 2, MH * 0.48, math.hypot(MW, MH) / 2
        for ang, r0, sp, w in zip(self.a, self.r0, self.sp, self.w):
            r = ((r0 + t * sp * (0.25 + 0.9 * speed)) % 1.0) ** 1.6 * R
            ln = 15 + 170 * speed * r / R
            x1, y1 = cx + math.cos(ang) * r, cy + math.sin(ang) * r + 0.25 * r
            x2, y2 = cx + math.cos(ang) * (r + ln), cy + math.sin(ang) * (r + ln) + 0.25 * (r + ln)
            cv2.line(ov, (int(x1), int(y1)), (int(x2), int(y2)), (210, 220, 235), int(w), cv2.LINE_AA)
        ov = cv2.GaussianBlur(ov, (0, 0), 2.0)
        return np.clip(a.astype(np.float32) + ov * 0.55 * amt, 0, 255).astype(np.uint8)


@functools.lru_cache(maxsize=8)
def _rain(seed): return _Rain(seed)


def _radial_blur(a, k):
    import cv2
    if k < 0.02: return a
    acc = a.astype(np.float32); n = 4
    for i in range(1, n):
        M = cv2.getRotationMatrix2D((MW / 2, MH * 0.48), 0, 1 + k * 0.012 * i)
        acc += cv2.warpAffine(a, M, (MW, MH), borderMode=cv2.BORDER_REFLECT)
    return (acc / n).astype(np.uint8)


def _ease_in(k): k = max(0.0, min(1.0, k)); return k ** 2.2


def pov_frame(t, dur, p, preset, D):
    """One 2400x1800 frame of the POV camera travelling into the still (logic of make.py render_shot)."""
    import cv2
    im = _load_still(p["image"]); base = np.asarray(im)
    bh, bw = base.shape[:2]
    q = POV_PRESETS[preset]
    k = t / dur
    ez = (lambda x: _ease_in(x)) if q.get("dart") else ease
    z0, z1 = q["z"]
    z = lerp(z0, z1, ez(k)); zp = lerp(z0, z1, ez(max(0.0, k - 1.0 / (24 * dur))))
    speed = min(1.0, abs(z - zp) * 24 * 2.2)
    roll = math.radians(q["roll"] * (math.sin(2 * math.pi * 0.35 * t) + 0.4 * math.sin(2 * math.pi * 0.9 * t + 1)))
    if q["shake"] == "wing":   # hover bob + wing-beat micro-shake
        bob = q["bob"] * MH * (math.sin(2 * math.pi * 1.6 * t) + 0.35 * math.sin(2 * math.pi * 3.1 * t + 0.5))
        shx = 3.0 * math.sin(2 * math.pi * 9.0 * t) + 1.9 * math.sin(2 * math.pi * 6.3 * t + 2)
        shy = 2.6 * math.sin(2 * math.pi * 8.1 * t + 1)
    else:                      # walk: step rhythm (sharp dip per footfall), small sway, no wing buzz
        ph = (t * 2.2) % 1.0
        bob = q["bob"] * MH * (abs(math.sin(math.pi * ph)) - 0.5) * 2
        shx = 4.0 * math.sin(2 * math.pi * 1.1 * t); shy = 2.0 * math.sin(2 * math.pi * 4.4 * t)
    dx = (lerp(q["drift"][0], q["drift"][1], ez(k)) + 0.02 * math.sin(2 * math.pi * 0.35 * t)) * bw
    if q.get("dart"):
        dx += 0.03 * bw * math.sin(2 * math.pi * 0.6 * t) * k
    cx, cy = bw / 2 + dx, bh / 2 + bob
    scale = bw / (MW * 1.1 * z)            # still is cover-fitted with 10% overscan
    cr, sr = math.cos(roll), math.sin(roll)
    u, v = _grid()
    Xs = cx + scale * MW * (cr * u - sr * v) + shx
    Ys = cy + scale * MW * (sr * u + cr * v) + shy
    Dm = cv2.remap(D, Xs, Ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    rel = Dm - float(np.median(D))
    fz = q["par"] / 100.0 * (z - z0)
    Xs = Xs - fz * rel * (Xs - cx); Ys = Ys - fz * rel * (Ys - cy)
    Xs = Xs - 0.4 * q["par"] * (MW / 1280) * rel * math.sin(roll)   # near things slide more while banking
    f = cv2.remap(base, Xs, Ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    f = _radial_blur(f, q["blur"] * speed * 6)
    txt = " ".join(str(p.get(x, "")) for x in ("camera", "pov", "prompt")).lower()
    rain = p.get("rain", 0.5 if any(w in txt for w in _RAIN) else 0.0)
    if rain:
        f = _rain(sum(map(ord, str(p["image"]))) % 1000).draw(f, t, rain, speed)
    return Image.fromarray(f)


def still(t, dur, p):
    preset = pov_preset(p)
    if preset:
        D = _depth(p["image"])
        if D is not None:
            return pov_frame(t, dur, p, preset, D)
    im = _load_still(p["image"]); k = ease(t / dur)
    ox, oy = (im.width - MW) / 2, (im.height - MH) / 2
    mv = p.get("move", "push_in")
    z = 1.0
    if mv == "push_in": z = lerp(1.0, 1.08, k)
    elif mv == "pull_out": z = lerp(1.08, 1.0, k)
    elif mv == "pan_right": ox = lerp(0, im.width - MW, k)
    elif mv == "pan_left": ox = lerp(im.width - MW, 0, k)
    elif mv == "tilt_down": oy = lerp(0, im.height - MH, k)
    w, h = MW / z, MH / z
    cx, cy = ox + MW / 2, oy + MH / 2
    return finish(im.crop((int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2))).resize((MW, MH), Image.BILINEAR), grain=False, vig=False)


PAINTERS["still"] = still
