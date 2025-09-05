import logging
import os
import threading
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP

from .audio_features import analyze_file
from .setlist_logic import classify_playlists
from .io_utils import export_csv

# ---------------- Logging global ----------------
LOG_LEVEL = os.getenv("SETLIST_LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="[%(levelname)s] %(asctime)s | %(name)s:%(lineno)d | %(message)s",
)
logger = logging.getLogger("setlist_architect.server")

# ---------------- MCP Server ----------------
mcp = FastMCP("setlist-architect")

# ---------------- Estado del servidor (en memoria) ----------------
_STATE: Dict[str, Any] = {
    "tracks": [],     # lista de dicts con features
    "playlists": {},  # nombre -> lista de rows
    "by_path": {},    # path -> row
}
_LOCK = threading.Lock()


def _add_to_playlists(row: Dict, playlists: List[str]) -> None:
    """Inserta row en las playlists dadas (evita duplicados por path)."""
    for pl in playlists:
        lst = _STATE["playlists"].setdefault(pl, [])
        if not any(r.get("path") == row.get("path") for r in lst):
            lst.append(row)


def _remove_from_all_playlists(path: str) -> None:
    """Saca una pista (por path) de todas las playlists."""
    for pl, lst in _STATE["playlists"].items():
        _STATE["playlists"][pl] = [r for r in lst if r.get("path") != path]


def _upsert_track(row: Dict) -> None:
    """Inserta o actualiza la fila en _STATE['tracks'] y _STATE['by_path']."""
    path = row.get("path")
    for i, r in enumerate(_STATE["tracks"]):
        if r.get("path") == path:
            _STATE["tracks"][i] = row
            break
    else:
        _STATE["tracks"].append(row)
    _STATE["by_path"][path] = row


@mcp.tool()
async def add_song(path: str) -> Dict[str, Any]:
    """
    Analiza una canción (MP3/WAV/FLAC/M4A/OGG) y devuelve:
    - track: features calculadas (bpm, key/mode, energy, brightness, etc.)
    - playlists: etiquetas asignadas por heurística multi-label
    """
    try:
        logger.info("add_song: %s", path)
        row = analyze_file(path)
        playlists = classify_playlists(row)

        with _LOCK:
            # si ya existía, sácala de playlists y vuelve a clasificar
            _remove_from_all_playlists(row["path"])
            _upsert_track(row)
            _add_to_playlists(row, playlists)

        return {"track": row, "playlists": playlists}
    except Exception as e:
        logger.exception("add_song error: %s", e)
        return {"error": f"{type(e).__name__}: {e}"}


@mcp.tool()
async def list_playlists() -> Dict[str, Any]:
    """Lista las playlists disponibles y el número de pistas en cada una."""
    with _LOCK:
        out = [{"name": k, "count": len(v)} for k, v in sorted(_STATE["playlists"].items())]
    return {"playlists": out}


@mcp.tool()
async def get_playlist(name: str) -> Dict[str, Any]:
    """Devuelve las pistas de una playlist por nombre exacto."""
    with _LOCK:
        rows = list(_STATE["playlists"].get(name, []))
    return {"name": name, "tracks": rows, "count": len(rows)}


@mcp.tool()
async def export_playlist(name: str, csv_path: str) -> Dict[str, Any]:
    """Exporta una playlist a CSV en la ruta indicada."""
    try:
        with _LOCK:
            rows = list(_STATE["playlists"].get(name, []))
        if not rows:
            return {"error": f"Playlist vacía o no existe: {name}"}
        n = export_csv(rows, csv_path)
        return {"playlist": name, "csv_path": csv_path, "rows": n}
    except Exception as e:
        logger.exception("export_playlist error: %s", e)
        return {"error": f"{type(e).__name__}: {e}"}


@mcp.tool()
async def clear_library() -> Dict[str, Any]:
    """Limpia todo el estado en memoria (tracks, playlists y by_path)."""
    with _LOCK:
        _STATE["tracks"].clear()
        _STATE["playlists"].clear()
        _STATE["by_path"].clear()
    return {"ok": True}


if __name__ == "__main__":
    # stdio (Claude Desktop / hosts MCP)
    logger.info("Arrancando servidor MCP (FastMCP, stdio)")
    mcp.run(transport="stdio")
