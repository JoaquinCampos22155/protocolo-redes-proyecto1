# heuristics.py
"""
Heurísticas de playlist para setlist-architect-mcp (sin BD, en memoria).
- Define el catálogo inicial de playlists.
- Clasifica canciones a una playlist según BPM, energy, brightness y mode.
- Reglas ordenadas por prioridad (la primera que coincide, gana).
- Todo es determinista y fácilmente ajustable.

Features esperados en 'song':
  - bpm: float | int (Beats Per Minute)            # p.ej. 128
  - energy: float en [0,1]                         # intensidad/actividad
  - brightness: float en [0,1]                     # timbre brillante (centroide espectral normalizado)
  - mode: "major" | "minor" | "unknown"
  - key: str opcional (no se usa fuerte para heurísticas, solo como reserva futura)
"""

from __future__ import annotations
from typing import Dict, List, Callable, Optional

# ---------- Playlists iniciales (nombre visibles para el usuario) ----------
# Nota: "Misc" actúa como contenedor por defecto si nada coincide.
ALL_PLAYLISTS: List[str] = [
    # Moods/uso
    "Chill", "Lo-Fi / Study", "Focus (Minor)", "Coffeehouse", "Daylight Pop", "Night Drive",
    "Ballads", "Acoustic / Mellow",
    # Actividad
    "Workout", "Run 160",
    # Pista/fiesta por tempo
    "House / Club", "Rave 130–140", "Bass 140", "Party",
    # Rápidos
    "DNB 170",
    # Urbanos por tempo
    "Urban 85–100",
    # Misceláneo
    "Misc",
]

def initial_playlists() -> List[str]:
    """Devuelve el catálogo inicial de playlists."""
    return list(ALL_PLAYLISTS)


# ---------- Utilidades numéricas seguras ----------
def _num(x: Optional[float], default: float = 0.0) -> float:
    try:
        if x is None: return default
        return float(x)
    except Exception:
        return default

def _mode(x: Optional[str]) -> str:
    return (x or "unknown").strip().lower()


# ---------- Bandas de tempo (basadas en rangos comunes de estilos) ----------
# Referencias: Ableton Learning Music (hip-hop 60–100, house 115–130,
# techno/trance 120–140, dubstep ~135–145, dnb 160–180).  Ver README/citas.
def tempo_band(bpm: float) -> str:
    b = _num(bpm, 0.0)
    if b <= 0:           return "unknown"
    if b < 65:           return "ultraslow"
    if b < 80:           return "slow"
    if b < 90:           return "lofi"
    if b < 100:          return "urban85_100"   # hip-hop/reggaetón zona común
    if b < 110:          return "mid_slow"
    if b < 116:          return "pop_low"
    if b < 122:          return "house_low"     # solapa con pop/house
    if b < 131:          return "house_core"    # ~115–130
    if b < 141:          return "rave_130_140"  # techno/trance común
    if b < 146:          return "bass_140"      # dubstep/trap centrado ~140
    if b < 160:          return "fast"
    if b < 186:          return "dnb_170"       # 160–180
    return "ultrafast"


# ---------- Reglas (orden importa) ----------
# Cada regla es (nombre_playlist, predicado(song) -> bool)
Rule = Dict[str, object]
RULES: List[Rule] = []

def rule(name: str):
    def _wrap(fn: Callable[[Dict], bool]) -> Callable[[Dict], bool]:
        RULES.append({"name": name, "pred": fn})
        return fn
    return _wrap

# --- 1) Playlists de “actividad/fiesta” (alta prioridad) ---
@rule("House / Club")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm"))
    e   = _num(s.get("energy"))
    br  = _num(s.get("brightness"))
    band = tempo_band(bpm)
    return band in {"house_low","house_core"} and e >= 0.60 and br >= 0.55

@rule("Rave 130–140")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    br  = _num(s.get("brightness"))
    band = tempo_band(bpm)
    return band == "rave_130_140" and e >= 0.70 and br >= 0.50

@rule("Bass 140")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    band = tempo_band(bpm)
    return band == "bass_140" and e >= 0.60

@rule("DNB 170")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    return tempo_band(bpm) == "dnb_170" and e >= 0.55

@rule("Party")
def _(s: Dict) -> bool:
    # Fiesta genérica: 122–140 con alta energía
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    band = tempo_band(bpm)
    return e >= 0.75 and band in {"house_low","house_core","rave_130_140","fast"}

# --- 2) Playlists de uso / mood ---
@rule("Workout")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    return (e >= 0.70 and bpm >= 110) or (e >= 0.80)

@rule("Run 160")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    return 150 <= bpm <= 170 and e >= 0.65

@rule("Lo-Fi / Study")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy")); br = _num(s.get("brightness"))
    band = tempo_band(bpm)
    return band in {"slow","lofi"} and e <= 0.50 and br <= 0.55

@rule("Focus (Minor)")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy")); m = _mode(s.get("mode"))
    return 80 <= bpm <= 110 and e <= 0.55 and m == "minor"

@rule("Coffeehouse")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy")); br = _num(s.get("brightness"))
    m = _mode(s.get("mode"))
    return 70 <= bpm <= 110 and e <= 0.60 and br <= 0.55 and m in {"major","unknown"}

@rule("Chill")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    return bpm <= 90 and e <= 0.45

@rule("Daylight Pop")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); br = _num(s.get("brightness")); m = _mode(s.get("mode"))
    return 95 <= bpm <= 125 and br >= 0.65 and m in {"major","unknown"}

@rule("Night Drive")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); br = _num(s.get("brightness")); e = _num(s.get("energy"))
    return 90 <= bpm <= 120 and br <= 0.45 and 0.45 <= e <= 0.75

@rule("Ballads")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    return bpm < 75 and e <= 0.35

@rule("Acoustic / Mellow")
def _(s: Dict) -> bool:
    br = _num(s.get("brightness")); e = _num(s.get("energy"))
    return br <= 0.45 and e <= 0.55

# --- 3) Urbanos por tempo (sin forzar género específico) ---
@rule("Urban 85–100")
def _(s: Dict) -> bool:
    bpm = _num(s.get("bpm")); e = _num(s.get("energy"))
    band = tempo_band(bpm)
    return band == "urban85_100" and 0.45 <= e <= 0.80

# --- 4) Fallback ---
@rule("Misc")
def _(s: Dict) -> bool:
    # Si no hay BPM pero energy alto/bajo, decide por energía
    bpm = _num(s.get("bpm"))
    e = _num(s.get("energy"))
    if bpm <= 0:
        if e >= 0.70: return True  # podría ser "Workout" pero sin BPM preferimos no afirmar
        if e <= 0.40: return True  # ambiente suave
    # Ninguna regla coincidió
    return True


def pick_playlist(song: Dict) -> str:
    """
    Devuelve el nombre de la playlist según la primera regla que coincida.
    """
    for r in RULES:
        try:
            if r["pred"](song):
                return str(r["name"])
        except Exception:
            # Si una regla falla por datos malformados, se ignora y sigue
            continue
    return "Misc"
