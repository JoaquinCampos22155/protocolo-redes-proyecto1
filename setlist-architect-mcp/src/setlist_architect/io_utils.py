# src/setlist_architect/io_utils.py
from __future__ import annotations
from typing import List, Dict, Any
import pandas as pd

def export_setlist_csv(csv_path: str, suggestion: List[Dict[str,Any]]) -> None:
    cols = ["order","title","bpm","key","energy","duration_s","transition_note","path"]
    rows = []
    for i, t in enumerate(suggestion, start=1):
        rows.append({
            "order": i,
            "title": t.get("title"),
            "bpm": t.get("bpm"),
            "key": t.get("key"),
            "energy": t.get("energy"),
            "duration_s": t.get("duration_s"),
            "transition_note": t.get("transition_note"),
            "path": t.get("path"),
        })
    df = pd.DataFrame(rows, columns=cols)
    df.to_csv(csv_path, index=False, encoding="utf-8")
