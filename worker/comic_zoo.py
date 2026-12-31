"""More animal narrators for the comic format (owner, 2026-12-17: "at least 15-20 species, rotating").
Same rules as cat() and dog() in comic_art.py: drawn in code, sitting, head centre near y-90 and feet near y+250 at s=1,
and every function takes blink / look / tail / smug and ignores keywords it does not use."""
import math
import cairo
from comic_art import INK, CYEL, RED, ORANGE, GLOW, ellipse, rrect, stroke_fill

WHITE = (1, 1, 1); PINK = (0.97, 0.70, 0.75); BEAK = (0.98, 0.70, 0.18); GREY = (0.60, 0.62, 0.66)


def _eye(ctx, x, y, r, look=(0, 0), blink=False, smug=False, iris=None, lid=None, pupil="round"):
    if blink:
        ctx.move_to(x - r, y); ctx.curve_to(x - r * 0.4, y + r * 0.6, x + r * 0.4, y + r * 0.6, x + r, y)
        ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke(); return
    ellipse(ctx, x, y, r, r * 1.08); stroke_fill(ctx, WHITE, 5)
    lx, ly = (look if isinstance(look, (tuple, list)) else (0, 0))
    px, py = x + lx * r * 0.35, y + ly * r * 0.35
    if iris: ellipse(ctx, px, py, r * 0.62, r * 0.62); ctx.set_source_rgb(*iris); ctx.fill()
    if pupil == "bar": rrect(ctx, px - r * 0.45, py - r * 0.13, r * 0.9, r * 0.26, r * 0.1)
    else: ellipse(ctx, px, py, r * 0.36, r * 0.36)
    ctx.set_source_rgb(*INK); ctx.fill()
    ellipse(ctx, px + r * 0.15, py - r * 0.18, r * 0.12, r * 0.12); ctx.set_source_rgb(*WHITE); ctx.fill()
    if smug and lid:
        ctx.save(); ellipse(ctx, x, y, r, r * 1.08); ctx.clip()
        ctx.rectangle(x - r - 4, y - r * 1.2, 2 * r + 8, r * 1.15); ctx.set_source_rgb(*lid); ctx.fill(); ctx.restore()
        ctx.move_to(x - r, y - r * 0.05); ctx.line_to(x + r, y - r * 0.05); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()


def _eyes(ctx, y, dx, r, look, blink, smug, lid, **k):
    for sx in (-1, 1): _eye(ctx, sx * dx, y, r, look, blink, smug, lid=lid, **k)


def _sw(tail):   # a gentle swing in -1..1 whether the engine passes a sine or a growing angle
    return math.sin(tail)


def _feet(ctx, col, y=245, dx=55, w=55):
    for sx in (-1, 1): ellipse(ctx, sx * dx, y, w, 22); stroke_fill(ctx, col, 5)


def _beak_down(ctx, y, w=34, h=44, col=BEAK):
    ctx.move_to(-w, y); ctx.line_to(w, y); ctx.line_to(0, y + h); ctx.close_path(); stroke_fill(ctx, col, 5)


def _start(ctx, x, y, s): ctx.save(); ctx.translate(x, y); ctx.scale(s, s)


# ------------------------------------------------------------------ birds
def owl(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    B = (0.55, 0.40, 0.28); L = (0.86, 0.76, 0.60); _start(ctx, x, y, s)
    w = _sw(tail) * 0.15
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 140, 60); ctx.rotate(sx * (0.15 + w)); ellipse(ctx, 0, 40, 55, 130); stroke_fill(ctx, (0.45, 0.32, 0.22)); ctx.restore()
    ellipse(ctx, 0, 40, 160, 215); stroke_fill(ctx, B)
    for sx in (-1, 1):
        ctx.move_to(sx * 70, -190); ctx.line_to(sx * 135, -265); ctx.line_to(sx * 140, -150); ctx.close_path(); stroke_fill(ctx, B)
    ellipse(ctx, 0, 120, 105, 115); stroke_fill(ctx, L, 5)
    for i in range(3):
        for sx in (-1, 0, 1):
            ctx.move_to(sx * 50 - 14, 70 + i * 50); ctx.curve_to(sx * 50 - 5, 85 + i * 50, sx * 50 + 5, 85 + i * 50, sx * 50 + 14, 70 + i * 50)
            ctx.set_source_rgb(*B); ctx.set_line_width(5); ctx.stroke()
    for sx in (-1, 1): ellipse(ctx, sx * 62, -90, 68, 68); stroke_fill(ctx, L, 5)
    _eyes(ctx, -90, 62, 44, look, blink, smug, L, iris=CYEL)
    ctx.move_to(-18, -45); ctx.line_to(18, -45); ctx.line_to(0, -5); ctx.close_path(); stroke_fill(ctx, BEAK, 5)
    _feet(ctx, BEAK, 255, 50, 40)
    ctx.restore()


def parrot(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    G = (0.25, 0.72, 0.35); D = (0.15, 0.52, 0.25); _start(ctx, x, y, s)
    sw = _sw(tail) * 12
    for i, col in enumerate((RED, (0.20, 0.45, 0.85), CYEL)):
        ctx.move_to(-30 + i * 30, 180); ctx.line_to(-55 + i * 30 + sw, 330); ctx.line_to(-5 + i * 30 + sw, 330); ctx.close_path(); stroke_fill(ctx, col, 5)
    ellipse(ctx, 0, 70, 125, 175); stroke_fill(ctx, G)
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 105, 80); ctx.rotate(sx * 0.12); ellipse(ctx, 0, 20, 50, 130); stroke_fill(ctx, D); ctx.restore()
    ellipse(ctx, 0, -110, 110, 105); stroke_fill(ctx, G)
    for sx in (-1, 1): ellipse(ctx, sx * 50, -120, 42, 40); stroke_fill(ctx, WHITE, 5)
    _eyes(ctx, -120, 50, 28, look, blink, smug, G)
    ctx.move_to(-32, -80); ctx.curve_to(-30, -120, 40, -125, 42, -75); ctx.curve_to(40, -30, 10, -10, 0, -20); ctx.curve_to(10, -50, -10, -60, -32, -80)
    stroke_fill(ctx, (0.98, 0.80, 0.30), 5)
    _feet(ctx, GREY, 245, 45, 35)
    ctx.restore()


def penguin(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    K = (0.15, 0.17, 0.22); _start(ctx, x, y, s)
    f = _sw(tail) * 0.25
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 135, 20); ctx.rotate(sx * (0.35 + f)); ellipse(ctx, 0, 70, 38, 120); stroke_fill(ctx, K); ctx.restore()
    ellipse(ctx, 0, 20, 150, 235); stroke_fill(ctx, K)
    ellipse(ctx, 0, 70, 110, 175); stroke_fill(ctx, WHITE, 5)
    for sx in (-1, 1): ellipse(ctx, sx * 48, -110, 45, 42); stroke_fill(ctx, WHITE, 0.01)
    _eyes(ctx, -110, 48, 28, look, blink, smug, K)
    ctx.move_to(-28, -70); ctx.line_to(28, -70); ctx.line_to(0, -30); ctx.close_path(); stroke_fill(ctx, BEAK, 5)
    _feet(ctx, BEAK, 255, 55, 50)
    ctx.restore()


def chicken(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    C = (0.98, 0.96, 0.92); _start(ctx, x, y, s)
    sw = _sw(tail) * 0.12
    ctx.save(); ctx.translate(110, 40); ctx.rotate(sw)
    for i in range(3):
        ellipse(ctx, 40 + i * 10, -40 + i * 30, 40, 75); stroke_fill(ctx, C, 5)
    ctx.restore()
    for sx in (-1, 1): ctx.move_to(sx * 35, 200); ctx.line_to(sx * 40, 250); ctx.set_source_rgb(*BEAK); ctx.set_line_width(14); ctx.stroke()
    _feet(ctx, BEAK, 255, 45, 38)
    ellipse(ctx, 0, 80, 140, 135); stroke_fill(ctx, C)
    ellipse(ctx, 0, -95, 95, 100); stroke_fill(ctx, C)
    for i in range(3): ellipse(ctx, -35 + i * 35, -195 + (i % 2) * -12, 28, 36); stroke_fill(ctx, RED, 5)
    ellipse(ctx, -60, 90, 55, 85); stroke_fill(ctx, (0.92, 0.90, 0.84), 5)
    _eyes(ctx, -105, 40, 24, look, blink, smug, C)
    _beak_down(ctx, -75, 26, 36)
    ellipse(ctx, 0, -25, 16, 26); stroke_fill(ctx, RED, 5)
    ctx.restore()


def crow(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    K = (0.18, 0.19, 0.24); D = (0.10, 0.11, 0.15); _start(ctx, x, y, s)
    ctx.move_to(-40, 170); ctx.line_to(-70, 290); ctx.line_to(70, 290); ctx.line_to(40, 170); ctx.close_path(); stroke_fill(ctx, D)
    for sx in (-1, 1): ctx.move_to(sx * 35, 210); ctx.line_to(sx * 40, 250); ctx.set_source_rgb(*INK); ctx.set_line_width(12); ctx.stroke()
    ellipse(ctx, 0, 60, 125, 165); stroke_fill(ctx, K)
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 100, 60); ctx.rotate(sx * 0.1); ellipse(ctx, 0, 20, 50, 135); stroke_fill(ctx, D); ctx.restore()
    ellipse(ctx, 0, -110, 100, 98); stroke_fill(ctx, K)
    _eyes(ctx, -125, 45, 24, look, blink, smug, K)
    ctx.move_to(-30, -90); ctx.line_to(30, -90); ctx.curve_to(20, -60, 5, -30, 0, -10); ctx.curve_to(-5, -30, -20, -60, -30, -90); stroke_fill(ctx, (0.35, 0.36, 0.40), 5)
    ctx.restore()


def duck(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    C = (0.99, 0.98, 0.95); _start(ctx, x, y, s)
    _feet(ctx, BEAK, 255, 55, 55)
    ctx.move_to(100, 60); ctx.line_to(200 + _sw(tail) * 15, -10); ctx.line_to(150, 120); ctx.close_path(); stroke_fill(ctx, C)
    ellipse(ctx, 0, 110, 165, 135); stroke_fill(ctx, C)
    ellipse(ctx, 0, -95, 95, 95); stroke_fill(ctx, C)
    ellipse(ctx, 40, 110, 70, 50); stroke_fill(ctx, (0.92, 0.92, 0.88), 5)
    _eyes(ctx, -115, 38, 22, look, blink, smug, C)
    ctx.move_to(-55, -70); ctx.curve_to(-60, -30, 60, -30, 55, -70); ctx.curve_to(30, -85, -30, -85, -55, -70); stroke_fill(ctx, BEAK, 5)
    ctx.restore()


def seagull(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    C = (0.99, 0.99, 0.99); G = (0.62, 0.66, 0.72); _start(ctx, x, y, s)
    for sx in (-1, 1): ctx.move_to(sx * 35, 200); ctx.line_to(sx * 40, 250); ctx.set_source_rgb(*BEAK); ctx.set_line_width(12); ctx.stroke()
    _feet(ctx, BEAK, 255, 45, 38)
    ellipse(ctx, 0, 70, 125, 160); stroke_fill(ctx, C)
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 105, 60 - _sw(tail) * 6); ctx.rotate(sx * 0.12); ellipse(ctx, 0, 30, 55, 140); stroke_fill(ctx, G)
        ctx.move_to(-40, 130); ctx.line_to(40, 130); ctx.line_to(0, 190); ctx.close_path(); stroke_fill(ctx, INK, 4); ctx.restore()
    ellipse(ctx, 0, -105, 95, 92); stroke_fill(ctx, C)
    _eyes(ctx, -120, 42, 20, look, blink, smug, C, iris=CYEL)
    ctx.move_to(-30, -85); ctx.line_to(30, -85); ctx.line_to(14, -20); ctx.line_to(-6, -30); ctx.close_path(); stroke_fill(ctx, CYEL, 5)
    ellipse(ctx, 10, -40, 9, 9); ctx.set_source_rgb(*RED); ctx.fill()
    ctx.restore()


# ------------------------------------------------------------------ small mammals
def hamster(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, cheeks=False, **_):
    G = (0.93, 0.68, 0.38); C = (0.99, 0.94, 0.85); _start(ctx, x, y, s)
    for sx in (-1, 1): ellipse(ctx, sx * 95, -130, 42, 42); stroke_fill(ctx, G); ellipse(ctx, sx * 95, -130, 22, 22); stroke_fill(ctx, PINK, 4)
    ellipse(ctx, 0, 60, 175, 195); stroke_fill(ctx, G)
    ellipse(ctx, 0, 120, 120, 125); stroke_fill(ctx, C, 5)
    cr = 72 if cheeks else 52
    for sx in (-1, 1): ellipse(ctx, sx * 100, -10, cr, cr * 0.85); stroke_fill(ctx, C, 5)
    _eyes(ctx, -70, 55, 24, look, blink, smug, G)
    ellipse(ctx, 0, -25, 14, 10); stroke_fill(ctx, PINK, 4)
    for sx in (-1, 1): ellipse(ctx, sx * 45, 70, 26, 20); stroke_fill(ctx, PINK, 4)
    _feet(ctx, PINK, 245, 60, 34)
    ctx.restore()


def rabbit(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    R = (0.86, 0.86, 0.88); C = (0.99, 0.99, 0.99); _start(ctx, x, y, s)
    e = _sw(tail) * 0.08
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 45, -170); ctx.rotate(sx * (0.12 + e)); ellipse(ctx, 0, -120, 40, 130); stroke_fill(ctx, R)
        ellipse(ctx, 0, -115, 20, 100); stroke_fill(ctx, PINK, 4); ctx.restore()
    ellipse(ctx, 0, 110, 140, 150); stroke_fill(ctx, R)
    ellipse(ctx, 0, 140, 85, 100); stroke_fill(ctx, C, 5)
    ellipse(ctx, 0, -80, 110, 100); stroke_fill(ctx, R)
    _eyes(ctx, -95, 45, 26, look, blink, smug, R)
    ctx.move_to(-12, -55); ctx.line_to(12, -55); ctx.line_to(0, -42); ctx.close_path(); stroke_fill(ctx, PINK, 4)
    rrect(ctx, -14, -38, 28, 26, 5); stroke_fill(ctx, WHITE, 4)
    _feet(ctx, R, 250, 60, 50)
    ctx.restore()


def squirrel(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, nut=False, **_):
    O = (0.80, 0.45, 0.22); C = (0.99, 0.90, 0.78); _start(ctx, x, y, s)
    sw = _sw(tail) * 0.1
    ctx.save(); ctx.translate(90, 200); ctx.rotate(sw)
    ctx.move_to(-10, 10); ctx.curve_to(280, -20, 300, -380, 40, -420); ctx.curve_to(-40, -400, 0, -330, 60, -330); ctx.curve_to(170, -250, 120, -110, -10, -70); ctx.close_path(); stroke_fill(ctx, O)
    ctx.move_to(40, -360); ctx.curve_to(160, -330, 190, -180, 110, -80); ctx.set_source_rgb(0.68, 0.36, 0.16); ctx.set_line_width(6); ctx.stroke()
    ctx.restore()
    ellipse(ctx, 0, 110, 120, 150); stroke_fill(ctx, O)
    ellipse(ctx, 0, 130, 75, 105); stroke_fill(ctx, C, 5)
    for sx in (-1, 1): ellipse(ctx, sx * 62, -158, 24, 34); stroke_fill(ctx, O)
    ellipse(ctx, 0, -80, 100, 92); stroke_fill(ctx, O)
    ellipse(ctx, 0, -40, 60, 45); stroke_fill(ctx, C, 5)
    _eyes(ctx, -100, 42, 24, look, blink, smug, O)
    ellipse(ctx, 0, -55, 12, 9); ctx.set_source_rgb(*INK); ctx.fill()
    if nut:
        ellipse(ctx, 0, 40, 34, 40); stroke_fill(ctx, (0.60, 0.40, 0.20), 5); ellipse(ctx, 0, 12, 38, 16); stroke_fill(ctx, (0.45, 0.28, 0.14), 5)
    _feet(ctx, O, 250, 50, 45)
    ctx.restore()


# ------------------------------------------------------------------ farm (head-and-shoulders portraits)
def _bust(ctx, col):
    ctx.move_to(-190, 260); ctx.curve_to(-180, 120, -110, 70, 0, 70); ctx.curve_to(110, 70, 180, 120, 190, 260); ctx.close_path(); stroke_fill(ctx, col)


def cow(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, chew=0.0, **_):
    _start(ctx, x, y, s); _bust(ctx, WHITE)
    ellipse(ctx, -90, 180, 50, 40); ctx.set_source_rgb(*INK); ctx.fill()
    e = _sw(tail) * 0.1
    for sx in (-1, 1):
        ctx.save(); ctx.translate(sx * 120, -110); ctx.rotate(sx * (0.3 + e)); ellipse(ctx, sx * 45, 0, 60, 26); stroke_fill(ctx, WHITE); ctx.restore()
        ctx.move_to(sx * 60, -180); ctx.curve_to(sx * 80, -230, sx * 110, -235, sx * 120, -215); ctx.curve_to(sx * 100, -200, sx * 85, -185, sx * 85, -165); stroke_fill(ctx, (0.96, 0.90, 0.75), 5)
    ellipse(ctx, 0, -70, 125, 145); stroke_fill(ctx, WHITE)
    ctx.save(); ellipse(ctx, 0, -70, 125, 145); ctx.clip(); ellipse(ctx, 70, -150, 70, 60); ctx.set_source_rgb(*INK); ctx.fill(); ctx.restore()
    _eyes(ctx, -100, 55, 26, look, blink, smug, WHITE)
    m = math.sin(chew) * 6
    ellipse(ctx, 0, 15 + m * 0.3, 95, 58); stroke_fill(ctx, PINK)
    for sx in (-1, 1): ellipse(ctx, sx * 35, 10, 12, 16); ctx.set_source_rgb(*INK); ctx.fill()
    ctx.move_to(-30, 50 + m); ctx.curve_to(-10, 60 + m, 10, 60 + m, 30, 50 + m); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    ctx.restore()


def goat(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, chew=0.0, **_):
    T = (0.95, 0.93, 0.88); _start(ctx, x, y, s); _bust(ctx, T)
    for sx in (-1, 1):
        ctx.move_to(sx * 40, -170); ctx.curve_to(sx * 60, -270, sx * 150, -270, sx * 160, -190); ctx.curve_to(sx * 130, -230, sx * 90, -220, sx * 75, -160); stroke_fill(ctx, GREY, 5)
        ctx.save(); ctx.translate(sx * 115, -100); ctx.rotate(sx * (0.6 + _sw(tail) * 0.1)); ellipse(ctx, sx * 40, 0, 55, 22); stroke_fill(ctx, T); ctx.restore()
    ctx.move_to(-95, -150); ctx.curve_to(-110, -40, -70, 60, 0, 70); ctx.curve_to(70, 60, 110, -40, 95, -150); ctx.curve_to(60, -210, -60, -210, -95, -150); stroke_fill(ctx, T)
    _eyes(ctx, -95, 52, 26, look, blink, smug, T, iris=CYEL, pupil="bar")
    m = math.sin(chew) * 5
    ctx.move_to(-20, 45 + m); ctx.curve_to(-10, 55 + m, 10, 55 + m, 20, 45 + m); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    for sx in (-1, 1): ellipse(ctx, sx * 22, 15, 9, 12); ctx.set_source_rgb(*INK); ctx.fill()
    ctx.move_to(-25, 70); ctx.line_to(25, 70); ctx.line_to(0, 150 + m); ctx.close_path(); stroke_fill(ctx, (0.85, 0.82, 0.76), 5)
    ctx.restore()


def horse(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    H = (0.62, 0.40, 0.24); M = (0.25, 0.16, 0.10); _start(ctx, x, y, s); _bust(ctx, H)
    for sx in (-1, 1):
        ctx.move_to(sx * 50, -190); ctx.line_to(sx * 80, -280); ctx.line_to(sx * 100, -175); ctx.close_path(); stroke_fill(ctx, H)
    ctx.move_to(-85, -160); ctx.curve_to(-100, -40, -80, 60, 0, 80); ctx.curve_to(80, 60, 100, -40, 85, -160); ctx.curve_to(50, -220, -50, -220, -85, -160); stroke_fill(ctx, H)
    sw = _sw(tail) * 10
    ctx.move_to(-60, -200); ctx.curve_to(-20 + sw, -260, 40 + sw, -250, 60, -195); ctx.curve_to(20, -215, -20, -170, -60, -200); stroke_fill(ctx, M, 5)
    ctx.move_to(-14, -170); ctx.line_to(14, -170); ctx.line_to(22, 20); ctx.line_to(-22, 20); ctx.close_path(); stroke_fill(ctx, WHITE, 4)
    _eyes(ctx, -110, 58, 24, look, blink, smug, H)
    ellipse(ctx, 0, 40, 70, 45); stroke_fill(ctx, (0.50, 0.32, 0.20))
    for sx in (-1, 1): ellipse(ctx, sx * 28, 38, 10, 14); ctx.set_source_rgb(*INK); ctx.fill()
    ctx.restore()


# ------------------------------------------------------------------ water and others
def goldfish(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, bob=0.0, **_):
    """A goldfish in its round bowl (the bowl is part of the character)."""
    _start(ctx, x, y, s)
    ellipse(ctx, 0, 30, 230, 220); stroke_fill(ctx, (0.85, 0.95, 1.0))
    ctx.save(); ellipse(ctx, 0, 30, 230, 220); ctx.clip()
    ctx.rectangle(-240, -70, 480, 340); ctx.set_source_rgba(0.45, 0.75, 0.95, 0.55); ctx.fill()
    fy = 60 + bob * 20; sw = _sw(tail) * 0.35
    ctx.save(); ctx.translate(70, fy); ctx.rotate(sw)
    ctx.move_to(0, 0); ctx.line_to(90, -60); ctx.line_to(70, 0); ctx.line_to(90, 60); ctx.close_path(); stroke_fill(ctx, ORANGE, 5); ctx.restore()
    ellipse(ctx, -10, fy, 100, 70); stroke_fill(ctx, ORANGE)
    ctx.move_to(-20, fy - 65); ctx.curve_to(10, fy - 110, 50, fy - 90, 50, fy - 55); stroke_fill(ctx, (0.98, 0.75, 0.35), 5)
    _eye(ctx, -55, fy - 12, 22, look, blink, smug, lid=ORANGE)
    ctx.move_to(-100, fy + 18); ctx.curve_to(-92, fy + 28, -80, fy + 28, -75, fy + 18); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    for i in range(3):
        ellipse(ctx, -120 + i * 12, fy - 60 - i * 45 - (bob * 10), 9 + i * 3, 9 + i * 3); ctx.set_source_rgb(*WHITE); ctx.set_line_width(4); ctx.stroke()
    ctx.restore()
    ellipse(ctx, 0, 30, 230, 220); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    ellipse(ctx, 0, -175, 130, 22); stroke_fill(ctx, (0.92, 0.98, 1.0), 6)
    ctx.restore()


def tortoise(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    G = (0.42, 0.62, 0.32); S = (0.58, 0.72, 0.40); K = (0.75, 0.80, 0.55); _start(ctx, x, y, s)
    for lx in (-130, -40, 60, 140):
        rrect(ctx, lx - 30, 160, 60, 90, 25); stroke_fill(ctx, K)
    n = _sw(tail) * 8
    ctx.move_to(150, 120); ctx.curve_to(210, 60, 220, -30, 250, -40); ctx.line_to(300, 30); ctx.curve_to(260, 60, 240, 130, 200, 170); ctx.close_path(); stroke_fill(ctx, K)
    ellipse(ctx, 270 + n, -40, 70, 58); stroke_fill(ctx, K)
    _eye(ctx, 290 + n, -60, 20, look, blink, smug, lid=K)
    ctx.move_to(300 + n, -15); ctx.curve_to(315 + n, -5, 330 + n, -10, 335 + n, -25); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    ctx.move_to(-230, 180); ctx.curve_to(-230, -150, 230, -150, 230, 180); ctx.close_path(); stroke_fill(ctx, G)
    for (hx, hy) in ((-110, 80), (0, 40), (110, 80), (-60, -30), (60, -30)):
        ctx.move_to(hx - 45, hy); ctx.line_to(hx - 22, hy - 40); ctx.line_to(hx + 22, hy - 40); ctx.line_to(hx + 45, hy); ctx.line_to(hx + 22, hy + 40); ctx.line_to(hx - 22, hy + 40); ctx.close_path(); stroke_fill(ctx, S, 5)
    rrect(ctx, -240, 165, 480, 30, 14); stroke_fill(ctx, (0.35, 0.50, 0.26), 5)
    ctx.restore()


def octopus(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    P = (0.80, 0.45, 0.75); D = (0.68, 0.33, 0.62); _start(ctx, x, y, s)
    ph = tail if isinstance(tail, (int, float)) else 0
    for i in range(6):
        bx = -125 + i * 50; d = (i - 2.5) * 40
        ctx.move_to(bx - 22, 60)
        for k in range(1, 6):
            yy = 60 + k * 40; xx = bx + d * k / 5 + math.sin(ph + i + k * 0.9) * 18
            ctx.line_to(xx - 22 + k * 3, yy)
        for k in range(5, 0, -1):
            yy = 60 + k * 40; xx = bx + d * k / 5 + math.sin(ph + i + k * 0.9) * 18
            ctx.line_to(xx + 22 - k * 3, yy)
        ctx.line_to(bx + 22, 60); ctx.close_path(); stroke_fill(ctx, D)
    ellipse(ctx, 0, -60, 150, 170); stroke_fill(ctx, P)
    for sx in (-1, 1): ellipse(ctx, sx * 70, -10, 22, 14); ctx.set_source_rgba(1, 0.6, 0.7, 0.8); ctx.fill()
    _eyes(ctx, -70, 55, 34, look, blink, smug, P, pupil="bar")
    ctx.move_to(-25, 10); ctx.curve_to(-10, 25, 10, 25, 25, 10); ctx.set_source_rgb(*INK); ctx.set_line_width(5); ctx.stroke()
    ctx.restore()


def frog(ctx, x, y, s=1.0, blink=False, look=(0, 0), tail=0.0, smug=False, **_):
    G = (0.55, 0.80, 0.30); D = (0.38, 0.62, 0.20); _start(ctx, x, y, s)
    for sx in (-1, 1):
        ctx.move_to(sx * 70, 170); ctx.line_to(sx * 140, 240); ctx.set_source_rgb(*INK); ctx.set_line_width(30); ctx.stroke()
        ctx.move_to(sx * 70, 170); ctx.line_to(sx * 140, 240); ctx.set_source_rgb(*G); ctx.set_line_width(18); ctx.stroke()
        for k in (-1, 0, 1): ellipse(ctx, sx * 140 + k * 22, 250, 13, 13); stroke_fill(ctx, G, 4)
    ellipse(ctx, 0, 120, 120, 120); stroke_fill(ctx, G)
    ellipse(ctx, 0, 140, 75, 80); stroke_fill(ctx, (0.85, 0.95, 0.65), 5)
    ellipse(ctx, 0, -70, 150, 105); stroke_fill(ctx, G)
    for (sx, sy) in ((-90, -40), (95, -20), (-40, -120)): ellipse(ctx, sx, sy, 12, 12); ctx.set_source_rgb(*D); ctx.fill()
    for sx in (-1, 1): ellipse(ctx, sx * 85, -125, 52, 52); stroke_fill(ctx, G)
    for sx in (-1, 1): _eye(ctx, sx * 85, -125, 40, look, blink, smug, iris=(0.98, 0.70, 0.20), lid=G, pupil="bar")
    m = _sw(tail) * 4
    ctx.move_to(-80, -30); ctx.curve_to(-30, 10 + m, 30, 10 + m, 80, -30); ctx.set_source_rgb(*INK); ctx.set_line_width(6); ctx.stroke()
    ctx.restore()


ZOO = {"owl": owl, "parrot": parrot, "penguin": penguin, "chicken": chicken, "crow": crow, "duck": duck, "seagull": seagull,
       "hamster": hamster, "rabbit": rabbit, "squirrel": squirrel, "cow": cow, "goat": goat, "horse": horse,
       "goldfish": goldfish, "tortoise": tortoise, "octopus": octopus, "frog": frog}


# ------------------------------------------------------------------ props and backgrounds for the new cast
def jar(ctx, x, y, s=1.0, label="", open=False):
    """Glass jar; y is the bottom edge."""
    _start(ctx, x, y, s)
    rrect(ctx, -90, -230, 180, 230, 30); ctx.set_source_rgba(0.85, 0.95, 1.0, 0.8); ctx.fill_preserve(); ctx.set_source_rgb(*INK); ctx.set_line_width(7); ctx.stroke()
    if label:
        rrect(ctx, -70, -150, 140, 60, 8); stroke_fill(ctx, CYEL, 5)
        from comic_art import text
        text(ctx, label, 0, -120, 30, INK, outline=0)
    if open:
        ctx.save(); ctx.translate(120, -300); ctx.rotate(0.6); rrect(ctx, -80, -20, 160, 40, 10); stroke_fill(ctx, RED, 5); ctx.restore()
    else:
        rrect(ctx, -80, -260, 160, 40, 10); stroke_fill(ctx, RED, 5)
    ctx.restore()


def aquarium(ctx):
    from comic_art import W, H
    g = cairo.LinearGradient(0, 0, 0, H); g.add_color_stop_rgb(0, 0.55, 0.85, 0.95); g.add_color_stop_rgb(1, 0.20, 0.50, 0.75)
    ctx.set_source(g); ctx.paint()
    for i in range(7):
        x0 = 120 + i * 150; ctx.move_to(x0, 1560)
        ctx.curve_to(x0 - 40, 1400, x0 + 40, 1300, x0 - 10, 1150 - (i % 3) * 80)
        ctx.set_source_rgb(0.25, 0.60, 0.35); ctx.set_line_width(22); ctx.stroke()
    ctx.rectangle(0, 1520, W, H - 1520); ctx.set_source_rgb(0.93, 0.85, 0.65); ctx.fill()
    for (bx, by, r) in ((180, 700, 18), (210, 620, 12), (870, 900, 16), (900, 820, 10), (520, 500, 14)):
        ctx.arc(bx, by, r, 0, 2 * math.pi); ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(5); ctx.stroke()


def snow(ctx):
    """Winter street: the usual street with snow on the ground and an icy path."""
    from comic_art import W, H, street
    street(ctx)
    ctx.rectangle(0, 1380, W, H - 1380); ctx.set_source_rgb(0.97, 0.98, 1.0); ctx.fill()
    ctx.move_to(0, 1520); ctx.line_to(W, 1480); ctx.line_to(W, 1640); ctx.line_to(0, 1680); ctx.close_path(); ctx.set_source_rgb(0.75, 0.90, 0.98); ctx.fill()
    for i in range(40):
        ctx.arc((i * 137) % W, (i * 263) % 1300 + 100, 7, 0, 2 * math.pi); ctx.set_source_rgb(1, 1, 1); ctx.fill()


PROPS = {"jar": jar}
BACKGROUNDS = {"aquarium": aquarium, "snow": snow}


def chips(ctx, x, y, s=1.0):
    _start(ctx, x, y, s)
    for i in range(7):
        rrect(ctx, -70 + i * 20, -150 - (i % 3) * 25, 18, 110, 5); stroke_fill(ctx, CYEL, 4)
    ctx.move_to(-90, -80); ctx.line_to(90, -80); ctx.line_to(55, 80); ctx.line_to(-55, 80); ctx.close_path(); stroke_fill(ctx, RED)
    ctx.restore()


def carrot(ctx, x, y, s=1.0):
    _start(ctx, x, y, s)
    for a in (-0.4, 0, 0.4):
        ctx.save(); ctx.translate(0, -110); ctx.rotate(a); ellipse(ctx, 0, -40, 16, 45); stroke_fill(ctx, (0.35, 0.70, 0.30), 4); ctx.restore()
    ctx.move_to(-40, -110); ctx.curve_to(-35, -40, -10, 60, 0, 120); ctx.curve_to(10, 60, 35, -40, 40, -110); ctx.close_path(); stroke_fill(ctx, ORANGE)
    ctx.restore()


def beach(ctx):
    from comic_art import W, H
    ctx.set_source_rgb(0.70, 0.86, 0.95); ctx.paint()
    ctx.rectangle(0, 1050, W, 250); ctx.set_source_rgb(0.25, 0.55, 0.80); ctx.fill()
    for i in range(6):
        ctx.move_to(i * 200 + 20, 1120 + (i % 2) * 60); ctx.curve_to(i * 200 + 60, 1100 + (i % 2) * 60, i * 200 + 100, 1100 + (i % 2) * 60, i * 200 + 140, 1120 + (i % 2) * 60)
        ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(6); ctx.stroke()
    ctx.rectangle(0, 1300, W, H - 1300); ctx.set_source_rgb(0.96, 0.88, 0.66); ctx.fill()
    ctx.arc(860, 300, 90, 0, 2 * math.pi); ctx.set_source_rgb(1.0, 0.85, 0.3); ctx.fill()


PROPS.update({"chips": chips, "carrot": carrot})
BACKGROUNDS["beach"] = beach


def pebble(ctx, x, y, s=1.0):
    _start(ctx, x, y, s); ellipse(ctx, 0, 0, 60, 42); stroke_fill(ctx, (0.70, 0.72, 0.76), 6)
    ellipse(ctx, -18, -14, 16, 8); ctx.set_source_rgb(1, 1, 1); ctx.fill(); ctx.restore()


PROPS["pebble"] = pebble
