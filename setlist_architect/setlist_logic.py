# setlist_architect/setlist_logic.py
from __future__ import annotations
import logging
from typing import Dict, List

logger = logging.getLogger("setlist_architect.setlist_logic")

# --- Util: include range (lo..hi) ---
def _in(x: float, lo: float, hi: float) -> bool:
    return (x >= lo) and (x <= hi)

# --- Normalizaciones/defensas ---
def _coerce_float(val, default: float) -> float:
    try:
        return float(val)
    except Exception:
        return float(default)

def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def classify_playlists(t: Dict) -> List[str]:
    """
    Clasifica una pista en 0..N playlists basadas en BPM, energía, modo y brillo.
    Retorna una lista de etiquetas (sin duplicados).
    """
    # Defaults robustos
    bpm = _coerce_float(t.get("bpm", 120.0), 120.0)
    energy = _coerce_float(t.get("energy", 0.5), 0.5)           # 0..1
    brightness = _coerce_float(t.get("brightness", 0.5), 0.5)   # 0..1
    mode = str(t.get("mode", "") or "").lower()                 # 'major' | 'minor'
    key = t.get("key") or ""                                    # sin uso directo por ahora

    # Clamp BPM para evitar outliers de detección (silencios, ruido extremo)
    bpm = _clamp(bpm, 40.0, 220.0)

    labels: List[str] = []

    # ---- Géneros por BPM (rangos típicos) ----
    # Hip-hop ~ 60–100
    if _in(bpm, 60, 100):
        labels.append("Hip-hop 60–100")

    # Reggaeton 85–100
    if _in(bpm, 85, 100):
        labels.append("Reggaeton 85–100")

    # Pop 100–130
    if _in(bpm, 100, 130):
        labels.append("Pop 100–130")

    # House 115–130
    if _in(bpm, 115, 130):
        labels.append("House 115–130")

    # Techno/Trance 120–140 (pide energía mínima)
    if _in(bpm, 120, 140) and energy >= 0.55:
        labels.append("Techno/Trance 120–140")

    # Dubstep 135–145
    if _in(bpm, 135, 145):
        labels.append("Dubstep 135–145")

    # Drum & Bass 160–185
    if _in(bpm, 160, 185):
        labels.append("Drum & Bass 160–185")

    # ---- Moods / usos ----
    # Chill si energía baja o tempos lentos con poco brillo
    if energy < 0.35 or (_in(bpm, 60, 90) and brightness < 0.45):
        labels.append("Chill / Downtempo")

    # Warm-up para medio/medio-bajo
    if energy <= 0.5 and _in(bpm, 85, 115):
        labels.append("Warm-up")

    # Peak-time: alta energía y tempo alto
    if energy >= 0.8 and bpm >= 120:
        labels.append("Peak-time")

    # Color tonal por modo
    if mode == "major" and 0.5 <= energy <= 0.85:
        labels.append("Feelgood Major")
    if mode == "minor" and 0.5 <= energy <= 0.85:
        labels.append("Moody Minor")

    # Si nada coincide, bucket amplio por BPM
    if not labels:
        if bpm < 90:
            labels.append("Sub90 BPM (varios)")
        elif bpm < 120:
            labels.append("90–119 BPM (varios)")
        else:
            labels.append("120+ BPM (varios)")
        logger.debug("classify_playlists: sin match específico | bpm=%.2f energy=%.3f bright=%.3f mode=%s key=%s",
                     bpm, energy, brightness, mode, key)

    # Unique + ordenado para estabilidad
    out = sorted(set(labels))
    logger.debug("classify_playlists: %s -> %s", t.get("path", "<no-path>"), out)
    return out
