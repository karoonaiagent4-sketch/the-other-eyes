import json, os, sys, time
import torchaudio
from chatterbox.tts import ChatterboxTTS
m = ChatterboxTTS.from_pretrained(device="cpu")
lines = json.load(open("voice/lines.json"))
os.makedirs("voice/out", exist_ok=True)
for name, ex, cw in [("cb_e05", 0.5, 0.5), ("cb_e07", 0.7, 0.35)]:
    for i, l in enumerate(lines):
        t = time.time()
        wav = m.generate(l, exaggeration=ex, cfg_weight=cw)
        torchaudio.save(f"voice/out/{name}_{i:02d}.wav", wav, m.sr)
        print(name, i, round(time.time() - t, 1), flush=True)
