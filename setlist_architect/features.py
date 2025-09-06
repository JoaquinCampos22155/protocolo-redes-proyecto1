# features.py
"""
Extracción de features de audio para setlist-architect-mcp.

Calcula (si hay preview de audio):
  - duration_sec: float
  - bpm:          float | None
  - key:          str (C, C#, D, ...) | ""
  - mode:         "major" | "minor" | "unknown"
  - energy:       float en [0,1] | None
  - brightness:   float en [0,1] | None

Si no hay audio (path vacío o no decodificable), retorna valores seguros sin romper el flujo.

Requisitos:
  - librosa
  - numpy
  - soundfile y/o audioread (librosa carga automáticamente; para .m4a suele requerir ffmpeg)
"""

from __future__ import annotations
import os, math, asyncio
from typing import Dict, Any, Optional

# Dependencias científicas
try:
    import numpy as np
    import librosa
except Exception as e:
    raise RuntimeError(
        "Faltan dependencias para extracción de audio. "
        "Instala con: pip install librosa soundfile audioread numpy"
    ) from e


# ---------------- Utilidades ----------------

NOTE_NAMES_SHARP = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"]

# Perfiles Krumhansl (do mayor / la menor)
KR_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=float)
KR_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=float)

def _safe(v: Optional[float], ndigits: int = 3) -> Optional[float]:
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), ndigits)

def _normalize_01(x: float) -> float:
    return float(np.clip(x, 0.0, 1.0))

def _detect_key_mode(chroma_mean: np.ndarray) -> Dict[str, str]:
    """
    Detecta key/mode por correlación con perfiles Krumhansl rotados.
    Retorna {"key": <str>, "mode": "major"|"minor"|"unknown"}
    """
    # Evitar división por cero
    c = np.asarray(chroma_mean, dtype=float)
    if c.ndim != 1 or c.size != 12 or np.allclose(c.sum(), 0.0):
        return {"key": "", "mode": "unknown"}

    # Normalizar cromas
    c = c / (np.linalg.norm(c) + 1e-12)

    def best_correlation(profile: np.ndarray) -> (int, float):
        best_idx, best_corr = 0, -1.0
        p = profile / (np.linalg.norm(profile) + 1e-12)
        for k in range(12):
            corr = float(np.dot(np.roll(p, k), c))
            if corr > best_corr:
                best_corr, best_idx = corr, k
        return best_idx, best_corr

    kM, sM = best_correlation(KR_MAJOR)
    km, sm = best_correlation(KR_MINOR)

    if max(sM, sm) < 0.15:  # señal débil
        return {"key": "", "mode": "unknown"}

    if sM >= sm:
        key_name = NOTE_NAMES_SHARP[kM % 12]
        return {"key": key_name, "mode": "major"}
    else:
        key_name = NOTE_NAMES_SHARP[km % 12]
        return {"key": key_name, "mode": "minor"}


def _extract_features_sync(audio_path: str, max_duration: float = 90.0) -> Dict[str, Any]:
    """
    Trabajo sincrónico pesado (se ejecuta en hilo aparte).
    """
    # Sin audio -> valores seguros
    if not audio_path or not os.path.exists(audio_path):
        return {
            "duration_sec": 0.0,
            "bpm": None,
            "key": "",
            "mode": "unknown",
            "energy": None,
            "brightness": None,
        }

    # Cargar audio (mono). Para previews, suele bastar 30s; limitamos a max_duration
    try:
        # sr=None conserva sr original; mono=True mezcla canales
        y, sr = librosa.load(audio_path, sr=None, mono=True, duration=max_duration)
    except Exception:
        return {
            "duration_sec": 0.0,
            "bpm": None,
            "key": "",
            "mode": "unknown",
            "energy": None,
            "brightness": None,
        }

    # Silencio extremo -> retorno seguro
    if y is None or y.size == 0:
        return {
            "duration_sec": 0.0,
            "bpm": None,
            "key": "",
            "mode": "unknown",
            "energy": None,
            "brightness": None,
        }

    # Duración
    try:
        duration_sec = float(librosa.get_duration(y=y, sr=sr))
    except Exception:
        duration_sec = float(len(y)) / float(sr if sr else 1.0)

    # --- Tempo (BPM) ---
    try:
        bpm_arr = librosa.beat.tempo(y=y, sr=sr, aggregate=np.median)
        bpm = float(bpm_arr) if np.ndim(bpm_arr) == 0 else float(bpm_arr[0])
        # filtrar valores poco plausibles
        if bpm < 50 or bpm > 220:
            # a veces sale el doble/mitad; intenta plegar a rango razonable
            while bpm > 220: bpm /= 2.0
            while bpm < 50:  bpm *= 2.0
        if bpm < 45 or bpm > 230:
            bpm = None
    except Exception:
        bpm = None

    # --- Key / Mode (cromas + perfiles) ---
    try:
        # CQT tiende a ser más estable para clave que STFT
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_mean = np.mean(chroma, axis=1)
        km = _detect_key_mode(chroma_mean)
        key = km["key"]
        mode = km["mode"]
    except Exception:
        key, mode = "", "unknown"

    # --- Energy (RMS normalizado 0..1) ---
    try:
        rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
        # normalizamos contra el percentil 95 para reducir outliers
        p95 = float(np.percentile(rms, 95)) + 1e-12
        energy = float(np.mean(rms) / p95)
        energy = _normalize_01(energy)
    except Exception:
        energy = None

    # --- Brightness (centroide espectral / Nyquist) ---
    try:
        sc = librosa.feature.spectral_centroid(y=y, sr=sr)[0]
        # normalizar por Nyquist
        nyq = (sr / 2.0) if sr else 1.0
        brightness = float(np.mean(sc) / nyq)
        brightness = _normalize_01(brightness)
    except Exception:
        brightness = None

    return {
        "duration_sec": _safe(duration_sec, 3) or 0.0,
        "bpm": _safe(bpm, 2),
        "key": key,
        "mode": mode,
        "energy": _safe(energy, 3),
        "brightness": _safe(brightness, 3),
    }


# ---------------- API pública (asíncrona) ----------------

async def extract_features(audio_path: str, *, max_duration: float = 90.0) -> Dict[str, Any]:
    """
    Extrae features de 'audio_path' en un hilo para no bloquear el event loop.
    Si 'audio_path' es "" o inválido, retorna valores seguros.
    """
    return await asyncio.to_thread(_extract_features_sync, audio_path, max_duration)
