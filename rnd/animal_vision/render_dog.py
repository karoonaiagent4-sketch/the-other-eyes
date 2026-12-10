"""Sample episode renderer: How dogs see. 1080x1920, 30 fps, frames piped to ffmpeg."""
import json, math, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
D = "/home/user/work/ep/"
FONT = "/usr/share/fonts/opentype/inter/"
def F(sz, w="Bold"): return ImageFont.truetype(FONT + f"Inter-{w}.otf", sz)
TIM = json.load(open(D + "vo_heart.wav.json"))
TOTAL = TIM[-1][1] + 1.6

# ---------- science: dichromat (deutan-type) simulation, Machado et al. 2009, severity 1.0, linear RGB ----------
DEUTAN = np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]])
def lin(a): return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
def srgb(a): a = np.clip(a, 0, 1); return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)
def dog_colour(arr):  # arr uint8 HxWx3
    x = lin(arr.astype(np.float32) / 255.0) @ DEUTAN.T
    return (srgb(x) * 255 + 0.5).astype(np.uint8)
def dogify(img, blur=4.0):
    out = Image.fromarray(dog_colour(np.asarray(img.convert("RGB"))))
    return out.filter(ImageFilter.GaussianBlur(blur)) if blur else out

def cover(img, w, h, scale=1.0):
    r = max(w / img.width, h / img.height) * scale
    return img.resize((int(img.width * r + 1), int(img.height * r + 1)), Image.LANCZOS)
def kb(big, t, w=W, h=H, z0=1.0, z1=1.08, cx=0.5, cy=0.5):
    """Ken Burns crop from a pre-scaled 'big' image (scaled 1.12x cover)."""
    z = z0 + (z1 - z0) * t
    cw = min(big.width, int(w * 1.10 / z)); ch = min(big.height, int(h * 1.10 / z))
    x = int((big.width - cw) * cx); y = int((big.height - ch) * cy)
    return big.crop((x, y, x + cw, y + ch)).resize((w, h), Image.BILINEAR)

def load(name, w=W, h=H):
    im = Image.open(D + "img/" + name).convert("RGB")
    big = cover(im, w, h, 1.12)
    return big, dogify(big, 0), dogify(big, 5.0)

def ease(x): x = min(max(x, 0), 1); return x * x * (3 - 2 * x)

def text_c(dr, xy, s, f, fill="white", stroke=6, anchor="mm"):
    dr.text(xy, s, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0), anchor=anchor)

def wrap(s, f, maxw, dr):
    words, lines, cur = s.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if dr.textlength(t, font=f) > maxw and cur: lines.append(cur); cur = w_
        else: cur = t
    lines.append(cur); return lines

def caption(frame, t):
    dr = ImageDraw.Draw(frame); f = F(58, "ExtraBold")
    for a, b, s in TIM:
        if a - 0.05 <= t <= b + 0.3:
            ls = wrap(s, f, 920, dr); y0 = 1430 - (len(ls) - 1) * 36
            for i, l in enumerate(ls): text_c(dr, (W // 2, y0 + i * 72), l, f, stroke=7)
            break

def tag(frame, xy, s, bg=(255, 214, 0), fg=(0, 0, 0), sz=44):
    dr = ImageDraw.Draw(frame); f = F(sz, "Black")
    tw = dr.textlength(s, font=f); x, y = xy
    dr.rounded_rectangle((x - tw / 2 - 24, y - sz * 0.75, x + tw / 2 + 24, y + sz * 0.75), radius=18, fill=bg)
    dr.text((x, y), s, font=f, fill=fg, anchor="mm")

def headline(frame, s, alpha=1.0):
    if alpha <= 0: return
    tag(frame, (W // 2, 230), s, sz=50)

def dim(img, k=0.45): return Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), k)

# ---------- assets ----------
BALL = load("ball.jpg"); SHEP = load("shepherd.jpg"); BEAGLE = load("beagle.jpg"); NIGHT = load("night.jpg")
TUL_HALF = load("tulips.jpg", W, H // 2)

def wipe(human, dog, p, vertical=True):
    """Reveal dog view from left to right, with a bright divider line."""
    if p <= 0: return human.copy()
    if p >= 1: return dog.copy()
    out = human.copy(); x = int(W * p)
    out.paste(dog.crop((0, 0, x, H)), (0, 0))
    ImageDraw.Draw(out).rectangle((x - 4, 0, x + 4, H), fill=(255, 214, 0))
    return out

# spectrum graphic
def spectrum_rgb(nm):
    # simple CIE-free approximation of visible spectrum colours (for display only)
    if nm < 440: r, g, b = -(nm - 440) / 60, 0, 1
    elif nm < 490: r, g, b = 0, (nm - 440) / 50, 1
    elif nm < 510: r, g, b = 0, 1, -(nm - 510) / 20
    elif nm < 580: r, g, b = (nm - 510) / 70, 1, 0
    elif nm < 645: r, g, b = 1, -(nm - 645) / 65, 0
    else: r, g, b = 1, 0, 0
    f = 0.3 + 0.7 * (nm - 380) / 40 if nm < 420 else (0.3 + 0.7 * (700 - nm) / 50 if nm > 650 else 1)
    return np.array([r * f, g * f, b * f])
NMS = np.arange(400, 701)
SPEC = (np.array([spectrum_rgb(n) for n in NMS]) * 255).astype(np.uint8)
SPEC_DOG = dog_colour(SPEC[None])[0]

def cone_curve(peak, nm):  # Gaussian approximation of a cone sensitivity curve (shape is illustrative)
    w = 38 if peak < 450 else 52
    return np.exp(-0.5 * ((nm - peak) / w) ** 2)

def spectrum_card(frame, mode, p):
    """mode 'human' or 'dog'; p = draw progress 0..1."""
    dr = ImageDraw.Draw(frame)
    x0, x1, y0 = 110, 970, 470
    dr.rounded_rectangle((70, 380, 1010, 1240), radius=36, fill=(12, 14, 20))
    title = "YOU: 3 colour cones" if mode == "human" else "DOG: only 2 colour cones"
    dr.text((W // 2, 440), title, font=F(52, "Black"), fill="white", anchor="mm")
    # curves
    gy0, gy1 = 520, 900
    peaks = [(420, (90, 120, 255)), (534, (60, 220, 90)), (564, (255, 70, 60))] if mode == "human" else [(429, (90, 120, 255)), (555, (240, 210, 40))]
    xs = x0 + (NMS - 400) / 300 * (x1 - x0)
    for pk, col in peaks:
        ys = gy1 - cone_curve(pk, NMS) * (gy1 - gy0)
        n = max(2, int(len(NMS) * ease(p)))
        dr.line(list(zip(xs[:n], ys[:n])), fill=col, width=9, joint="curve")
        if p > 0.95:
            px = x0 + (pk - 400) / 300 * (x1 - x0)
            dr.text((px + (-34 if pk == 534 else 34 if pk == 564 else 0), gy0 - 18), f"{pk} nm", font=F(30, "Bold"), fill=col, anchor="mb")
    # spectrum bars
    bar = SPEC if mode == "human" else SPEC_DOG
    strip = Image.fromarray(np.repeat(bar[None], 70, 0)).resize((x1 - x0, 70))
    frame.paste(strip, (x0, 930))
    dr.text((x0, 1030), "400 nm", font=F(28, "Medium"), fill=(170, 170, 170), anchor="lm")
    dr.text((x1, 1030), "700 nm", font=F(28, "Medium"), fill=(170, 170, 170), anchor="rm")
    lab = "The rainbow, as you see it" if mode == "human" else "The same rainbow, simulated for a dog"
    dr.text((W // 2, 1100), lab, font=F(36, "SemiBold"), fill=(220, 220, 220), anchor="mm")
    dr.text((W // 2, 1170), "Cone peaks: Bowmaker & Dartnall 1980; Neitz et al. 1989", font=F(24, "Regular"), fill=(130, 130, 130), anchor="mm")

def acuity_card(frame, p):
    dr = ImageDraw.Draw(frame)
    dr.rounded_rectangle((90, 330, 990, 760), radius=36, fill=(12, 14, 20))
    dr.text((W // 2, 400), "Sharpness: about 20/75", font=F(50, "Black"), fill="white", anchor="mm")
    # distance bars
    full = 560
    for i, (lab, ft, col) in enumerate([("YOU", 75, (255, 255, 255)), ("DOG", 20, (255, 214, 0))]):
        y = 500 + i * 110; L = int(full * ft / 75 * ease(p))
        dr.text((140, y), lab, font=F(40, "Black"), fill=col, anchor="lm")
        dr.rounded_rectangle((260, y - 18, 260 + max(L, 6), y + 18), radius=18, fill=col)
        if p > 0.6: dr.text((270 + L, y), f"  {ft} ft", font=F(36, "Bold"), fill=col, anchor="lm")
    dr.text((W // 2, 715), "Same detail, much closer (Miller & Murphy 1995)", font=F(28, "Regular"), fill=(150, 150, 150), anchor="mm")

def eye_card(frame, p):
    dr = ImageDraw.Draw(frame)
    dr.rounded_rectangle((90, 330, 990, 1010), radius=36, fill=(12, 14, 20, 255))
    cx, cy, r = 600, 690, 230
    dr.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(230, 230, 230), width=8)            # eyeball
    dr.arc((cx - r + 34, cy - r + 34, cx + r - 34, cy + r - 34), 120, 240, fill=(255, 120, 120), width=12)  # retina (back = left)
    dr.arc((cx - r + 16, cy - r + 16, cx + r - 16, cy + r - 16), 125, 235, fill=(80, 230, 230), width=10)  # tapetum just behind? drawn inside for legibility
    dr.ellipse((cx + r - 70, cy - 70, cx + r - 10, cy + 70), outline=(200, 200, 255), width=6)  # lens (front = right)
    dr.text((cx - r - 10, cy - r + 10), "retina", font=F(32, "Bold"), fill=(255, 140, 140), anchor="rm")
    dr.text((cx - r - 10, cy + r - 20), "tapetum", font=F(32, "Bold"), fill=(80, 230, 230), anchor="rm")
    dr.text((cx + r - 40, cy + 110), "lens", font=F(28, "Bold"), fill=(200, 200, 255), anchor="mm")
    # light ray in (right -> left) then reflected back
    sx, ex = 1000, cx - r + 40
    q1 = ease(p * 2); q2 = ease(p * 2 - 1)
    ax = sx + (ex - sx) * q1
    dr.line((sx, cy - 30, ax, cy - 30), fill=(255, 230, 80), width=10)
    if q2 > 0:
        bx = ex + (sx - ex) * q2
        dr.line((ex, cy + 30, bx, cy + 30), fill=(255, 230, 80), width=10)
        dr.polygon([(bx + 22, cy + 30), (bx - 4, cy + 14), (bx - 4, cy + 46)], fill=(255, 230, 80))
    dr.text((W // 2, 400), "A built-in mirror", font=F(52, "Black"), fill="white", anchor="mm")
    dr.text((W // 2, 960), "Light gets a second pass through the retina", font=F(32, "SemiBold"), fill=(210, 210, 210), anchor="mm")

TOYS = [(220, 30, 30), (255, 140, 0), (40, 170, 60), (30, 90, 230), (255, 215, 0)]
def toys_card(frame, p):
    dr = ImageDraw.Draw(frame)
    dr.rounded_rectangle((70, 380, 1010, 1180), radius=36, fill=(12, 14, 20))
    dr.text((W // 2, 450), "Toy colours", font=F(52, "Black"), fill="white", anchor="mm")
    dog = dog_colour(np.array([TOYS], dtype=np.uint8))[0]
    for row, (lab, cols, y) in enumerate([("YOU", TOYS, 620), ("DOG", dog, 860)]):
        dr.text((140, y), lab, font=F(40, "Black"), fill=(255, 214, 0) if row else "white", anchor="lm")
        for i, c in enumerate(cols):
            x = 340 + i * 150; rr = 58
            dr.ellipse((x - rr, y - rr, x + rr, y + rr), fill=tuple(int(v) for v in c))
    if p > 0.5:
        for i in (3, 4):
            x = 340 + i * 150
            dr.rounded_rectangle((x - 72, 535, x + 72, 945), radius=30, outline=(255, 214, 0), width=8)
        dr.text((W // 2, 1060), "Blue and yellow stay bright for dogs", font=F(38, "Bold"), fill=(255, 214, 0), anchor="mm")
        dr.text((W // 2, 1130), "Red, orange and green look alike", font=F(34, "SemiBold"), fill=(200, 200, 200), anchor="mm")

CREDITS = ("Photos: M. Bowden (CC BY), Slyronit (CC BY-SA 4.0), A S M Jobaer (CC BY-SA 4.0),\n"
           "L.Cpl. C. Polom / USMC (public domain), J. Bourn (CC0). Dog views are simulations.")

def frame_at(t):
    T = TIM
    if t < T[2][0]:                              # S1 ball: human -> dog wipe
        lt = t / T[2][0]; big, dg, dgb = BALL
        hum = kb(big, lt); dog = kb(dg, lt)
        fr = wipe(hum, dog, ease((t - 2.5) / 1.6))
        if t < 2.6: tag(fr, (W // 2, 330), "YOU SEE", bg=(255, 255, 255))
        else: tag(fr, (W // 2, 330), "YOUR DOG SEES", sz=44)
        headline(fr, "HOW DOGS SEE THE WORLD")
    elif t < T[5][0]:                            # S2 cones
        lt = (t - T[2][0]) / (T[5][0] - T[2][0]); big, dg, dgb = BEAGLE
        fr = dim(kb(big, lt, z0=1.05, z1=1.15, cy=0.35), 0.35)
        if t >= T[3][0] - 0.2:
            if t < T[3][1] - 1.3: spectrum_card(fr, "human", (t - T[3][0] + 0.2) / 1.6)
            else: spectrum_card(fr, "dog", (t - (T[3][1] - 1.3)) / 1.6)
        headline(fr, "THE EYE")
    elif t < T[5][0] + 3.3:                      # S3a shepherd wipe
        t0 = T[5][0]; lt = (t - t0) / 3.3; big, dg, dgb = SHEP
        fr = wipe(kb(big, lt, cx=0.3), kb(dg, lt, cx=0.3), ease((t - t0 - 0.4) / 1.6))
        tag(fr, (W // 2, 330), "YOU SEE" if t < t0 + 1.2 else "YOUR DOG SEES", bg=(255, 255, 255) if t < t0 + 1.2 else (255, 214, 0), sz=44)
        headline(fr, "RED + GREEN = SAME-ISH")
    elif t < T[6][0]:                            # S3b tulips split
        big, dg, dgb = TUL_HALF; lt = (t - T[5][0] - 3.3) / 3.5
        top = kb(big, lt, W, H // 2); bot = kb(dg, lt, W, H // 2)
        fr = Image.new("RGB", (W, H)); fr.paste(top, (0, 0)); fr.paste(bot, (0, H // 2))
        ImageDraw.Draw(fr).rectangle((0, H // 2 - 4, W, H // 2 + 4), fill=(255, 214, 0))
        tag(fr, (W // 2, 330), "YOU", bg=(255, 255, 255)); tag(fr, (W // 2, H // 2 + 80), "DOG", sz=44)
        headline(fr, "RED + GREEN = SAME-ISH")
    elif t < T[7][0]:                            # S4 acuity
        lt = (t - T[6][0]) / (T[7][0] - T[6][0]); big, dg, dgb = SHEP
        a = ease((t - T[6][0] - 0.3) / 1.5)
        fr = Image.blend(kb(dg, lt, cx=0.3, z0=1.08, z1=1.12), kb(dgb, lt, cx=0.3, z0=1.08, z1=1.12), a)
        if t > T[6][0] + 1.7: acuity_card(fr, (t - T[6][0] - 1.7) / 1.5)
        headline(fr, "SOFTER FOCUS")
    elif t < T[9][0]:                            # S5 night / tapetum
        lt = (t - T[7][0]) / (T[9][0] - T[7][0]); big, dg, dgb = NIGHT
        bg = kb(big, lt, z0=1.0, z1=1.35, cx=0.62, cy=0.3)
        if t < T[8][0]: fr = dim(bg, 0.25); eye_card(fr, (t - T[7][0] - 0.8) / 3.0)
        else: fr = bg
        headline(fr, "NIGHT VISION")
    else:                                        # S6 toys + end
        lt = (t - T[9][0]) / (TOTAL - T[9][0]); big, dg, dgb = BALL
        fr = dim(kb(dg, lt), 0.55); toys_card(fr, (t - T[9][0]) / 2.0)
        headline(fr, "PRO TIP")
        if t > TOTAL - 2.6:
            dr = ImageDraw.Draw(fr)
            dr.text((W // 2, 1300), "THE OTHER EYES", font=F(48, "Black"), fill="white", anchor="mm")
            dr.multiline_text((W // 2, 1760), CREDITS, font=F(22, "Regular"), fill=(170, 170, 170), anchor="mm", align="center")
    caption(fr, t)
    return fr

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "stills":
        for t in [1.0, 4.5, 9.0, 13.0, 16.5, 19.5, 25.0, 31.0, 34.0, 38.5, TOTAL - 0.5]:
            frame_at(t).resize((540, 960)).save(f"/tmp/still_{t:05.1f}.jpg")
        sys.exit()
    out = D + "dog_sample_9x16.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-i", D + "vo_heart.wav", "-af", "apad,loudnorm=I=-14:TP=-1.5:LRA=11", "-t", f"{TOTAL:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n = int(TOTAL * FPS)
    for i in range(n): p.stdin.write(frame_at(i / FPS).tobytes())
    p.stdin.close(); p.wait(); print(out)
