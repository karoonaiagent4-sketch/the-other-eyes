import json, os, time
import torchaudio
from chatterbox.tts import ChatterboxTTS
m = ChatterboxTTS.from_pretrained(device="cpu")
lines = json.load(open("voice/lines.json"))
os.makedirs("voice/out", exist_ok=True)
for name, ref in [("cbf_emma", "voice/ref_emma.wav"), ("cbf_heart", "voice/ref_heart.wav")]:
    for i, l in enumerate(lines):
        t = time.time()
        wav = m.generate(l, audio_prompt_path=ref, exaggeration=0.6, cfg_weight=0.4)
        torchaudio.save(f"voice/out/{name}_{i:02d}.wav", wav, m.sr)
        print(name, i, round(time.time() - t, 1), flush=True)
