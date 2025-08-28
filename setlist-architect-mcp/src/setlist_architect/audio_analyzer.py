# src/setlist_architect/audio_analyzer.py
from __future__ import annotations
import os
from typing import List, Dict, Any, Tuple
import numpy as np

def _lazy_imports():
    import librosa
    return librosa

KEYS_MAJOR = ["C","G","D","A","E","B","F#","C#","G#","D#","A#","F"]
KEYS_MINOR = ["Am","Em","Bm","F#m","C#m","G#m","D#m","A#m","Fm","Cm","Gm","Dm"]

def _estimate_key(y: np.ndarray, sr: int) -> str:
    librosa = _lazy_imports()
    # Chroma y correlación con plantillas Tonnetz simples
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    chroma_mean = np.mean(chroma, axis=1)  # 12 pitch classes
    # Probar todas las rotaciones mayores/menores
    def score_for(scale: List[int]) -> Tuple[int,float]:
        best_idx, best_score = 0, -1.0
        template = np.zeros(12)
        template[scale] = 1.0
        for k in range(12):
            s = np.dot(chroma_mean, np.roll(template, k))
            if s > best_score:
                best_score, best_idx = s, k
        return best_idx, best_score

    major_scale = [0,2,4,5,7,9,11]
    minor_scale = [0,2,3,5,7,8,10]
    kM, scM = score_for(major_scale)
    km, scm = score_for(minor_scale)
    if scM >= scm:
        return KEYS_MAJOR[kM % 12]
    else:
        return KEYS_MINOR[km % 12]

def analyze_audio(path: str) -> Dict[str, Any]:
    librosa = _lazy_imports()
    y, sr = librosa.load(path, mono=True)  # usa backend de librosa; para mp3 requiere ffmpeg instalado
    # BPM
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(tempo)
    # Energía (RMS normalizado 0-1)
    rms = librosa.feature.rms(y=y)
    energy = float(np.clip(np.mean(rms), 0, None))
    # Duración
    duration_s = float(librosa.get_duration(y=y, sr=sr))
    # Clave aproximada
    key = _estimate_key(y, sr)
    title = os.path.splitext(os.path.basename(path))[0]
    return {
        "path": path,
        "title": title,
        "bpm": round(bpm, 2),
        "key": key,
        "energy": round(energy, 6),
        "duration_s": round(duration_s, 2),
    }

def batch_analyze_folder(folder: str) -> List[Dict[str, Any]]:
    exts = {".mp3",".wav",".flac",".m4a",".ogg"}
    files = [os.path.join(folder,f) for f in os.listdir(folder)
             if os.path.splitext(f)[1].lower() in exts]
    results = []
    for f in sorted(files):
        try:
            results.append(analyze_audio(f))
        except Exception as e:
            results.append({"path": f, "error": str(e)})
    return results
