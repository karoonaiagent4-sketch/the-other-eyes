"""Comic-style (style B) drawing kit for The Other Eyes: every character, prop and background is drawn in code
(pycairo), so the cast looks the same in every episode and nothing needs a licence. Approved by the owner 2026-12-10."""
import math
import numpy as np
import cairo

W, H, FPS = 1080, 1920, 30
FONT = "Inter"
INK = (0.106, 0.106, 0.11)
CREAM = (0.965, 0.937, 0.886)
YEL = (1.0, 0.84, 0.0)
CYEL = (1.0, 0.86, 0.12)
RED = (0.90, 0.16, 0.20)
PAPER = (0.98, 0.95, 0.86)
ORANGE = (0.95, 0.62, 0.26)
SKIN = (0.96, 0.80, 0.68)
HAIR = (0.20, 0.14, 0.12)
SWEATER = (0.93, 0.90, 0.84)
SOFA = (0.55, 0.62, 0.66)
GLOW = (0.55, 0.90, 1.0)
SKY = (0.70, 0.86, 0.95); GRASS = (0.55, 0.78, 0.42); PATH = (0.90, 0.84, 0.70)
PG = (0.62, 0.65, 0.72); PG_D = (0.45, 0.48, 0.56); STONE = (0.72, 0.72, 0.70)
JACKET = (0.30, 0.45, 0.62); BREAD = (0.93, 0.76, 0.45)
LW = 7
COLORS = {"yel": CYEL, "red": RED, "white": (1, 1, 1), "ink": INK, "cyan": GLOW, "orange": ORANGE}


def ease(x): x = min(max(x, 0.0), 1.0); return x * x * (3 - 2 * x)


# ------------------------------------------------------------------ primitives

def stroke_fill(ctx, fill, lw=LW):
    if fill is not None:
        ctx.set_source_rgb(*fill); ctx.fill_preserve()
    ctx.set_source_rgb(*INK); ctx.set_line_width(lw); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.stroke()


def ellipse(ctx, x, y, rx, ry):
    ctx.save(); ctx.translate(x, y); ctx.scale(rx, ry); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore()


def rrect(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0); ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi); ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); ctx.close_path()


def text(ctx, s, x, y, size, color=(1, 1, 1), weight=cairo.FONT_WEIGHT_BOLD, outline=8, align="c", font="Inter"):
    ctx.select_font_face(font, cairo.FONT_SLANT_NORMAL, weight); ctx.set_font_size(size)
    xb, yb, tw, th, xa, ya = ctx.text_extents(s)
    ox = x - tw / 2 - xb if align == "c" else x
    ctx.move_to(ox, y + th / 2); ctx.text_path(s)
    if outline:
        ctx.set_source_rgb(*INK); ctx.set_line_width(outline); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.stroke_preserve()
    ctx.set_source_rgb(*color); ctx.fill()
    return tw


def tag(ctx, s, x, y, size=44, bg=YEL, fg=INK):
    ctx.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(size)
    tw = ctx.text_extents(s)[2]
    rrect(ctx, x - tw / 2 - 26, y - size * 0.8, tw + 52, size * 1.6, 18); stroke_fill(ctx, bg, 5)
    text(ctx, s, x, y, size, fg, outline=0)


def arrow(ctx, x0, y0, x1, y1):
    ctx.move_to(x0, y0); ctx.curve_to(x0 + 60, y0 + 80, x1 - 80, y1 - 60, x1, y1)
    ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    ang = math.atan2(y1 - (y1 - 60), x1 - (x1 - 80))
    for d in (-0.5, 0.5):
        ctx.move_to(x1, y1); ctx.line_to(x1 - 36 * math.cos(ang + d), y1 - 36 * math.sin(ang + d)); ctx.stroke()



# ------------------------------------------------------------------ cast

def cat(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, glasses=True, smug=False, lying=False):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    # tail
    ctx.move_to(70, 120)
    a = tail
    ctx.curve_to(190, 120 + 40 * math.sin(a), 200, -20 + 60 * math.sin(a + 1), 150 + 30 * math.sin(a), -60)
    ctx.set_source_rgb(*INK); ctx.set_line_width(34); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.stroke_preserve()
    ctx.set_source_rgb(*ORANGE); ctx.set_line_width(20); ctx.stroke()
    # body
    if lying: ellipse(ctx, 0, 140, 210, 85)
    else: ellipse(ctx, 0, 110, 130, 150)
    stroke_fill(ctx, ORANGE)
    # belly
    if not lying:
        ellipse(ctx, 0, 150, 70, 95); ctx.set_source_rgb(1, 0.93, 0.82); ctx.fill()
        for dx in (-45, 45):   # paws
            ellipse(ctx, dx, 250, 38, 24); stroke_fill(ctx, (1, 0.93, 0.82), 6)
    # head
    hy = -90 if not lying else 40
    hx = 0 if not lying else -150
    for sx in (-1, 1):     # ears
        ctx.move_to(hx + sx * 40, hy - 85); ctx.line_to(hx + sx * 105, hy - 150); ctx.line_to(hx + sx * 115, hy - 45); ctx.close_path(); stroke_fill(ctx, ORANGE)
        ctx.move_to(hx + sx * 58, hy - 88); ctx.line_to(hx + sx * 98, hy - 128); ctx.line_to(hx + sx * 102, hy - 65); ctx.close_path(); ctx.set_source_rgb(0.98, 0.70, 0.70); ctx.fill()
    ellipse(ctx, hx, hy, 135, 112); stroke_fill(ctx, ORANGE)
    # stripes
    ctx.set_source_rgb(*INK); ctx.set_line_width(6)
    for dx in (-22, 0, 22):
        ctx.move_to(hx + dx, hy - 108); ctx.line_to(hx + dx * 0.8, hy - 78); ctx.stroke()
    # eyes
    for sx in (-1, 1):
        ex, ey = hx + sx * 50, hy - 10
        if blink:
            ctx.move_to(ex - 26, ey); ctx.curve_to(ex - 10, ey + 12, ex + 10, ey + 12, ex + 26, ey); ctx.set_line_width(7); ctx.stroke()
            continue
        ellipse(ctx, ex, ey, 30, 32 if not smug else 18); stroke_fill(ctx, (0.85, 0.92, 0.45), 6)
        ellipse(ctx, ex + look[0] * 10, ey + look[1] * 8, 7, 22 if not smug else 12); ctx.set_source_rgb(*INK); ctx.fill()
        if smug:   # heavy lids
            ctx.move_to(ex - 34, ey - 4); ctx.line_to(ex + 34, ey - 4); ctx.set_line_width(8); ctx.stroke()
    if glasses:
        for sx in (-1, 1):
            ctx.arc(hx + sx * 50, hy - 10, 44, 0, 2 * math.pi); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
        ctx.move_to(hx - 6, hy - 14); ctx.line_to(hx + 6, hy - 14); ctx.stroke()
    # nose + mouth
    ctx.move_to(hx - 12, hy + 30); ctx.line_to(hx + 12, hy + 30); ctx.line_to(hx, hy + 44); ctx.close_path(); stroke_fill(ctx, (0.95, 0.55, 0.6), 5)
    ctx.move_to(hx, hy + 44); ctx.curve_to(hx - 4, hy + 62, hx - 26, hy + 62, hx - 30, hy + 50)
    ctx.move_to(hx, hy + 44); ctx.curve_to(hx + 4, hy + 62, hx + 26, hy + 62, hx + 30, hy + 50)
    ctx.set_line_width(5); ctx.stroke()
    for sx in (-1, 1):   # whiskers
        for k in (-1, 0, 1):
            ctx.move_to(hx + sx * 70, hy + 40 + k * 10); ctx.line_to(hx + sx * 165, hy + 30 + k * 24); ctx.set_line_width(4); ctx.stroke()
    ctx.restore()


def pigeon(ctx, x, y, s=1.0, bob=0.0, stone=False, crust=False, look=1, step=0.0):
    body = STONE if stone else PG; dark = STONE if stone else PG_D
    ctx.save(); ctx.translate(x, y); ctx.scale(s * look, s)
    # legs
    for dx, ph in ((-20, 0), (25, math.pi)):
        lift = max(0, math.sin(step + ph)) * 18
        ctx.move_to(dx, 90); ctx.line_to(dx + 5, 150 - lift); ctx.set_source_rgb(0.85, 0.35, 0.35); ctx.set_line_width(10); ctx.stroke()
        ctx.move_to(dx - 15, 152 - lift); ctx.line_to(dx + 25, 152 - lift); ctx.stroke()
    # tail
    ctx.move_to(-110, 20); ctx.line_to(-200, 70); ctx.line_to(-185, 95); ctx.line_to(-90, 70); ctx.close_path(); stroke_fill(ctx, dark)
    # body
    ellipse(ctx, -10, 40, 125, 80); stroke_fill(ctx, body)
    # wing
    ctx.move_to(-90, 20); ctx.curve_to(-40, -10, 60, 0, 70, 40); ctx.curve_to(20, 80, -60, 80, -120, 60); ctx.close_path(); stroke_fill(ctx, dark)
    for k in range(3):
        ctx.move_to(-60 + k * 30, 35); ctx.line_to(-75 + k * 30, 60); ctx.set_line_width(5); ctx.stroke()
    # neck + head (bob moves the head forward/back)
    hx = 80 + bob * 40; hy = -55
    ctx.move_to(40, 10); ctx.curve_to(60, -20, hx - 30, hy + 30, hx - 20, hy + 10); ctx.line_to(hx + 30, hy + 20); ctx.curve_to(hx + 10, hy + 60, 90, 60, 80, 70); ctx.close_path()
    if stone: stroke_fill(ctx, STONE)
    else:
        g = cairo.LinearGradient(40, 0, hx + 30, hy); g.add_color_stop_rgb(0, 0.35, 0.62, 0.50); g.add_color_stop_rgb(1, 0.55, 0.40, 0.68)
        ctx.set_source(g); ctx.fill_preserve(); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    ellipse(ctx, hx, hy, 46, 42); stroke_fill(ctx, body)
    # eye
    ellipse(ctx, hx + 12, hy - 8, 13, 13); stroke_fill(ctx, (0.97, 0.55, 0.15) if not stone else STONE, 5)
    ellipse(ctx, hx + 14, hy - 8, 5, 5); ctx.set_source_rgb(*INK); ctx.fill()
    # beak + cere
    ctx.move_to(hx + 38, hy - 2); ctx.line_to(hx + 78, hy + 8); ctx.line_to(hx + 38, hy + 14); ctx.close_path(); stroke_fill(ctx, (0.25, 0.25, 0.27) if not stone else STONE, 5)
    ellipse(ctx, hx + 42, hy - 4, 10, 6); ctx.set_source_rgb(1, 1, 1); ctx.fill()
    if crust:
        ctx.save(); ctx.translate(hx + 80, hy + 10); ctx.rotate(0.3)
        rrect(ctx, -10, -12, 90, 26, 10); stroke_fill(ctx, (0.75, 0.52, 0.25), 5); ctx.restore()
    ctx.restore()


def man(ctx, x, y, s=1.0, look="phone", phone=True, eating=False):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-170, 420); ctx.curve_to(-180, 180, -120, 110, 0, 110); ctx.curve_to(120, 110, 180, 180, 170, 420); ctx.close_path(); stroke_fill(ctx, JACKET)
    rrect(ctx, -30, 60, 60, 70, 20); stroke_fill(ctx, SKIN)
    ellipse(ctx, 0, -20, 118, 132); stroke_fill(ctx, SKIN)
    ctx.move_to(-118, -30); ctx.curve_to(-120, -150, 110, -175, 118, -30); ctx.curve_to(80, -100, -60, -110, -118, -30); ctx.close_path(); stroke_fill(ctx, (0.35, 0.22, 0.15))
    ox, oy = {"phone": (0, 12), "pigeon": (-16, 4), "front": (0, 0), "sandwich": (14, 12)}[look]
    for sx in (-1, 1):
        ellipse(ctx, sx * 45 + ox, -10 + oy, 9, 11); ctx.set_source_rgb(*INK); ctx.fill()
        ctx.move_to(sx * 45 - 22, -44); ctx.line_to(sx * 45 + 22, -44); ctx.set_line_width(7); ctx.stroke()
    # stubble beard
    ctx.move_to(-95, 30); ctx.curve_to(-70, 120, 70, 120, 95, 30); ctx.curve_to(60, 80, -60, 80, -95, 30); ctx.close_path()
    ctx.set_source_rgba(0.35, 0.22, 0.15, 0.55); ctx.fill()
    if eating: ellipse(ctx, 0, 60, 22, 18); stroke_fill(ctx, (0.35, 0.1, 0.12), 6)
    else: ctx.move_to(-25, 58); ctx.line_to(25, 58); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()
    if phone:
        px, py = 0, 260
        rrect(ctx, px - 55, py - 95, 110, 190, 18); stroke_fill(ctx, (0.12, 0.13, 0.16))
        rrect(ctx, px - 43, py - 80, 86, 160, 10); ctx.set_source_rgb(*GLOW); ctx.fill()
        for sx in (-1, 1): ellipse(ctx, px + sx * 62, py + 40, 34, 44); stroke_fill(ctx, SKIN, 6)
    ctx.restore()


def woman(ctx, x, y, s=1.0, expr="smile", look="phone", glow=1.0, hand_mouth=False, hold="phone"):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    # torso
    ctx.move_to(-170, 420); ctx.curve_to(-180, 180, -120, 110, 0, 110); ctx.curve_to(120, 110, 180, 180, 170, 420); ctx.close_path(); stroke_fill(ctx, SWEATER)
    # neck + head
    rrect(ctx, -30, 60, 60, 70, 20); stroke_fill(ctx, SKIN)
    # hair back
    ellipse(ctx, 0, -40, 150, 165); stroke_fill(ctx, HAIR)
    ellipse(ctx, 0, -20, 118, 135); stroke_fill(ctx, SKIN)
    # fringe
    ctx.move_to(-122, -40); ctx.curve_to(-100, -170, 110, -190, 125, -30); ctx.curve_to(60, -110, -40, -100, -122, -40); ctx.close_path(); stroke_fill(ctx, HAIR)
    # eyes
    ox, oy = {"phone": (0, 10), "down": (0, 10), "cat": (-14, 6), "left": (-14, 6), "right": (14, 6), "front": (0, 0), "up": (0, -8)}[look]
    for sx in (-1, 1):
        ex, ey = sx * 45, -10
        if expr == "blink":
            ctx.move_to(ex - 22, ey); ctx.curve_to(ex - 8, ey + 12, ex + 8, ey + 12, ex + 22, ey); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
        elif expr == "gasp":
            ellipse(ctx, ex, ey, 20, 24); stroke_fill(ctx, (1, 1, 1), 5)
            ellipse(ctx, ex + ox * 0.6, ey + oy * 0.6, 8, 8); ctx.set_source_rgb(*INK); ctx.fill()
        else:
            ellipse(ctx, ex + ox, ey + oy, 9, 11); ctx.set_source_rgb(*INK); ctx.fill()
            # brows
            ctx.move_to(ex - 22, ey - 32 + (6 if expr == "annoyed" and sx * -1 > 0 else 0)); ctx.line_to(ex + 22, ey - 36 + (8 if expr == "annoyed" and sx > 0 else 0))
            ctx.set_line_width(6); ctx.stroke()
    # cheeks
    if expr == "smile":
        for sx in (-1, 1): ellipse(ctx, sx * 70, 35, 20, 12); ctx.set_source_rgba(0.95, 0.5, 0.5, 0.45); ctx.fill()
    # mouth
    ctx.set_source_rgb(*INK); ctx.set_line_width(6)
    if expr in ("smile", "blink"):
        ctx.move_to(-40, 50); ctx.curve_to(-20, 80, 20, 80, 40, 50); ctx.close_path(); stroke_fill(ctx, (1, 1, 1), 6)
    elif expr == "gasp":
        ellipse(ctx, 0, 62, 20, 28); stroke_fill(ctx, (0.35, 0.1, 0.12), 6)
    elif expr == "annoyed":
        ctx.move_to(-28, 62); ctx.line_to(28, 56); ctx.stroke()
    else:
        ctx.move_to(-25, 58); ctx.line_to(25, 58); ctx.stroke()
    # what she holds
    px, py = 0, 260
    if hold == "phone":
        if glow > 0:
            g = cairo.RadialGradient(px, py - 40, 10, px, py - 40, 260)
            g.add_color_stop_rgba(0, *GLOW, 0.55 * glow); g.add_color_stop_rgba(1, *GLOW, 0)
            ctx.set_source(g); ctx.arc(px, py - 40, 260, 0, 2 * math.pi); ctx.fill()
        rrect(ctx, px - 55, py - 95, 110, 190, 18); stroke_fill(ctx, (0.12, 0.13, 0.16))
        rrect(ctx, px - 43, py - 80, 86, 160, 10); ctx.set_source_rgb(*GLOW); ctx.fill()
    elif hold == "book":
        for sx in (-1, 1):
            ctx.move_to(px, py - 70); ctx.line_to(px + sx * 150, py - 90); ctx.line_to(px + sx * 150, py + 60); ctx.line_to(px, py + 80); ctx.close_path()
            stroke_fill(ctx, (1, 1, 1))
            for k in range(4):
                ctx.move_to(px + sx * 25, py - 40 + k * 28); ctx.line_to(px + sx * 125, py - 52 + k * 28); ctx.set_line_width(4); ctx.stroke()
        rrect(ctx, px - 160, py + 50, 320, 26, 8); stroke_fill(ctx, RED, 5)
    elif hold == "keys":
        keys(ctx, px + 150, py - 160, 1.0)
        ellipse(ctx, px + 150, py - 120, 34, 44); stroke_fill(ctx, SKIN, 6)
    if hold in ("phone", "book"):
        for sx in (-1, 1):
            ellipse(ctx, px + sx * (62 if hold == "phone" else 150), py + 40, 34, 44); stroke_fill(ctx, SKIN, 6)
    if hand_mouth:
        ellipse(ctx, 30, 70, 46, 38); stroke_fill(ctx, SKIN, 6)
    ctx.restore()



# ------------------------------------------------------------------ props

def sandwich(ctx, x, y, s=1.0, bitten=True, gone=False):
    if gone: return
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-90, 20); ctx.line_to(90, 20); ctx.line_to(0, -60); ctx.close_path(); stroke_fill(ctx, BREAD, 6)
    ctx.move_to(-80, 8); ctx.line_to(80, 8); ctx.set_source_rgb(0.35, 0.75, 0.35); ctx.set_line_width(10); ctx.stroke()
    ctx.restore()

def laptop(ctx, x, y, s=1.0, typed=""):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    rrect(ctx, -260, -330, 520, 340, 20); stroke_fill(ctx, (0.25, 0.27, 0.31))
    rrect(ctx, -235, -305, 470, 290, 10); ctx.set_source_rgb(1, 1, 1); ctx.fill()
    if typed:
        lines = [typed[i:i + 16] for i in range(0, len(typed), 16)][:6]
        for i, l in enumerate(lines): text(ctx, l, -215, -270 + i * 44, 36, INK, outline=0, align="l", font="DejaVu Sans Mono")
    ctx.move_to(-300, 10); ctx.line_to(300, 10); ctx.line_to(340, 80); ctx.line_to(-340, 80); ctx.close_path(); stroke_fill(ctx, (0.78, 0.80, 0.84))
    ctx.restore()

def sofa(ctx, y=1250):
    rrect(ctx, 80, y - 520, 920, 420, 70); stroke_fill(ctx, SOFA)
    rrect(ctx, 40, y - 230, 1000, 260, 60); stroke_fill(ctx, (0.50, 0.57, 0.61))
    rrect(ctx, 20, y - 330, 150, 360, 60); stroke_fill(ctx, SOFA); rrect(ctx, 910, y - 330, 150, 360, 60); stroke_fill(ctx, SOFA)


def star(ctx, x, y, r):
    ctx.move_to(x, y - r)
    for i in range(1, 10):
        a = -math.pi / 2 + i * math.pi / 5; rr = r if i % 2 == 0 else r * 0.45
        ctx.line_to(x + rr * math.cos(a), y + rr * math.sin(a))
    ctx.close_path(); stroke_fill(ctx, CYEL, 7)



# ------------------------------------------------------------------ backgrounds

def room(ctx):
    ctx.set_source_rgb(*CREAM); ctx.paint()
    ctx.set_source_rgb(0.92, 0.88, 0.80); ctx.rectangle(0, 1250, W, H - 1250); ctx.fill()
    ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.move_to(0, 1250); ctx.line_to(W, 1250); ctx.stroke()
    # wall frame doodle
    rrect(ctx, 700, 420, 230, 170, 10); stroke_fill(ctx, (1, 1, 1), 6)
    ctx.move_to(720, 560); ctx.line_to(790, 470); ctx.line_to(840, 530); ctx.line_to(870, 500); ctx.line_to(910, 560); ctx.set_line_width(5); ctx.stroke()

def park(ctx, bench_y=1360):
    ctx.set_source_rgb(*SKY); ctx.paint()
    ellipse(ctx, 150, 560, 100, 30); stroke_fill(ctx, (1, 1, 1), 5); ellipse(ctx, 950, 700, 80, 26); stroke_fill(ctx, (1, 1, 1), 5)
    ctx.rectangle(0, 1080, W, H - 1080); ctx.set_source_rgb(*GRASS); ctx.fill()
    ctx.move_to(0, 1080); ctx.line_to(W, 1080); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    ctx.move_to(0, 1560); ctx.curve_to(300, 1520, 700, 1600, W, 1550); ctx.line_to(W, H); ctx.line_to(0, H); ctx.close_path(); stroke_fill(ctx, PATH, 5)
    # bench
    for k in range(2): rrect(ctx, 90, bench_y - 230 + k * 70, 900, 46, 10); stroke_fill(ctx, (0.70, 0.45, 0.28), 6)
    rrect(ctx, 70, bench_y - 60, 940, 50, 10); stroke_fill(ctx, (0.70, 0.45, 0.28), 6)
    for lx in (150, 900): rrect(ctx, lx, bench_y - 20, 30, 150, 6); stroke_fill(ctx, (0.25, 0.25, 0.27), 6)



# ------------------------------------------------------------------ comic layer

def _last(xs, t):
    p = [x for x in xs if x <= t]
    return p[-1] if p else None


def cam(ctx, t, cuts, hits, total, punches=()):
    s = _last(cuts, t) or 0.0
    i = sum(1 for c in cuts if c <= t)
    nxt = min([c for c in cuts if c > t] + [total])
    ang = (0.07 if i % 2 else -0.06)                    # alternating Dutch angle per panel
    z = 1.0 + 0.06 * ease((t - s) / max(0.5, nxt - s))
    k = (t - s) / 0.25
    if k < 1: ang *= ease(k); z += 0.10 * (1 - ease(k))   # snap-in at each cut
    pp = [p for p in punches if s < p <= t]             # punch-in zooms inside a long panel (a new framing every ~2.5 s)
    if pp:
        z += 0.10 * (len(pp) % 2) * ease((t - pp[-1]) / 0.12) + 0.10 * (1 - len(pp) % 2) * (1 - ease((t - pp[-1]) / 0.12))
    h = _last(hits, t); dx = 0
    if h is not None and t - h < 0.5:
        z += 0.12 * math.exp(-(t - h) * 8)
        if t - h < 0.2: dx = math.sin(t * 100) * 16
    ctx.save(); ctx.translate(W / 2 + dx, 950); ctx.rotate(ang); ctx.scale(z, z); ctx.translate(-W / 2, -950)


def action_bg(ctx, t, c1=CYEL, c2=RED, cx=W / 2, cy=1000):
    ctx.set_source_rgb(*c1); ctx.paint()
    ctx.save(); ctx.translate(cx, cy)
    rng = np.random.default_rng(int(t * 8))           # lines flicker on 2s like hand-drawn animation
    for i in range(70):
        a = i * 2 * math.pi / 70 + rng.uniform(-0.02, 0.02); w = rng.uniform(0.008, 0.025)
        r0 = rng.uniform(260, 420)
        ctx.move_to(r0 * math.cos(a), r0 * math.sin(a))
        ctx.line_to(2000 * math.cos(a - w), 2000 * math.sin(a - w)); ctx.line_to(2000 * math.cos(a + w), 2000 * math.sin(a + w)); ctx.close_path()
    ctx.set_source_rgb(*c2); ctx.fill()
    ctx.restore()


def burst(ctx, s, t0, t, x=W / 2, y=520, fill=CYEL, txt=RED, size=104):
    k = t - t0
    if k < 0: return
    sc = 1.0 + 1.0 * max(0.0, 1 - k / 0.12) ** 2
    ctx.save(); ctx.translate(x, y); ctx.rotate(-0.1); ctx.scale(sc, sc)
    ctx.select_font_face(FONT, cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(size)
    e = ctx.text_extents(s)
    while e.x_advance + 220 > 940 and size > 60: size -= 4; ctx.set_font_size(size); e = ctx.text_extents(s)   # long words stay inside the frame
    rx = e.x_advance / 2 + 110; ry = 150
    pts = []
    for i in range(28):
        a = i * 2 * math.pi / 28; r = 1.0 if i % 2 == 0 else 0.72 + 0.08 * math.sin(i * 7)
        pts.append((rx * r * math.cos(a), ry * r * math.sin(a)))
    for off, col in ((16, INK), (0, fill)):
        ctx.move_to(pts[0][0] + off, pts[0][1] + off)
        for p in pts[1:]: ctx.line_to(p[0] + off, p[1] + off)
        ctx.close_path(); ctx.set_source_rgb(*col); ctx.fill_preserve() if off == 0 else ctx.fill()
    ctx.set_source_rgb(*INK); ctx.set_line_width(9); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.stroke()
    ctx.move_to(-e.x_advance / 2 - e.x_bearing, size * 0.36); ctx.text_path(s)
    ctx.set_source_rgb(*INK); ctx.set_line_width(14); ctx.stroke_preserve()
    ctx.set_source_rgb(*txt); ctx.fill()
    ctx.restore()


def narration(ctx, t, tim, y=1560):
    for a, b, s in tim:
        if a - 0.05 <= t <= b + 0.3:
            ctx.select_font_face(FONT, cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(54)
            words, lines, cur = s.upper().split(), [], ""
            for w_ in words:
                tt = (cur + " " + w_).strip()
                if ctx.text_extents(tt).x_advance > 820 and cur: lines.append(cur); cur = w_
                else: cur = tt
            lines.append(cur)
            bw = max(ctx.text_extents(l).x_advance for l in lines) + 70; bh = len(lines) * 68 + 40
            x0 = W / 2 - bw / 2; y0 = y - bh / 2
            pop = min(1, (t - a + 0.05) / 0.1)
            ctx.save(); ctx.translate(W / 2, y); ctx.rotate(-0.015); ctx.scale(0.9 + 0.1 * pop, 0.9 + 0.1 * pop); ctx.translate(-W / 2, -y)
            ctx.rectangle(x0 + 12, y0 + 12, bw, bh); ctx.set_source_rgb(*INK); ctx.fill()
            ctx.rectangle(x0, y0, bw, bh); ctx.set_source_rgb(*CYEL); ctx.fill_preserve()
            ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
            for i, l in enumerate(lines):
                e = ctx.text_extents(l)
                ctx.move_to(W / 2 - e.x_advance / 2, y0 + 20 + 50 + i * 68 - 6); ctx.show_text(l)
            ctx.restore()
            return


def title(ctx, t, s, issue):
    ctx.save(); ctx.translate(W / 2, 250); ctx.rotate(-0.04)
    ctx.select_font_face(FONT, cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(78)
    e = ctx.text_extents(s); w = e.x_advance + 70
    ctx.rectangle(-w / 2 + 12, -60 + 12, w, 120); ctx.set_source_rgb(*INK); ctx.fill()
    ctx.rectangle(-w / 2, -60, w, 120); ctx.set_source_rgb(*RED); ctx.fill_preserve(); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    ctx.move_to(-e.x_advance / 2, 28); ctx.text_path(s); ctx.set_source_rgb(*INK); ctx.set_line_width(10); ctx.stroke_preserve()
    ctx.set_source_rgb(1, 1, 1); ctx.fill()
    # issue badge
    ctx.arc(w / 2 + 10, -50, 52, 0, 2 * math.pi); ctx.set_source_rgb(*CYEL); ctx.fill_preserve(); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()
    ctx.set_font_size(40); e2 = ctx.text_extents(issue); ctx.move_to(w / 2 + 10 - e2.x_advance / 2, -36); ctx.show_text(issue)
    ctx.restore()


def border(ctx):
    ctx.set_source_rgb(*PAPER); ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    ctx.rectangle(0, 0, W, H); ctx.rectangle(34, 34, W - 68, H - 68); ctx.fill()
    ctx.set_fill_rule(cairo.FILL_RULE_WINDING)
    ctx.rectangle(34, 34, W - 68, H - 68); ctx.set_source_rgb(*INK); ctx.set_line_width(14); ctx.stroke()


def shadow(ctx, fn, *a, off=(16, 16), **k):
    ctx.push_group(); fn(ctx, *a, **k); pat = ctx.pop_group()
    ctx.save(); ctx.translate(*off); ctx.set_source_rgb(*INK); ctx.mask(pat); ctx.restore()
    ctx.set_source(pat); ctx.paint()



# ------------------------------------------------------------------ added for the daily comic format
DOG = (0.80, 0.58, 0.36); DOG_L = (0.98, 0.90, 0.78); DOG_EAR = (0.45, 0.30, 0.20)


def dog(ctx, x, y, s=1.0, blink=False, tilt=0.0, tail=0.0, look=(0, 0), mouth="smile", ears_up=False):
    """Sitting dog, same size and anchor as cat(): head centre at y-90, paws at y+250 (s=1)."""
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    a = math.sin(tail) * 0.6                                   # tail wag
    ctx.move_to(95, 190); ctx.curve_to(170, 170, 190 + 40 * a, 60, 170 + 70 * a, -10)
    ctx.set_source_rgb(*INK); ctx.set_line_width(34); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.stroke_preserve()
    ctx.set_source_rgb(*DOG); ctx.set_line_width(20); ctx.stroke()
    ellipse(ctx, 0, 120, 135, 145); stroke_fill(ctx, DOG)
    ellipse(ctx, 0, 150, 72, 95); ctx.set_source_rgb(*DOG_L); ctx.fill()
    for dx in (-50, 50): ellipse(ctx, dx, 255, 42, 26); stroke_fill(ctx, DOG_L, 6)
    rrect(ctx, -78, 8, 156, 30, 12); stroke_fill(ctx, RED, 6)                       # collar
    ellipse(ctx, 0, 52, 17, 17); stroke_fill(ctx, CYEL, 5)
    ctx.save(); ctx.translate(0, -90); ctx.rotate(tilt)
    ellipse(ctx, 0, 0, 128, 112); stroke_fill(ctx, DOG)
    ellipse(ctx, 0, 48, 74, 52); stroke_fill(ctx, DOG_L, 6)                         # muzzle
    for sx in (-1, 1):                                                              # floppy (or perked) ears
        ctx.save()
        if ears_up: ctx.translate(sx * 20, -55); ctx.rotate(-sx * 0.35)     # alert: ears lifted, still floppy
        ctx.move_to(sx * 85, -80); ctx.curve_to(sx * 175, -70, sx * 175, 60, sx * 135, 85); ctx.curve_to(sx * 105, 70, sx * 100, -20, sx * 70, -60); ctx.close_path()
        stroke_fill(ctx, DOG_EAR); ctx.restore()
    for sx in (-1, 1):
        ex, ey = sx * 46, -22
        if blink:
            ctx.move_to(ex - 20, ey); ctx.curve_to(ex - 8, ey + 10, ex + 8, ey + 10, ex + 20, ey); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
        else:
            ellipse(ctx, ex, ey, 19, 21); stroke_fill(ctx, (1, 1, 1), 5)
            ellipse(ctx, ex + look[0] * 7, ey + look[1] * 7, 10, 12); ctx.set_source_rgb(*INK); ctx.fill()
            ellipse(ctx, ex + look[0] * 7 + 4, ey + look[1] * 7 - 5, 3, 3); ctx.set_source_rgb(1, 1, 1); ctx.fill()
        ctx.move_to(ex - 18, ey - 36); ctx.line_to(ex + 14, ey - 40); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()
    ellipse(ctx, 0, 22, 26, 18); ctx.set_source_rgb(*INK); ctx.fill()               # nose
    ctx.set_source_rgb(*INK); ctx.set_line_width(5)
    ctx.move_to(0, 40); ctx.line_to(0, 62); ctx.stroke()
    if mouth == "open":
        ctx.move_to(-38, 62); ctx.curve_to(-20, 100, 20, 100, 38, 62); ctx.close_path(); stroke_fill(ctx, (0.45, 0.12, 0.15), 5)
        ellipse(ctx, 0, 96, 20, 26); stroke_fill(ctx, (0.98, 0.55, 0.62), 5)
    elif mouth == "flat":
        ctx.move_to(-30, 68); ctx.line_to(30, 68); ctx.stroke()
    else:
        ctx.move_to(0, 62); ctx.curve_to(-6, 78, -30, 78, -38, 64); ctx.move_to(0, 62); ctx.curve_to(6, 78, 30, 78, 38, 64); ctx.stroke()
    ctx.restore(); ctx.restore()


def keys(ctx, x, y, s=1.0):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.arc(0, 0, 26, 0, 2 * math.pi); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    for ang, col in ((0.5, CYEL), (1.3, (0.75, 0.78, 0.82))):
        ctx.save(); ctx.rotate(ang); rrect(ctx, 20, -10, 70, 20, 6); stroke_fill(ctx, col, 5)
        ellipse(ctx, 20, 0, 22, 22); stroke_fill(ctx, col, 5); ctx.restore()
    ctx.restore()


def shoes(ctx, x, y, s=1.0, color=RED):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    for dx in (-80, 80):
        ctx.move_to(dx - 70, 30); ctx.curve_to(dx - 70, -30, dx - 20, -40, dx, -10); ctx.curve_to(dx + 30, 0, dx + 75, 0, dx + 75, 30); ctx.close_path()
        stroke_fill(ctx, color)
        rrect(ctx, dx - 75, 22, 155, 18, 8); stroke_fill(ctx, (1, 1, 1), 5)
        for k in range(3): ctx.move_to(dx - 35 + k * 14, -20 + k * 6); ctx.line_to(dx - 22 + k * 14, -28 + k * 6); ctx.set_line_width(4); ctx.stroke()
    ctx.restore()


def cake(ctx, x, y, s=1.0, candle=False):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    rrect(ctx, -150, -60, 300, 120, 16); stroke_fill(ctx, (0.80, 0.55, 0.35))
    rrect(ctx, -110, -150, 220, 95, 14); stroke_fill(ctx, (0.98, 0.80, 0.85))
    ctx.move_to(-150, -40); ctx.curve_to(-100, 0, -60, -50, 0, -20); ctx.curve_to(60, 10, 100, -40, 150, -30); ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(14); ctx.stroke()
    ellipse(ctx, 0, -165, 20, 20); stroke_fill(ctx, RED, 5)
    if candle: rrect(ctx, 30, -220, 16, 70, 5); stroke_fill(ctx, GLOW, 4); ellipse(ctx, 38, -232, 10, 16); stroke_fill(ctx, CYEL, 4)
    ctx.restore()


def ball(ctx, x, y, s=1.0, color=(0.80, 0.95, 0.25)):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ellipse(ctx, 0, 0, 50, 50); stroke_fill(ctx, tuple(color))
    ctx.move_to(-45, -20); ctx.curve_to(-10, -5, -10, 25, -30, 40); ctx.move_to(45, 20); ctx.curve_to(10, 5, 10, -25, 30, -40)
    ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(7); ctx.stroke()
    ctx.restore()


def mat(ctx, x, y, s=1.0):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-420, 0); ctx.line_to(420, 0); ctx.line_to(360, 90); ctx.line_to(-360, 90); ctx.close_path(); stroke_fill(ctx, (0.55, 0.40, 0.80))
    ctx.restore()


def treats(ctx, x, y, s=1.0, tilt=0.0):
    ctx.save(); ctx.translate(x, y); ctx.rotate(tilt); ctx.scale(s, s)
    ctx.move_to(-80, -110); ctx.line_to(80, -110); ctx.line_to(95, 110); ctx.line_to(-95, 110); ctx.close_path(); stroke_fill(ctx, (0.55, 0.35, 0.75))
    rrect(ctx, -85, -130, 170, 30, 8); stroke_fill(ctx, CYEL, 5)
    text(ctx, "TREATS", 0, 10, 40, (1, 1, 1), outline=6)
    ctx.restore()


def book(ctx, x, y, s=1.0):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    rrect(ctx, -110, -70, 220, 140, 10); stroke_fill(ctx, RED)
    rrect(ctx, -95, -55, 190, 30, 6); stroke_fill(ctx, CYEL, 5)
    ctx.restore()


def bowl(ctx, x, y, s=1.0, label="", full=False):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    if full:
        ellipse(ctx, 0, -12, 100, 30); stroke_fill(ctx, (0.62, 0.38, 0.22), 5)
    ctx.move_to(-130, -10); ctx.line_to(130, -10); ctx.line_to(95, 60); ctx.line_to(-95, 60); ctx.close_path(); stroke_fill(ctx, GLOW)
    ellipse(ctx, 0, -10, 130, 22); stroke_fill(ctx, (0.40, 0.70, 0.85) if not full else (0.62, 0.38, 0.22), 5)
    if label: text(ctx, label, 0, 28, 30, INK, outline=0)
    ctx.restore()


def leash(ctx, x0, y0, x1, y1, slack=80):
    ctx.move_to(x0, y0); ctx.curve_to(x0, y0 + slack, x1, y1 + slack, x1, y1)
    ctx.set_source_rgb(*INK); ctx.set_line_width(14); ctx.stroke_preserve(); ctx.set_source_rgb(*RED); ctx.set_line_width(7); ctx.stroke()


def bubble(ctx, s, x, y, tx, ty, size=50):
    """Speech bubble centred at (x, y) with its tail pointing at (tx, ty)."""
    ctx.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(size)
    rows = s.split("\n"); w = max(ctx.text_extents(r).x_advance for r in rows) + 80; h = len(rows) * size * 1.2 + 50
    ctx.move_to(x - 40, y + h / 2 - 10); ctx.line_to(tx, ty); ctx.line_to(x + 30, y + h / 2 - 10); ctx.close_path(); stroke_fill(ctx, (1, 1, 1))
    ellipse(ctx, x, y, w / 2 + 20, h / 2 + 10); stroke_fill(ctx, (1, 1, 1))
    ctx.move_to(x - 40, y + h / 2 - 14); ctx.line_to(x + 30, y + h / 2 - 14); ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(14); ctx.stroke()
    for i, r in enumerate(rows): text(ctx, r, x, y - (len(rows) - 1) * size * 0.6 + i * size * 1.2, size, INK, outline=0)


def counter_box(ctx, s, x, y, size=64):
    ctx.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(size)
    w = ctx.text_extents(s).x_advance + 60
    rrect(ctx, x - w / 2, y - 55, w, 110, 20); stroke_fill(ctx, (1, 1, 1), 6)
    text(ctx, s, x, y, size, INK, outline=0)


def plinth(ctx, x, y, label="STATUE"):
    rrect(ctx, x - 160, y, 320, 64, 10); stroke_fill(ctx, STONE, 6)
    text(ctx, label, x, y + 32, 36, INK, outline=0)


def lamppost(ctx, x, y=1500):
    rrect(ctx, x - 14, y - 760, 28, 760, 8); stroke_fill(ctx, (0.25, 0.27, 0.31), 6)
    rrect(ctx, x - 40, y - 30, 80, 40, 8); stroke_fill(ctx, (0.25, 0.27, 0.31), 6)
    ctx.move_to(x - 60, y - 760); ctx.line_to(x + 60, y - 760); ctx.line_to(x + 40, y - 820); ctx.line_to(x - 40, y - 820); ctx.close_path(); stroke_fill(ctx, CYEL, 6)


def desk(ctx, y=1200):
    rrect(ctx, 40, y, 1000, 56, 12); stroke_fill(ctx, (0.72, 0.55, 0.40))
    for lx in (90, 950): rrect(ctx, lx, y + 50, 40, 400, 8); stroke_fill(ctx, (0.60, 0.45, 0.32), 6)


def hall(ctx):
    ctx.set_source_rgb(0.93, 0.86, 0.74); ctx.paint()
    ctx.rectangle(0, 1350, W, H - 1350); ctx.set_source_rgb(0.72, 0.52, 0.34); ctx.fill()
    ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.move_to(0, 1350); ctx.line_to(W, 1350); ctx.stroke()
    for k in range(1, 6): ctx.move_to(0, 1350 + k * 110); ctx.line_to(W, 1350 + k * 110); ctx.set_line_width(3); ctx.stroke()
    rrect(ctx, 600, 560, 360, 790, 14); stroke_fill(ctx, (0.55, 0.33, 0.22))                       # front door
    rrect(ctx, 680, 640, 200, 160, 10); stroke_fill(ctx, (0.80, 0.93, 1.0), 6)
    ellipse(ctx, 640, 980, 18, 18); stroke_fill(ctx, CYEL, 5)
    rrect(ctx, 560, 1330, 440, 40, 10); stroke_fill(ctx, (0.45, 0.62, 0.40), 5)                    # door mat
    rrect(ctx, 120, 600, 240, 22, 8); stroke_fill(ctx, (0.60, 0.45, 0.32), 5)                      # coat hook rail
    for hx in (170, 240, 310): ellipse(ctx, hx, 640, 10, 16); stroke_fill(ctx, INK, 3)


def kitchen(ctx):
    ctx.set_source_rgb(0.82, 0.92, 0.86); ctx.paint()
    for r in range(5):
        for c in range(12):
            rrect(ctx, c * 92 - 20, 880 + r * 56, 88, 52, 6); ctx.set_source_rgba(1, 1, 1, 0.55); ctx.fill()
    for c in range(3): rrect(ctx, 60 + c * 330, 360, 300, 330, 14); stroke_fill(ctx, (1, 1, 1), 6); ellipse(ctx, 60 + c * 330 + 150, 650, 30, 8); stroke_fill(ctx, INK, 3)
    rrect(ctx, -20, 1150, W + 40, 50, 10); stroke_fill(ctx, (0.72, 0.55, 0.40))                    # counter top
    for c in range(3): rrect(ctx, 40 + c * 340, 1220, 320, 760, 14); stroke_fill(ctx, (1, 1, 1), 6); rrect(ctx, 40 + c * 340 + 120, 1260, 80, 16, 8); stroke_fill(ctx, INK, 3)


def office(ctx):
    ctx.set_source_rgb(0.88, 0.86, 0.95); ctx.paint()
    rrect(ctx, 110, 430, 420, 400, 12); stroke_fill(ctx, SKY)                                       # window
    ctx.move_to(320, 430); ctx.line_to(320, 830); ctx.move_to(110, 630); ctx.line_to(530, 630); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    ellipse(ctx, 830, 560, 70, 70); stroke_fill(ctx, (1, 1, 1), 6)                                 # wall clock
    ctx.move_to(830, 560); ctx.line_to(830, 515); ctx.move_to(830, 560); ctx.line_to(865, 575); ctx.set_line_width(6); ctx.stroke()
    ctx.rectangle(0, 1450, W, H - 1450); ctx.set_source_rgb(0.62, 0.60, 0.72); ctx.fill()


def street(ctx):
    ctx.set_source_rgb(*SKY); ctx.paint()
    ellipse(ctx, 200, 520, 100, 30); stroke_fill(ctx, (1, 1, 1), 5)
    for i, (bx, bw, bh, col) in enumerate([(-20, 300, 560, (0.95, 0.75, 0.55)), (300, 260, 680, (0.75, 0.82, 0.92)), (580, 320, 520, (0.92, 0.62, 0.60)), (920, 200, 620, (0.80, 0.90, 0.70))]):
        rrect(ctx, bx, 1150 - bh, bw, bh + 20, 6); stroke_fill(ctx, col, 6)
        for r in range(int(bh // 130)):
            for c in range(int(bw // 100)):
                rrect(ctx, bx + 30 + c * 95, 1150 - bh + 40 + r * 130, 55, 75, 6); stroke_fill(ctx, (0.98, 0.95, 0.80), 4)
    ctx.rectangle(0, 1150, W, H - 1150); ctx.set_source_rgb(0.80, 0.80, 0.82); ctx.fill()
    ctx.move_to(0, 1150); ctx.line_to(W, 1150); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    for k in range(1, 6): ctx.move_to(0, 1150 + k * 150); ctx.line_to(W, 1150 + k * 150); ctx.set_line_width(3); ctx.stroke()


def close(ctx):
    ctx.set_source_rgb(*CREAM); ctx.paint()
    g = cairo.RadialGradient(W / 2, 800, 50, W / 2, 800, 800); g.add_color_stop_rgba(0, 1, 1, 1, 0.7); g.add_color_stop_rgba(1, 1, 1, 1, 0)
    ctx.set_source(g); ctx.paint()


def fact_card(ctx, head, rows, cite, y=640):
    ctx.save(); ctx.translate(W / 2, y)
    rrect(ctx, -450, -180, 900, 360, 36); stroke_fill(ctx, INK)
    text(ctx, head, 0, -110, 52, CYEL, outline=0)
    for i, r in enumerate(rows[:2]): text(ctx, r, 0, -20 + i * 76, 54 if len(r) < 30 else 48, (1, 1, 1), outline=0)
    text(ctx, cite, 0, 135, 22 if len(cite) < 70 else 18, (0.7, 0.7, 0.7), cairo.FONT_WEIGHT_NORMAL, outline=0)
    ctx.restore()


BACKGROUNDS = {"room": room, "park": park, "hall": hall, "kitchen": kitchen, "office": office, "street": street, "close": close}


def premise(ctx, s, y=372):
    """Always-on one-line banner under the title: who is talking and what this clip is about."""
    ctx.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); size = 40
    ctx.set_font_size(size)
    while ctx.text_extents(s).x_advance > 880 and size > 26: size -= 1; ctx.set_font_size(size)
    w = ctx.text_extents(s).x_advance + 44
    ctx.rectangle(W / 2 - w / 2 + 8, y - 34 + 8, w, 68); ctx.set_source_rgb(*INK); ctx.fill()
    ctx.rectangle(W / 2 - w / 2, y - 34, w, 68); ctx.set_source_rgb(1, 1, 1); ctx.fill_preserve()
    ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    text(ctx, s, W / 2, y, size, INK, outline=0)


def hook(ctx, t, s, until, y=1120):
    """Cold-open hook (v3 format): huge question in the middle third from frame 0, readable with the sound off."""
    if t > until: return
    rows = s.split("\n"); size = 112
    ctx.select_font_face(FONT, cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(size)
    while max(ctx.text_extents(r).x_advance for r in rows) > 860 and size > 60: size -= 4; ctx.set_font_size(size)
    pop = 1.0 + 0.08 * math.sin(min(t, 0.6) / 0.6 * math.pi)   # frame 0 is already fully readable (it is also the thumbnail)
    out = 1 - ease((t - (until - 0.15)) / 0.15)
    ctx.save(); ctx.translate(W / 2, y); ctx.rotate(-0.05); ctx.scale(pop * out + 0.02, pop * out + 0.02)
    lh = size * 1.12; y0 = -lh * (len(rows) - 1) / 2
    for i, r in enumerate(rows):
        e = ctx.text_extents(r); x = -e.x_advance / 2; yy = y0 + i * lh + size * 0.36
        ctx.move_to(x + 10, yy + 10); ctx.text_path(r); ctx.set_source_rgb(*INK); ctx.fill()
        ctx.move_to(x, yy); ctx.text_path(r); ctx.set_source_rgb(*INK); ctx.set_line_width(18); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.stroke_preserve()
        ctx.set_source_rgb(*(CYEL if i % 2 == 0 else (1, 1, 1))); ctx.fill()
    ctx.restore()


def captions(ctx, t, tim, y=1490, n=4):
    """Phrase-by-phrase captions (v3 format): up to n words at a time, the word being spoken in red."""
    for a, b, s in tim:
        if not (a - 0.05 <= t <= b + 0.25): continue
        words = s.upper().split(); w8 = [len(w) + 2 for w in words]; tot = sum(w8)
        starts = [a + (b - a) * sum(w8[:i]) / tot for i in range(len(words))]
        cur = max([i for i, st in enumerate(starts) if st <= t] or [0])
        c0 = (cur // n) * n; chunk = words[c0:c0 + n]
        ctx.select_font_face(FONT, cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD); size = 78; ctx.set_font_size(size)
        sp = ctx.text_extents("M M").x_advance - 2 * ctx.text_extents("M").x_advance
        while sum(ctx.text_extents(w).x_advance for w in chunk) + sp * (len(chunk) - 1) > 900 and size > 48:
            size -= 3; ctx.set_font_size(size); sp = ctx.text_extents("M M").x_advance - 2 * ctx.text_extents("M").x_advance
        widths = [ctx.text_extents(w).x_advance for w in chunk]; tw = sum(widths) + sp * (len(chunk) - 1)
        bw, bh = tw + 70, size + 50; x0 = W / 2 - bw / 2; y0 = y - bh / 2
        pop = min(1, (t - starts[c0] + 0.05) / 0.08)
        ctx.save(); ctx.translate(W / 2, y); ctx.rotate(-0.015); ctx.scale(0.92 + 0.08 * pop, 0.92 + 0.08 * pop); ctx.translate(-W / 2, -y)
        ctx.rectangle(x0 + 12, y0 + 12, bw, bh); ctx.set_source_rgb(*INK); ctx.fill()
        ctx.rectangle(x0, y0, bw, bh); ctx.set_source_rgb(*CYEL); ctx.fill_preserve(); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
        x = W / 2 - tw / 2
        for i, w in enumerate(chunk):
            ctx.move_to(x, y + size * 0.36); ctx.text_path(w)
            if c0 + i == cur:
                ctx.set_source_rgb(*INK); ctx.set_line_width(10); ctx.stroke_preserve(); ctx.set_source_rgb(*RED)
            else: ctx.set_source_rgb(*INK)
            ctx.fill(); x += widths[i] + sp
        ctx.restore()
        return

# ---- props added 2026-12-16 (CX-012..015)
CARD = (0.80, 0.62, 0.40)


def box(ctx, x, y, s=1.0, label=""):
    """Open cardboard box; y is the bottom edge."""
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-170, -230); ctx.line_to(-230, -300); ctx.line_to(-150, -300); ctx.line_to(-110, -230); ctx.close_path(); stroke_fill(ctx, CARD)
    ctx.move_to(170, -230); ctx.line_to(230, -300); ctx.line_to(150, -300); ctx.line_to(110, -230); ctx.close_path(); stroke_fill(ctx, CARD)
    ctx.rectangle(-170, -230, 340, 230); stroke_fill(ctx, CARD)
    ctx.move_to(-170, -230); ctx.line_to(170, -230); ctx.set_source_rgb(*INK); ctx.set_line_width(LW); ctx.stroke()
    if label: text(ctx, label, 0, -110, 40, INK, outline=0)
    ctx.restore()


def catbed(ctx, x, y, s=1.0, price=""):
    """Fancy round pet bed; y is the bottom edge."""
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ellipse(ctx, 0, -70, 220, 80); stroke_fill(ctx, (0.62, 0.45, 0.80))
    ellipse(ctx, 0, -90, 160, 45); stroke_fill(ctx, (0.95, 0.88, 0.95), 5)
    if price:
        ctx.move_to(180, -110); ctx.line_to(240, -190); ctx.set_source_rgb(*INK); ctx.set_line_width(4); ctx.stroke()
        tag(ctx, price, 250, -215, 36, (1, 1, 1))
    ctx.restore()


def pillow(ctx, x, y, s=1.0, torn=False, t=0.0):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-150, -60); ctx.curve_to(-60, -90, 60, -90, 150, -60); ctx.curve_to(170, 0, 170, 0, 150, 60)
    ctx.curve_to(60, 90, -60, 90, -150, 60); ctx.curve_to(-170, 0, -170, 0, -150, -60); ctx.close_path(); stroke_fill(ctx, (0.98, 0.98, 1.0))
    if torn:
        ctx.move_to(-40, -30); ctx.line_to(-10, 10); ctx.line_to(20, -20); ctx.line_to(50, 25); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()
        rng = np.random.default_rng(7)
        for i in range(14):
            fx = rng.uniform(-320, 320); fy = rng.uniform(-420, -40) + math.sin(t * 2 + i) * 18
            ctx.save(); ctx.translate(fx, fy); ctx.rotate(rng.uniform(-1, 1) + math.sin(t + i) * 0.3)
            ellipse(ctx, 0, 0, 26, 10); stroke_fill(ctx, (1, 1, 1), 4); ctx.restore()
    ctx.restore()


def easel(ctx, x, y, s=1.0, art="dots"):
    """Easel with a canvas; y is the floor. art: blank | dots (soft, Monet-like) | blocks (sharp, Picasso-like) | pigeon."""
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    for dx in (-120, 120):
        ctx.move_to(dx * 0.4, -620); ctx.line_to(dx, 0); ctx.set_source_rgb(0.45, 0.30, 0.18); ctx.set_line_width(16); ctx.stroke()
    ctx.rectangle(-200, -640, 400, 300); stroke_fill(ctx, (1, 1, 1))
    if art == "dots":
        rng = np.random.default_rng(2)
        for i in range(60):
            ctx.arc(rng.uniform(-180, 180), rng.uniform(-620, -360), rng.uniform(10, 22), 0, 2 * math.pi)
            c = [(0.55, 0.75, 0.90), (0.70, 0.85, 0.55), (0.95, 0.80, 0.85), (0.85, 0.80, 0.95)][i % 4]; ctx.set_source_rgb(*c); ctx.fill()
    elif art == "blocks":
        for (a, b, c, d, col) in ((-180, -620, 160, 120, RED), (0, -600, 170, 150, CYEL), (-150, -490, 140, 130, GLOW), (20, -440, 150, 90, ORANGE)):
            ctx.rectangle(a, b, c, d); stroke_fill(ctx, col, 5)
    elif art == "pigeon":
        pigeon(ctx, 0, -500, 0.38)
    ctx.rectangle(-200, -640, 400, 300); ctx.set_source_rgb(*INK); ctx.set_line_width(LW); ctx.stroke()
    ctx.restore()

