import sys, json, soundfile as sf, numpy as np
from kokoro_onnx import Kokoro
k = Kokoro("/home/user/work/tts/kokoro-v1.0.onnx", "/home/user/work/tts/voices-v1.0.bin")
lines = json.load(open(sys.argv[1])); voice = sys.argv[2]; out = sys.argv[3]
segs = []; t = 0; timing = []
for i, ln in enumerate(lines):
    a, sr = k.create(ln, voice=voice, speed=1.0, lang="en-us")
    timing.append([round(t, 2), round(t + len(a) / sr, 2), ln]); segs.append(a)
    gap = np.zeros(int(sr * 0.35), dtype=a.dtype); segs.append(gap); t += (len(a) + len(gap)) / sr
sf.write(out, np.concatenate(segs), sr); json.dump(timing, open(out + ".json", "w"), indent=1); print(round(t, 1))
