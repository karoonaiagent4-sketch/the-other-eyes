"""Procedural sound design: distance, position and mood without dialogue.

Pilot-only synthesis (no third-party audio, so usage rights are clean). In production the
Editing & Sound Agent may swap layers for CC0 library sounds, logging each licence in the
story's usage_rights.
"""
import math, wave
import numpy as np

SR = 48000
rng = np.random.default_rng(11)


def lp(x, n):            # moving-average low-pass
    if n <= 1: return x
    k = np.ones(n) / n
    return np.convolve(x, k, mode="same")


def bp(x, lo_n, hi_n):    # crude band-pass = difference of two low-passes
    return lp(x, hi_n) - lp(x, lo_n)


def env(n, a=0.01, r=0.1):
    e = np.ones(n)
    na, nr = int(a * SR), int(r * SR)
    if na + nr > n:   # short cue (e.g. a 0.5 s thunder): squeeze attack and release to fit instead of crashing
        k = n / (na + nr); na, nr = int(na * k), int(nr * k)
    if na: e[:na] = np.linspace(0, 1, na)
    if nr: e[-nr:] *= np.linspace(1, 0, nr)
    return e


def motor(n, strain=0.0):
    t = np.arange(n) / SR
    f = 118 * (1 - 0.06 * strain * (0.5 + 0.5 * np.sin(t * 2.1)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = 0.5 * np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.12 * np.sin(3 * ph)
    whir = bp(rng.standard_normal(n), 3, 40) * (0.6 + 0.4 * np.sin(2 * np.pi * 31 * t))
    return 0.22 * s + 0.35 * whir


def wind(n, amt=1.0):
    t = np.arange(n) / SR
    w = lp(rng.standard_normal(n), 60) * (0.55 + 0.45 * np.sin(2 * np.pi * 0.17 * t + 1.3)) * 3.0
    return amt * 0.35 * w


def room(n):
    return 0.05 * lp(rng.standard_normal(n), 30)


def mew(dur=0.55):
    n = int(dur * SR); t = np.arange(n) / SR; k = t / dur
    f = 620 + 380 * np.sin(np.pi * k) - 160 * k
    f = f * (1 + 0.02 * np.sin(2 * np.pi * 7 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.12 * np.sin(4 * ph)
    return 0.22 * s * np.sin(np.pi * k) ** 0.7


def purr(n):
    t = np.arange(n) / SR
    am = 0.5 + 0.5 * np.sin(2 * np.pi * 24 * t) ** 2
    breath = 0.6 + 0.4 * np.sin(2 * np.pi * t / 2.6)
    return 0.5 * lp(rng.standard_normal(n), 80) * am * breath * 4 + 0.05 * np.sin(2 * np.pi * 48 * t) * am


def chirp():
    a = np.sin(2 * np.pi * 2100 * np.arange(int(0.09 * SR)) / SR) * env(int(0.09 * SR), 0.005, 0.03)
    b = np.sin(2 * np.pi * 1500 * np.arange(int(0.12 * SR)) / SR) * env(int(0.12 * SR), 0.005, 0.05)
    return 0.16 * np.concatenate([a, np.zeros(int(0.04 * SR)), b])


def tick():
    n = int(0.03 * SR)
    return 0.09 * bp(rng.standard_normal(n), 2, 8) * env(n, 0.001, 0.025)


def drag(dur):
    n = int(dur * SR)
    return 0.35 * bp(rng.standard_normal(n), 4, 25) * env(n, 0.05, 0.2)


def power_down(dur=2.2):
    n = int(dur * SR); t = np.arange(n) / SR
    f = 880 * np.exp(-t * 1.2)
    return 0.12 * np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.01, 0.6)


def place(buf, sig, t0, pan=0.0, gain=1.0):
    i0 = int(t0 * SR)
    if i0 >= buf.shape[0]: return
    sig = sig[: buf.shape[0] - i0] * gain
    l = math.cos((pan + 1) * math.pi / 4); r = math.sin((pan + 1) * math.pi / 4)
    buf[i0:i0 + len(sig), 0] += sig * l
    buf[i0:i0 + len(sig), 1] += sig * r


# ---- generic cue library: every story declares its sounds per shot in "sound_cues"
def rain(dur, amt=1.0):
    n = int(dur * SR); x = bp(rng.standard_normal(n), 2, 18) * 0.25 * amt
    for _ in range(int(dur * 40 * amt)):            # individual drops
        i = rng.integers(0, max(1, n - 800)); x[i:i + 800] += 0.3 * amt * rng.random() * np.exp(-np.arange(800) / 90) * rng.standard_normal(800)
    return x


def drop_tick(dur=0.12):                             # one fat drop hitting glass right next to the POV
    n = int(dur * SR); t = np.arange(n) / SR
    return 0.6 * np.sin(2 * np.pi * 2300 * t) * np.exp(-t * 60) + 0.3 * rng.standard_normal(n) * np.exp(-t * 90)


def toe_peel(dur=0.08):                              # sticky toe pad releasing from glass
    n = int(dur * SR); t = np.arange(n) / SR
    return 0.45 * bp(rng.standard_normal(n), 1, 6) * np.exp(-t * 70) * (1 + np.sin(2 * np.pi * 180 * t))


def flutter(dur=0.8):                                # moth wings tapping glass
    n = int(dur * SR); t = np.arange(n) / SR
    return 0.3 * bp(rng.standard_normal(n), 2, 30) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 38 * t))) * env(n, 0.03, 0.2)


def thunder(dur=3.0):
    n = int(dur * SR); t = np.arange(n) / SR
    return 1.2 * lp(rng.standard_normal(n), 400) * np.exp(-t * 1.4) * env(n, 0.25, 0.8) * 6


def hum(dur=2.0, f=60):                              # appliance hum heard through glass
    n = int(dur * SR); t = np.arange(n) / SR
    return 0.08 * (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t)) * env(n, 0.3, 0.3)


def slip(dur=0.35):                                  # squeak of a foot skidding on wet glass
    n = int(dur * SR); t = np.arange(n) / SR; f = 1500 - 900 * t / dur
    return 0.35 * np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.01, 0.12)


def silence(dur=1.0):
    return np.zeros(int(dur * SR))


CUE_SYNTH = {"rain": rain, "drop_tick": drop_tick, "toe_peel": toe_peel, "flutter": flutter, "thunder": thunder,
             "hum": hum, "slip": slip, "silence": silence, "mew": mew, "chirp": lambda d=0.3: chirp(), "tick": lambda d=0.1: tick(),
             "drag": drag, "power_down": power_down, "motor": lambda d=1.0: motor(int(d * SR)) * env(int(d * SR), 0.1, 0.1),
             "purr": lambda d=1.0: purr(int(d * SR)), "wind": lambda d=1.0: wind(int(d * SR))}
DIST_GAIN = {"close": 1.0, "mid": 0.5, "far": 0.22, "muffled": 0.18}
# The model names sounds freely ("ocean_current", "footstep"); map them onto the synth palette by keyword.
SYNTH_ALIASES = [("rain", "rain"), ("storm", "thunder"), ("thunder", "thunder"), ("drip", "drop_tick"), ("drop", "drop_tick"),
                 ("water", "wind"), ("ocean", "wind"), ("wave", "wind"), ("current", "wind"), ("sea", "wind"), ("river", "wind"),
                 ("wind", "wind"), ("breath", "wind"), ("air", "wind"), ("wing", "flutter"), ("flap", "flutter"), ("flutter", "flutter"),
                 ("buzz", "hum"), ("hum", "hum"), ("engine", "motor"), ("motor", "motor"), ("machine", "motor"), ("fan", "motor"),
                 ("purr", "purr"), ("meow", "mew"), ("mew", "mew"), ("cry", "mew"), ("bird", "chirp"), ("chirp", "chirp"), ("beep", "chirp"),
                 ("click", "tick"), ("tap", "tick"), ("knock", "tick"), ("step", "tick"), ("tick", "tick"), ("clock", "tick"),
                 ("peel", "toe_peel"), ("stick", "toe_peel"), ("slip", "slip"), ("slide", "slip"), ("fall", "slip"),
                 ("drag", "drag"), ("scrape", "drag"), ("rustle", "drag"), ("crawl", "drag"), ("power", "power_down"), ("silence", "silence")]


def resolve_synth(name, src=""):
    """Known synth id, else the first keyword match in the name then the source text, else a soft tick."""
    name = str(name or "").strip().lower()
    if name in CUE_SYNTH:
        return name
    for text in (name, str(src or "").lower()):
        for kw, syn in SYNTH_ALIASES:
            if kw in text:
                return syn
    return "tick"


def _num(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def cue_times(story):
    """Absolute time of every declared cue; key cues are the ones review must hear in the render."""
    out, t0 = [], 0.0
    for sh in story["shots"]:
        for c in sh.get("sound_cues", []):
            out.append({**c, "shot": sh["id"], "abs_t": round(t0 + _num(c.get("t"), 0.0), 3)})
        t0 += sh.get("dur", sh.get("duration", 0))
    return out


def mix(story, out_wav):
    total = sum(s["dur"] for s in story["shots"])
    N = int(total * SR) + SR
    buf = np.zeros((N, 2))
    place(buf, room(N), 0, 0)
    t0 = 0.0
    for sh in story["shots"]:
        d = sh["dur"]; n = int(d * SR); p = sh.get("params", {}); sc = sh["scene"]
        if sc == "floor_pov":
            m = motor(n) * env(n, 0.15, 0.15)
            place(buf, m, t0, 0, 1.0 if p.get("floor") != "carpet" else 0.55)
            place(buf, drag(d * 0.9), t0 + 0.1, 0, 0.6 if p.get("target") == "sofa" else 0.0)
            if p.get("target") == "sock":
                place(buf, drag(0.6), t0 + d * 0.75, 0, 1.0)
                if p.get("floor") == "tile":
                    for k in range(5): place(buf, tick() * 2, t0 + 0.4 + k * 0.62, 0)
        elif sc == "wide_room":
            k_from, k_to = p.get("vac_from", 0.5), p.get("vac_to", 0.5)
            m = motor(n, strain=1.0 if p.get("blink") else 0.0) * 0.45
            # pan the motor across the stereo field following the vacuum
            pans = np.linspace((k_from - 0.5) * 1.6, (k_to - 0.5) * 1.6, n)
            l = np.cos((pans + 1) * np.pi / 4); r = np.sin((pans + 1) * np.pi / 4)
            i0 = int(t0 * SR)
            if sh["id"] != "S04":
                buf[i0:i0 + n, 0] += m * l * env(n, 0.3, 0.3); buf[i0:i0 + n, 1] += m * r * env(n, 0.3, 0.3)
            place(buf, wind(n, 1.6 if sh["id"] == "S04" else 0.8), t0, -0.5)
            for k in range(int(d)): place(buf, tick(), t0 + k + 0.5, 0.6)
            if p.get("blink"):
                for k in range(int(d // 2)): place(buf, chirp(), t0 + 0.3 + 2 * k, (k_from - 0.5) * 1.6)
        elif sc == "under_sofa":
            if p.get("socks", 0) == 0:
                m = motor(int(3.2 * SR)) * env(int(3.2 * SR), 0.05, 1.2)
                place(buf, m, t0, 0, 0.8)
                place(buf, mew(), t0 + 4.8, 0.1, 1.0)
                place(buf, mew(0.42), t0 + 6.9, 0.1, 0.8)
                place(buf, wind(n, 0.4), t0, -0.6)
            else:
                place(buf, purr(n) * env(n, 0.8, 0.8), t0, 0.05, 0.9)
                for k in range(4): place(buf, drag(0.35), t0 + 0.6 + k * 1.9, 0, 0.5)
        elif sc == "nest_reveal":
            place(buf, purr(n) * env(n, 0.6, 1.0), t0, -0.1, 0.8)
            place(buf, power_down(), t0 + p.get("fade_at", 8), 0.5, 1.0)
            for k in range(int(d)): place(buf, tick(), t0 + k + 0.5, 0.6, 0.8)
        elif sc == "title" and not sh.get("sound_cues"):
            place(buf, purr(int(3 * SR)) * env(int(3 * SR), 0.4, 1.5), t0 + 0.5, 0, 0.6)
        for c in sh.get("sound_cues", []):
            c["synth"] = resolve_synth(c.get("synth"), c.get("src"))   # written back so review checks the sound actually used
            sig = CUE_SYNTH[c["synth"]](max(0.05, min(_num(c.get("dur"), 0.5), d)))
            if c.get("dist") == "muffled":
                sig = lp(sig, 40)
            place(buf, sig, t0 + min(max(_num(c.get("t"), 0.0), 0.0), d), max(-1.0, min(1.0, _num(c.get("pan"), 0.0))),
                  DIST_GAIN.get(c.get("dist", "mid"), 0.5) * _num(c.get("gain"), 1.0))
        t0 += d
    buf = buf[: int(total * SR)]
    buf /= max(1e-6, np.abs(buf).max()) / 0.8
    pcm = (buf * 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    return out_wav
