# tests/test_setlist_logic.py
import math
from setlist_architect.setlist_logic import key_distance, suggest_rampa

ROWS = [
    {"path":"a","title":None,"artist":None,"duration":10,"bpm":120,"key":"Am","energy":0.2},
    {"path":"b","title":None,"artist":None,"duration":10,"bpm":123,"key":"C","energy":0.5},
    {"path":"c","title":None,"artist":None,"duration":10,"bpm":126,"key":"G","energy":0.8},
]

def test_key_distance_basics():
    assert key_distance("C", "C") == 0.0
    assert key_distance("C", "G") == 5.0  
    assert key_distance("C", "Gm") == 5.5 

def test_suggest_rampa_len():
    order, notes = suggest_rampa(ROWS, max_gap_bpm=6)
    assert len(order) == len(ROWS)
    assert isinstance(notes, str) and "Tracks:" in notes