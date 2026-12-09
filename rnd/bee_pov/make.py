"""R&D (free, CPU only): turn STORY-006 'Bee in the Rain' stills into a flying-bee POV.

Input : the published STORY-006 16x9 v1 video (GitHub Actions artifact), one frame per test shot.
Output: out/old.mp4 (the published shots, cut as-is), out/new.mp4 (same frames + flight camera),
        out/side_by_side.mp4 (old left, new right), out/contact.jpg, out/log.txt.
Same audio in old and new: cut from the published video at the same times.

Flight camera = depth parallax (Depth Anything V2 Small, ONNX, CPU) + forward travel (near pixels
expand faster than far ones) + banking roll + hover bob + wing-beat micro-shake + raindrops streaking
past the lens + speed blur. No paid service, no GPU.
"""
import json, math, os, subprocess, sys, time, urllib.request
import numpy as np, cv2
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out"); os.makedirs(OUT, exist_ok=True)
SRC = sys.argv[1] if len(sys.argv) > 1 else None   # published STORY-006_16x9_v1 mp4
W, H, FPS = 1280, 720, 24
LOG = []
def log(s): print(s); LOG.append(s)

# shot id, start s, dur s, flight plan
SHOTS = [
    ("S01", 0.0, 4.0, dict(z=(1.12, 1.38), par=26, roll=3.0, bob=5, drift=(0.00, 0.03), rain=0.15, blur=0.25)),
    ("S05", 22.0, 8.0, dict(z=(1.10, 1.70), par=40, roll=6.0, bob=8, drift=(-0.04, 0.05), rain=0.9, blur=1.0, dart=True)),
    ("S08", 38.0, 10.0, dict(z=(1.10, 1.85), par=34, roll=3.5, bob=5, drift=(0.0, 0.0), rain=0.45, blur=0.6, fade_end=1.2)),
]

MODEL_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MODEL = os.path.expanduser("~/.cache/toe/depth_anything_v2_small.onnx")

def depth(img):
    if os.environ.get('FAKE_DEPTH'):  # local smoke test only
        return np.tile(np.linspace(0.1, 1.0, img.shape[0], dtype=np.float32)[:, None], (1, img.shape[1]))
    import onnxruntime as ort
    if not os.path.exists(MODEL):
        os.makedirs(os.path.dirname(MODEL), exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, MODEL + ".part"); os.replace(MODEL + ".part", MODEL)
    s = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    x = np.asarray(Image.fromarray(img).resize((518, 518), Image.BICUBIC), np.float32) / 255.0
    x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    d = s.run(None, {s.get_inputs()[0].name: x})[0].squeeze().astype(np.float32)
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
    d = cv2.resize(d, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_CUBIC)
    return cv2.GaussianBlur(d, (0, 0), 3.0)

def grab(t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", SRC, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(1080, 1920, 3).copy()

def ease(k): k = min(max(k, 0.0), 1.0); return k * k * (3 - 2 * k)
def ease_in(k): k = min(max(k, 0.0), 1.0); return k ** 2.2

class Rain:
    """Drops very close to the lens streak outward from the flight direction (centre)."""
    def __init__(self, n=70, seed=3):
        r = np.random.default_rng(seed)
        self.a = r.uniform(0, 2 * math.pi, n); self.r0 = r.uniform(0.02, 1.0, n)
        self.sp = r.uniform(0.6, 1.6, n); self.w = r.integers(1, 4, n)
    def draw(self, img, t, amt, speed):
        if amt <= 0: return img
        ov = np.zeros_like(img, np.float32)
        cx, cy, R = W / 2, H * 0.48, math.hypot(W, H) / 2
        for a, r0, sp, w in zip(self.a, self.r0, self.sp, self.w):
            r = ((r0 + t * sp * (0.25 + 0.9 * speed)) % 1.0) ** 1.6 * R
            ln = 8 + 90 * speed * r / R
            x1, y1 = cx + math.cos(a) * r, cy + math.sin(a) * r + 0.25 * r
            x2, y2 = cx + math.cos(a) * (r + ln), cy + math.sin(a) * (r + ln) + 0.25 * (r + ln)
            cv2.line(ov, (int(x1), int(y1)), (int(x2), int(y2)), (210, 220, 235), int(w), cv2.LINE_AA)
        ov = cv2.GaussianBlur(ov, (0, 0), 1.2)
        return np.clip(img.astype(np.float32) + ov * 0.55 * amt, 0, 255).astype(np.uint8)

def radial_blur(img, k):
    if k < 0.02: return img
    acc = img.astype(np.float32); n = 4
    for i in range(1, n):
        s = 1 + k * 0.012 * i
        M = cv2.getRotationMatrix2D((W / 2, H * 0.48), 0, s)
        acc += cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    return (acc / n).astype(np.uint8)

def render_shot(sid, base, D, dur, p, pipe):
    bh, bw = base.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = (xx - W / 2) / W, (yy - H / 2) / W          # normalised output coords
    rain, Dref = Rain(seed=hash(sid) % 1000), float(np.median(D))
    n = int(round(dur * FPS)); prev_z = p["z"][0]
    for i in range(n):
        t = i / FPS; k = t / dur
        kk = ease_in(k) if p.get("dart") else ease(k)
        z = p["z"][0] + (p["z"][1] - p["z"][0]) * kk
        speed = min(1.0, abs(z - prev_z) * FPS * 2.2); prev_z = z
        # banking + hover + wing shake
        roll = math.radians(p["roll"] * (math.sin(2 * math.pi * 0.35 * t) + 0.4 * math.sin(2 * math.pi * 0.9 * t + 1)))
        bob = p["bob"] * math.sin(2 * math.pi * 1.6 * t) + 0.35 * p["bob"] * math.sin(2 * math.pi * 3.1 * t + 0.5)
        shx = 1.6 * math.sin(2 * math.pi * 9.0 * t) + 1.0 * math.sin(2 * math.pi * 6.3 * t + 2)
        shy = 1.4 * math.sin(2 * math.pi * 8.1 * t + 1)
        dx = (p["drift"][0] + (p["drift"][1] - p["drift"][0]) * kk + 0.02 * math.sin(2 * math.pi * 0.35 * t)) * bw
        if p.get("dart"):   # sudden lateral dodges
            dx += 0.03 * bw * math.sin(2 * math.pi * 0.6 * t) * k
        cx, cy = bw / 2 + dx, bh / 2 + bob
        scale = bw / (W * z)                           # base px per output px
        cr, sr = math.cos(roll), math.sin(roll)
        X = cx + scale * W * (cr * u - sr * v) + shx
        Y = cy + scale * W * (sr * u + cr * v) + shy
        # depth parallax: forward travel makes near pixels grow faster than far ones
        Dm = cv2.remap(D, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        rel = Dm - Dref
        fz = p["par"] / 100.0 * (z - p["z"][0])
        X = X - fz * rel * (X - cx); Y = Y - fz * rel * (Y - cy)
        X = X - 0.4 * p["par"] * rel * math.sin(roll)   # near things slide more while banking
        f = cv2.remap(base, X, Y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        f = radial_blur(f, p["blur"] * speed * 6)
        f = rain.draw(f, t, p["rain"], speed)
        if p.get("fade_end") and t > dur - p["fade_end"]:
            f = (f * max(0.0, (dur - t) / p["fade_end"])).astype(np.uint8)
        pipe.write(f.tobytes())
        if i == n // 2: Image.fromarray(f).save(os.path.join(OUT, f"{sid}_new_mid.jpg"), quality=85)

def enc(path):
    return subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p", path],
                            stdin=subprocess.PIPE)

def main():
    t0 = time.time(); parts_old, parts_new = [], []
    for sid, st, dur, p in SHOTS:
        base = grab(st + (1.0 if st == 0 else 0.05))   # S01 starts on a fade-in; others: least zoomed frame
        Image.fromarray(base).save(os.path.join(OUT, f"{sid}_still.jpg"), quality=85)
        td = time.time(); D = depth(base); log(f"{sid} depth {time.time()-td:.1f}s mean={D.mean():.2f}")
        Image.fromarray((D * 255).astype(np.uint8)).save(os.path.join(OUT, f"{sid}_depth.jpg"))
        vn = os.path.join(OUT, f"_{sid}_new_v.mp4"); pr = enc(vn)
        tr = time.time(); render_shot(sid, base, D, dur, p, pr.stdin); pr.stdin.close(); pr.wait()
        log(f"{sid} render {dur}s clip in {time.time()-tr:.1f}s")
        on, nn = os.path.join(OUT, f"_{sid}_old.mp4"), os.path.join(OUT, f"_{sid}_new.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(st), "-t", str(dur), "-i", SRC,
                        "-vf", f"scale={W}:{H}", "-c:v", "libx264", "-crf", "21", "-c:a", "aac", "-b:a", "160k", on], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", vn, "-ss", str(st), "-t", str(dur), "-i", SRC,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", nn], check=True)
        parts_old.append(on); parts_new.append(nn)
    for name, parts in (("old", parts_old), ("new", parts_new)):
        lst = os.path.join(OUT, f"_{name}.txt"); open(lst, "w").write("".join(f"file '{x}'\n" for x in parts))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        os.path.join(OUT, f"{name}.mp4")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", os.path.join(OUT, "old.mp4"), "-i", os.path.join(OUT, "new.mp4"),
                    "-filter_complex", "[0:v]scale=960:540,drawtext=text='NOW (published)':x=20:y=20:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.5[a];"
                    "[1:v]scale=960:540,drawtext=text='TEST (free depth + flight camera)':x=20:y=20:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.5[b];[a][b]hstack[v]",
                    "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "23", "-c:a", "aac", os.path.join(OUT, "side_by_side.mp4")], check=True)
    for f in os.listdir(OUT):
        if f.startswith("_"): os.remove(os.path.join(OUT, f))
    log(f"total {time.time()-t0:.1f}s on {os.cpu_count()} CPU")
    open(os.path.join(OUT, "log.txt"), "w").write("\n".join(LOG) + "\n")

if __name__ == "__main__":
    main()
