# src/setlist_architect/setlist_logic.py
from __future__ import annotations
from typing import List, Dict, Any
import math

CIRCLE_MAJOR = ["C","G","D","A","E","B","F#","C#","G#","D#","A#","F"]
CIRCLE_MINOR = ["Am","Em","Bm","F#m","C#m","G#m","D#m","A#m","Fm","Cm","Gm","Dm"]

def _key_index(k: str) -> int:
    if k in CIRCLE_MAJOR: return CIRCLE_MAJOR.index(k)
    if k in CIRCLE_MINOR: return CIRCLE_MINOR.index(k)
    return -1

def _key_distance(a: str, b: str) -> int:
    ia, ib = _key_index(a), _key_index(b)
    if ia < 0 or ib < 0:  # claves desconocidas → penalización neutral
        return 2
    # Distancia mínima en círculo (mod 12)
    return min((ib-ia) % 12, (ia-ib) % 12)

def _transition_cost(a: Dict[str,Any], b: Dict[str,Any], prefer_key_neighbors: bool, max_gap_bpm: float) -> float:
    # Penalizar saltos grandes de BPM y levemente claves “lejanas”
    bpm_gap = abs((a.get("bpm") or 0) - (b.get("bpm") or 0))
    key_gap = _key_distance(a.get("key",""), b.get("key",""))
    cost = bpm_gap
    if prefer_key_neighbors:
        cost += 0.6 * key_gap
    # Fuerte penal si excede max_gap_bpm
    if max_gap_bpm and bpm_gap > max_gap_bpm:
        cost += 5.0
    return cost

def _greedy_path(tracks: List[Dict[str,Any]], prefer_key_neighbors: bool, max_gap_bpm: float) -> List[Dict[str,Any]]:
    # Arranca desde la pista de menor “energía” (o BPM si no hay energía)
    def score_start(t): return (t.get("energy") or 0, t.get("bpm") or 0)
    remaining = [t for t in tracks if "error" not in t]
    if not remaining:
        return []
    path = [min(remaining, key=score_start)]
    remaining.remove(path[0])
    while remaining:
        last = path[-1]
        nxt = min(remaining, key=lambda x: _transition_cost(last, x, prefer_key_neighbors, max_gap_bpm))
        path.append(nxt)
        remaining.remove(nxt)
    return path

def suggest_order(tracks: List[Dict[str,Any]], curve: str="rampa",
                  max_gap_bpm: float=6, prefer_key_neighbors: bool=True) -> List[Dict[str,Any]]:
    if not tracks:
        return []

    ordered = _greedy_path(tracks, prefer_key_neighbors, max_gap_bpm)

    if curve == "rampa":
        # Ya queda como rampa (crece en “comodidad” de transición)
        pass
    elif curve == "ola":
        # Convierte la secuencia en una “ola” simple: alterna bloques creciendo y decreciendo
        half = len(ordered)//2
        first = ordered[:half]
        second = list(reversed(ordered[half:]))
        # Intercalado simple
        mixed = []
        for i in range(max(len(first), len(second))):
            if i < len(first): mixed.append(first[i])
            if i < len(second): mixed.append(second[i])
        ordered = mixed

    # Anexa razones simples de transición
    with_reasons = []
    for i, t in enumerate(ordered):
        if i == 0:
            with_reasons.append({**t, "transition_note": "Inicio"})
        else:
            prev = ordered[i-1]
            gap = abs((t.get("bpm") or 0) - (prev.get("bpm") or 0))
            key_gap = _key_distance(prev.get("key",""), t.get("key",""))
            note = f"ΔBPM={gap:.1f}; ΔKey≈{key_gap}"
            if max_gap_bpm and gap > max_gap_bpm:
                note += " (salto grande)"
            with_reasons.append({**t, "transition_note": note})
    return with_reasons
