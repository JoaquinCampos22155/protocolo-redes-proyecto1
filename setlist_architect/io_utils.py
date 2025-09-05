import logging
from pathlib import Path
from typing import Dict, List
import pandas as pd

logger = logging.getLogger("setlist_architect.io_utils")

REQUIRED_COLS = ["path", "title", "artist", "duration", "bpm", "key", "mode", "energy", "brightness"]


def _ensure_parent(path: Path):
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)


def _sanitize_text(val):
    """Evita que Excel interprete fórmulas; normaliza a str."""
    if val is None:
        return None
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@"):
        # Prefijo seguro para Excel; visible como texto
        return "'" + s
    return s


def export_csv(rows: List[Dict], csv_path: str) -> int:
    """
    Exporta filas (tracks) a CSV. Retorna el número de registros.
    - Encoding utf-8-sig (amigable con Excel en Windows)
    - Dedup por 'path'
    - Coerción de tipos y redondeo suave
    """
    if not rows:
        raise ValueError("No hay filas para exportar")

    p = Path(csv_path)
    _ensure_parent(p)

    # Normaliza/recorta columnas esperadas
    norm_rows: List[Dict] = []
    for r in rows:
        row = {c: r.get(c) for c in REQUIRED_COLS}
        # Sanea texto para Excel
        row["path"] = _sanitize_text(row.get("path"))
        row["title"] = _sanitize_text(row.get("title"))
        row["artist"] = _sanitize_text(row.get("artist"))
        row["key"] = _sanitize_text(row.get("key"))
        row["mode"] = _sanitize_text(row.get("mode"))
        norm_rows.append(row)

    df = pd.DataFrame(norm_rows, columns=REQUIRED_COLS)

    # Dedup por path (conserva primer aparición)
    if "path" in df.columns:
        before = len(df)
        df = df.drop_duplicates(subset=["path"], keep="first")
        dropped = before - len(df)
        if dropped > 0:
            logger.info("export_csv: deduplicadas %d filas por 'path'", dropped)

    # Coerción y redondeo ligero
    for col in ["duration", "bpm", "energy", "brightness"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["duration"] = df["duration"].round(3)
    df["bpm"] = df["bpm"].round(2)
    df["energy"] = df["energy"].round(3)
    df["brightness"] = df["brightness"].round(3)

    # Exporta (utf-8-sig para mejor compat con Excel)
    df.to_csv(p, index=False, encoding="utf-8-sig")
    logger.info("CSV exportado: %s (%d filas)", p, len(df))
    return int(len(df))
