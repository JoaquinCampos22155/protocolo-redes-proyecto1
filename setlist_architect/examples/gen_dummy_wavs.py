# examples/gen_dummy_wavs.py
from pathlib import Path
import numpy as np
import soundfile as sf

SR = 22050
DUR = 20.0  # segundos por archivo
OUT = Path("examples/demo_folder")
OUT.mkdir(parents=True, exist_ok=True)

# (bpm, energy) pares
CASES = [
    (100, 0.2), (108, 0.35), (116, 0.5), (124, 0.65), (128, 0.8), (90, 0.4)
]

for bpm, energy in CASES:
    n = int(DUR * SR)
    t = np.arange(n) / SR
    # click track: impulsos cada beat
    beat_hz = bpm / 60.0
    base = (np.sin(2*np.pi*beat_hz*t) > 0.99).astype(float)
    # seno armónico para colorear (centroid)
    tone = np.sin(2*np.pi*(220 + 110*energy)*t)
    y = 0.2*base + 0.5*energy*tone
    y = y / max(1.0, np.max(np.abs(y)))
    path = OUT / f"dummy_{bpm}bpm_{int(energy*100)}eng.wav"
    sf.write(path, y, SR)
    print("Wrote", path)