import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Union, Tuple

import librosa
import numpy as np
from mutagen import File as MutagenFile

logger = logging.getLogger("setlist_architect.audio_features")

SUPPORTED_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}


@dataclass
class TrackFeatures:
    path: str
    title: Optional[str]
    artist: Optional[str]
    duration: float
    bpm: float
    key: str           # p.ej. 'C' o 'Am'
    mode: str          # 'major' | 'minor'
    energy: float      # 0..1
    brightness: float  # 0..1 (centroide espectral normalizado)

    def to_dict(self) -> Dict:
        return {
            "path": self.path,
            "title": self.title,
            "artist": self.artist,
            "duration": round(float(self.duration), 3),
            "bpm": round(float(self.bpm), 2),
            "key": self.key,
            "mode": self.mode,
            "energy": round(float(self.energy), 3),
            "brightness": round(float(self.brightness), 3),
        }


# ---- Key estimation util (Krumhansl-like) ----
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_PITCHES = np.array(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])


def _estimate_key(chroma_mean: np.ndarray) -> str:
    """Recibe un vector de 12 cromas promedio y estima tonalidad (mayor/menor)."""
    c = chroma_mean.astype(float)
    s = c.sum()
    if s <= 0:
        return "C"  # fallback neutro

    c = c / s
    best_key = None
    best_score = -math.inf

    for i in range(12):
        maj_score = float(np.dot(np.roll(_MAJOR_PROFILE, i), c))
        min_score = float(np.dot(np.roll(_MINOR_PROFILE, i), c))
        if maj_score > best_score:
            best_score = maj_score
            best_key = _PITCHES[i]
        if min_score > best_score:
            best_score = min_score
            best_key = _PITCHES[i] + "m"

    return best_key or "C"


def _read_tags(path: Union[str, Path]) -> Dict[str, Optional[str]]:
    title = None
    artist = None
    try:
        mf = MutagenFile(str(path))
        if mf is not None and getattr(mf, "tags", None):
            t_title = mf.tags.get("TIT2", mf.tags.get("title"))
            t_artist = mf.tags.get("TPE1", mf.tags.get("artist"))

            def _clean(v):
                if v is None:
                    return None
                if hasattr(v, "text"):
                    try:
                        return ", ".join(map(str, v.text))
                    except Exception:
                        return str(v)
                if isinstance(v, (list, tuple)):
                    return ", ".join(map(str, v))
                return str(v)

            title = _clean(t_title)
            artist = _clean(t_artist)
    except Exception:
        logger.debug("No se pudieron leer tags: %s", path, exc_info=True)

    return {"title": title, "artist": artist}


def _energy_index(y: np.ndarray, sr: int) -> Tuple[float, float]:
    """Devuelve (energy, brightness_norm)."""
    if y.size == 0:
        return 0.0, 0.0

    try:
        rms = float(librosa.feature.rms(y=y).mean())
    except Exception:
        rms = 0.0

    try:
        centroid = float(librosa.feature.spectral_centroid(y=y, sr=sr).mean())
    except Exception:
        centroid = 0.0

    # Normalizaciones
    rms_norm = 0.0 if rms <= 0 else min(1.0, max(0.0, (rms / (rms * 2))) * 2)
    # El cálculo anterior simplifica a 1.0 si rms>0; mantengamos una escala más útil:
    # Recalibramos: usar log dinámica simple para evitar saturación
    rms_norm = min(1.0, max(0.0, np.log1p(rms * 100.0)))  # ~0..1+ (acotamos)

    nyquist = sr / 2.0 if sr else 1.0
    centroid_norm = 0.0 if nyquist <= 0 else min(1.0, max(0.0, centroid / nyquist))

    energy = 0.7 * rms_norm + 0.3 * centroid_norm
    energy = min(1.0, max(0.0, float(energy)))
    return float(energy), float(centroid_norm)


def analyze_file(path: Union[str, Path]) -> Dict:
    """Carga audio, calcula BPM, key/mode, energía y brillo; lee tags si existen."""
    path = Path(path)
    if not path.exists() or path.suffix.lower() not in SUPPORTED_EXTS:
        raise FileNotFoundError(f"Archivo no soportado o inexistente: {path}")

    logger.info("Analizando: %s", path)

    # Carga mono, SR fijo para consistencia
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    if y is None or y.size == 0 or not sr:
        raise ValueError(f"Audio vacío o ilegible: {path}")

    duration = float(librosa.get_duration(y=y, sr=sr))

    # --- Tempo/BPM ---
    # beat_track devuelve (tempo_bpm, beat_positions) y podemos pedir units='time'
    bpm_est, beat_times = librosa.beat.beat_track(y=y, sr=sr, units="time")
    bpm: float
    try:
        if isinstance(beat_times, np.ndarray) and beat_times.size > 1:
            intervals = np.diff(beat_times)
            valid = intervals[intervals > 0]
            mean_interval = float(np.median(valid)) if valid.size else 0.5
            bpm = 60.0 / max(mean_interval, 1e-3)
        else:
            # Fallback: estimador directo
            tempo_arr = librosa.beat.tempo(y=y, sr=sr)
            bpm = float(tempo_arr[0]) if tempo_arr.size else float(bpm_est) if bpm_est else 120.0
    except Exception:
        tempo_arr = librosa.beat.tempo(y=y, sr=sr)
        bpm = float(tempo_arr[0]) if getattr(tempo_arr, "size", 0) else 120.0

    # --- Key / mode ---
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key = _estimate_key(chroma.mean(axis=1)) if chroma.size else "C"
    mode = "minor" if key.endswith("m") else "major"

    # --- Energy + brightness ---
    energy, brightness = _energy_index(y, sr)

    # --- Tags ---
    tags = _read_tags(path)

    tf = TrackFeatures(
        path=str(path),
        title=tags.get("title"),
        artist=tags.get("artist"),
        duration=duration,
        bpm=bpm,
        key=key,
        mode=mode,
        energy=energy,
        brightness=brightness,
    )
    row = tf.to_dict()
    logger.debug("Features: %s", row)
    return row
