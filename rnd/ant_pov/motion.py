"""Real per-pixel motion for the ant POV stills (v2): depth parallax + wind in the grass + pollen.

- depth_for(still): Depth Anything V2 Small (ONNX, Apache-2.0, ~100 MB, CPU) -> relative near/far map.
  Cached as a 16-bit PNG next to the still. Falls back to a vertical gradient if the model can't load
  (logged as DEPTH_FALLBACK so it never passes silently).
- Warper.frame(): one cv2.remap per frame. The camera window (zoom/pan/roll) is the same affine as v1;
  on top of it near pixels move more than far ones (parallax), green pixels sway with a wind field
  whose strength follows the same gust envelope as the wind sound, and a tiny handheld drift.
"""
import math, os, urllib.request
import numpy as np
import cv2
from PIL import Image

MODEL_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MODEL_PATH = os.environ.get("DEPTH_MODEL", os.path.expanduser("~/.cache/toe/depth_anything_v2_small.onnx"))
_SESS = None
LOG = []


def _session():
    global _SESS
    if _SESS is None:
        import onnxruntime as ort
        if not os.path.exists(MODEL_PATH):
            os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
            urllib.request.urlretrieve(MODEL_URL, MODEL_PATH + ".part"); os.replace(MODEL_PATH + ".part", MODEL_PATH)
        _SESS = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
    return _SESS


def depth_for(still_path):
    """0..1 float32 map at the still's size, 1 = nearest to the lens."""
    cache = os.path.splitext(still_path)[0] + "_depth.png"
    if os.path.exists(cache):
        return np.asarray(Image.open(cache), dtype=np.float32) / 65535.0
    im = Image.open(still_path).convert("RGB")
    try:
        s = _session()
        x = np.asarray(im.resize((518, 518), Image.BICUBIC), dtype=np.float32) / 255.0
        x = (x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        x = x.transpose(2, 0, 1)[None].astype(np.float32)
        d = s.run(None, {s.get_inputs()[0].name: x})[0].squeeze().astype(np.float32)
        lo, hi = np.percentile(d, 2), np.percentile(d, 98)
        d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
        d = cv2.resize(d, im.size, interpolation=cv2.INTER_CUBIC)
        d = cv2.GaussianBlur(d, (0, 0), 2.0)              # soften edges so the warp doesn't tear
        LOG.append(f"depth {os.path.basename(still_path)} model ok mean={d.mean():.2f}")
    except Exception as e:                                # visible, never silent
        LOG.append(f"DEPTH_FALLBACK {os.path.basename(still_path)}: {type(e).__name__}: {e}")
        return np.tile(np.linspace(0.2, 1.0, im.height, dtype=np.float32)[:, None], (1, im.width))   # not cached
    Image.fromarray((np.clip(d, 0, 1) * 65535).astype(np.uint16)).save(cache)
    return d


def sway_mask(rgb):
    """Where the grass is: green-dominant pixels, softened. Soil and sky stay still."""
    a = rgb.astype(np.float32)
    g = np.clip((a[..., 1] - np.maximum(a[..., 0], a[..., 2]) - 8) / 45.0, 0, 1)
    return cv2.GaussianBlur(g, (0, 0), 6)


class Warper:
    def __init__(self, base_img, depth, W, H):
        self.base = np.ascontiguousarray(np.asarray(base_img))
        bh, bw = self.base.shape[:2]
        self.sz = type("Sz", (), {"size": (bw, bh)})()
        self.D = cv2.resize(depth, (bw, bh), interpolation=cv2.INTER_LINEAR)
        self.Dref = float(np.median(self.D))
        self.M = sway_mask(self.base) * (0.35 + 0.65 * self.D)   # near blades swing more
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        self.xx, self.yy, self.W, self.H = xx, yy, W, H

    def frame(self, coeffs, par, wind, t):
        """coeffs: PIL-style affine output->base. par: dict(x, y, z) parallax in base px / zoom factor.
        wind: gust strength 0..1. Returns HxWx3 uint8."""
        a, b, c, d, e, f = coeffs
        jx = 1.2 * math.sin(2 * math.pi * 0.31 * t) + 0.6 * math.sin(2 * math.pi * 0.83 * t + 1.3)   # handheld drift
        jy = 1.0 * math.sin(2 * math.pi * 0.27 * t + 0.7) + 0.5 * math.sin(2 * math.pi * 0.71 * t)
        X = a * self.xx + b * self.yy + c + jx
        Y = d * self.xx + e * self.yy + f + jy
        Dm = cv2.remap(self.D, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        rel = Dm - self.Dref
        cx, cy = X[self.H // 2, self.W // 2], Y[self.H // 2, self.W // 2]
        X = X - par.get("x", 0) * rel - par.get("z", 0) * rel * (X - cx)
        Y = Y - par.get("y", 0) * rel - par.get("z", 0) * rel * (Y - cy)
        if wind > 0:
            Mm = cv2.remap(self.M, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            ph = 2 * math.pi * t
            # travelling gust wave (slow, wide) + flutter (fast, narrow); blades bend sideways, tips dip a little
            sw = (0.65 * np.sin(ph * 0.45 - X * 0.0045 + Y * 0.0012)
                  + 0.35 * np.sin(ph * 1.3 - X * 0.013 + 0.6))
            amp = 14.0 * wind * Mm
            X = X - amp * sw
            Y = Y + 0.25 * amp * np.abs(sw)
        return cv2.remap(self.base, X, Y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


class Pollen:
    """Out-of-focus specks drifting in the sunlight, pushed by the same wind."""
    def __init__(self, W, H, n=24, seed=7):
        r = np.random.default_rng(seed)
        self.p = np.c_[r.uniform(0, W, n), r.uniform(0, H, n)]
        self.z = r.uniform(0.2, 1.0, n)                 # 1 = near: bigger, softer, faster
        self.ph = r.uniform(0, 6.28, n)
        self.W, self.H = W, H
        self.sprites = {}

    def _sprite(self, rad):
        if rad not in self.sprites:
            k = rad * 3
            yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
            self.sprites[rad] = np.exp(-(xx ** 2 + yy ** 2) / (2 * rad ** 2)).astype(np.float32)
        return self.sprites[rad]

    def draw(self, arr, t, wind, alpha):
        if alpha <= 0:
            return arr
        out = arr.astype(np.float32)
        for (x0, y0), z, ph in zip(self.p, self.z, self.ph):
            x = (x0 + t * (25 + 90 * wind) * z + 12 * math.sin(t * 0.9 + ph)) % self.W
            y = (y0 - t * 8 * z + 10 * math.sin(t * 0.6 + ph * 2)) % self.H
            rad = int(3 + 10 * z); s = self._sprite(rad); k = s.shape[0] // 2
            xi, yi = int(x), int(y)
            x1, x2, y1, y2 = max(xi - k, 0), min(xi + k + 1, self.W), max(yi - k, 0), min(yi + k + 1, self.H)
            if x1 >= x2 or y1 >= y2:
                continue
            sp = s[y1 - yi + k:y2 - yi + k, x1 - xi + k:x2 - xi + k] * (0.32 - 0.14 * z) * alpha * 255
            out[y1:y2, x1:x2] += sp[..., None] * np.array([1.0, 0.97, 0.85], np.float32)
        return np.clip(out, 0, 255).astype(np.uint8)
