"""R&D step 2: new stills drawn as WHAT THE BEE SEES (no bee in frame), then the same free flight camera.

Images: Cloudflare FLUX.1 schnell through worker/llm.cf_image (5 images, its daily-budget guard applies).
Audio: cut from the published STORY-006 16x9 at the listed times, so the sound matches today's episode.
Outputs in rnd/bee_pov/out2: pov.mp4, side_by_side.mp4 (published vs POV test), stills, log.txt.
"""
import os, subprocess, sys, time
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "worker")); sys.path.insert(0, HERE)
import make as M          # flight camera, depth, encoder
import llm

SRC = sys.argv[1]
OUT = os.path.join(HERE, "out2"); os.makedirs(OUT, exist_ok=True)
M.OUT = OUT
STYLE = ("Macro landscape photograph taken from 20 cm above the ground looking straight ahead along an open path, "
         "empty scene with no animals and no people, 24mm wide lens, shallow depth of field, strong deep perspective with a "
         "clear open path in the centre of the frame, blurred grass blades very close at the left and right edges, overcast "
         "rainy afternoon light, soft green and yellow palette, photorealistic, no text")
# Try 1 lesson (2026-12-09): FLUX schnell drew a bee in 4 of 5 images when the prompt said "honeybee ... NO bee visible".
# It does not understand negation: never name the protagonist in a POV prompt, describe only what is in front of the lens.
SHOTS = [  # id, prompt, audio start in published video, dur, flight plan
    ("P1", "A single bright yellow wildflower in the distance at the centre, a wide meadow of grass stems between, calm air, first light drizzle",
     0.0, 4.0, dict(z=(1.10, 1.45), par=45, roll=3.0, bob=5, drift=(0.0, 0.0), rain=0.15, blur=0.3)),
    ("P2", "Raindrops falling across the view, wet grass stems leaning in, the yellow flower ahead now blurred behind falling rain, dark clouds",
     10.0, 6.0, dict(z=(1.10, 1.50), par=45, roll=4.0, bob=6, drift=(0.0, 0.02), rain=0.7, blur=0.5)),
    ("P3", "A fork in the path: on the left the yellow flower in open rain, on the right a dark round hole in an old mossy hollow log glowing faintly warm, grass between",
     16.0, 6.0, dict(z=(1.10, 1.30), par=35, roll=5.0, bob=5, drift=(-0.06, 0.07), rain=0.6, blur=0.4)),
    ("P4", "A narrow tunnel of tall wet grass stems leading far ahead, huge raindrops falling just in front of the lens, water beads on every blade",
     22.0, 8.0, dict(z=(1.10, 1.75), par=55, roll=6.0, bob=8, drift=(-0.03, 0.04), rain=1.0, blur=1.0, dart=True)),
    ("P5", "The dark round entrance of an old hollow log filling the centre of the frame, warm amber light glowing deep inside, rain drips from the mossy rim",
     38.0, 8.0, dict(z=(1.10, 1.95), par=40, roll=3.0, bob=4, drift=(0.0, 0.0), rain=0.35, blur=0.6, fade_end=1.0)),
]

def cover(path):
    im = Image.open(path).convert("RGB"); s = max(1920 / im.width, 1080 / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - 1920) // 2, (im.height - 1080) // 2
    return np.asarray(im.crop((x, y, x + 1920, y + 1080))).copy()

def main():
    t0 = time.time(); parts = []; olds = []
    for sid, prompt, ast, dur, p in SHOTS:
        sp = os.path.join(OUT, f"{sid}_still.jpg")
        if not os.path.exists(sp):
            raw = os.path.join(OUT, f"_{sid}.png")
            llm.cf_image(prompt + ". " + STYLE, raw); Image.open(raw).convert("RGB").save(sp, quality=90); os.remove(raw)
            M.log(f"{sid} image ok ({llm.NEURONS_PER_IMAGE} neurons, rate measured 2026-12-07)")
        base = cover(sp); D = M.depth(base)
        Image.fromarray((D * 255).astype(np.uint8)).save(os.path.join(OUT, f"{sid}_depth.jpg"))
        vn = os.path.join(OUT, f"_{sid}_v.mp4"); pr = M.enc(vn)
        tr = time.time(); M.render_shot(sid, base, D, dur, p, pr.stdin); pr.stdin.close(); pr.wait()
        M.log(f"{sid} render {dur}s in {time.time()-tr:.1f}s")
        nn, on = os.path.join(OUT, f"_{sid}.mp4"), os.path.join(OUT, f"_{sid}_old.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", vn, "-ss", str(ast), "-t", str(dur), "-i", SRC,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", nn], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(ast), "-t", str(dur), "-i", SRC, "-vf", f"scale={M.W}:{M.H}",
                        "-r", str(M.FPS), "-c:v", "libx264", "-crf", "21", "-c:a", "aac", "-b:a", "160k", on], check=True)
        parts.append(nn); olds.append(on)
    for name, ps in (("pov", parts), ("_published", olds)):
        lst = os.path.join(OUT, f"_{name}.txt"); open(lst, "w").write("".join(f"file '{x}'\n" for x in ps))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", os.path.join(OUT, f"{name}.mp4")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", os.path.join(OUT, "_published.mp4"), "-i", os.path.join(OUT, "pov.mp4"),
                    "-filter_complex", "[0:v]scale=960:540,drawtext=text='NOW (published)':x=20:y=20:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.5[a];"
                    "[1:v]scale=960:540,drawtext=text='TEST (what the bee sees)':x=20:y=20:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.5[b];[a][b]hstack[v]",
                    "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "23", "-c:a", "aac", os.path.join(OUT, "side_by_side.mp4")], check=True)
    for f in os.listdir(OUT):
        if f.startswith("_"): os.remove(os.path.join(OUT, f))
    M.log(f"total {time.time()-t0:.1f}s on {os.cpu_count()} CPU")
    open(os.path.join(OUT, "log.txt"), "w").write("\n".join(M.LOG) + "\n")

if __name__ == "__main__":
    main()
