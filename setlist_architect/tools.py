# tools.py
"""
Tools MCP para setlist-architect-mcp (sin base de datos).
Expone:
  - add_song
  - list_playlists
  - get_playlist
  - export_playlist
  - clear_library

Convenciones:
  - Todos los métodos aceptan 'workspace?: str' para aislar sesiones.
  - add_song soporta confirmación de candidatos con:
      * candidate_index?: int   (índice en 'candidates')
      * candidate_id?:   str    (si tu scraper incluye un ID)
  - Salidas consistentes con el flujo MCP:
      * {"status":"needs_confirmation", "candidates":[...], "message": "..."}
      * {"status":"ok","chosen": {...}}  en alta exitosa
  - Si una tool falla, se lanza Exception y server.py envolverá en error JSON-RPC.
"""

from __future__ import annotations
import uuid, time, os, tempfile
from typing import Dict, List, Any, Optional

from state import STORE, pick_workspace
from scraper import search_and_pick, download_preview
from features import extract_features
from heuristics import pick_playlist

# ---------------- Utilidades internas ----------------

def _require_arg(args: Dict[str, Any], key: str, kind: str = "string") -> Any:
    if key not in args:
        raise ValueError(f"Missing required argument: '{key}'")
    val = args[key]
    if kind == "string":
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Invalid '{key}': expected non-empty string")
        return val.strip()
    return val

def _index_library(ws: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {str(s.get("song_id")): s for s in ws.get("library", [])}

def _pick_candidate_by_args(candidates: List[Dict[str, Any]],
                            candidate_index: Optional[int],
                            candidate_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if candidate_id:
        for c in candidates:
            if str(c.get("id") or "") == str(candidate_id):
                return c
    if candidate_index is not None:
        try:
            i = int(candidate_index)
            if 0 <= i < len(candidates):
                return candidates[i]
        except Exception:
            pass
    return None


# ---------------- Tools ----------------

async def add_song(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Añade una canción al workspace:
      In:
        - title: str (obligatorio)
        - artists?: str
        - workspace?: str
        - candidate_index?: int  (opcional, para confirmar si había múltiples)
        - candidate_id?: str     (opcional, alternativa a candidate_index)
      Out:
        - status: "ok" | "needs_confirmation"
        - chosen: {...} (si ok)
        - candidates: [...] + message (si needs_confirmation)
    """
    ws_name = pick_workspace(args)
    title: str = _require_arg(args, "title", "string")
    artists: str = str(args.get("artists") or "").strip()
    cand_idx = args.get("candidate_index")
    cand_id = args.get("candidate_id")

    # 1) Buscar candidatos
    candidates: List[Dict[str, Any]] = await search_and_pick(title, artists, return_candidates=True)

    # 1a) Resolver si ya viene una confirmación explícita
    chosen: Optional[Dict[str, Any]] = None
    if len(candidates) == 1:
        chosen = candidates[0]
    else:
        chosen = _pick_candidate_by_args(candidates, cand_idx, cand_id)

    # 1b) Si aún no está resuelto, pedimos confirmación
    if not chosen:
        return {
            "status": "needs_confirmation",
            "candidates": candidates,
            "message": "Se encontraron múltiples coincidencias o ninguna. "
                       "Indica 'candidate_index' o 'candidate_id' en una nueva llamada a add_song."
        }

    # 2) Descarga preview (si hay) + extracción de features
    audio_path = await download_preview(chosen.get("preview_url"))
    try:
        feats = await extract_features(audio_path)
    except Exception as ex:
        # Tolerante a fallos: usa defaults si la extracción falla
        feats = {
            "duration_sec": 0,
            "bpm": None,
            "key": "",
            "mode": "unknown",
            "energy": None,
            "brightness": None,
            "error": f"feature_extraction_failed: {ex}"
        }

    # 3) Construir objeto canción
    song: Dict[str, Any] = {
        "song_id": str(uuid.uuid4()),
        "title": chosen.get("title") or title,
        "artists": chosen.get("artists", artists),
        "duration_sec": feats.get("duration_sec", 0),
        "bpm": feats.get("bpm"),
        "key": feats.get("key", ""),
        "mode": feats.get("mode", "unknown"),
        "energy": feats.get("energy"),
        "brightness": feats.get("brightness"),
        "source_url": chosen.get("source_url", ""),
        "added_at": time.time()
    }

    # 4) Heurística de playlist y persistencia en memoria
    playlist = pick_playlist(song)
    # Puedes usar helpers de STORE, pero mantenemos compatibilidad con tu patrón actual:
    ws = await STORE.get_ws(ws_name)
    ws["library"].append(song)
    if playlist not in ws["playlists"]:
        ws["playlists"][playlist] = []
    ws["playlists"][playlist].append(song["song_id"])

    song["playlist"] = playlist
    return {"status": "ok", "chosen": song}


async def list_playlists(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Lista playlists del workspace con su conteo de canciones.
      In:
        - workspace?: str
      Out:
        - playlists: [{name, count}]
    """
    ws = await STORE.get_ws(pick_workspace(args))
    out = [{"name": n, "count": len(ids)} for n, ids in ws.get("playlists", {}).items()]
    # Orden estable por nombre para UX predecible
    out.sort(key=lambda x: x["name"].lower())
    return {"playlists": out}


async def get_playlist(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Devuelve el contenido de una playlist.
      In:
        - name: str (obligatorio)
        - workspace?: str
      Out:
        - name: str
        - songs: [song...]
    """
    name = _require_arg(args, "name", "string")
    ws = await STORE.get_ws(pick_workspace(args))
    ids = list(ws.get("playlists", {}).get(name, []))
    lib_index = _index_library(ws)
    songs = [lib_index[i] for i in ids if i in lib_index]
    # Ordenar canciones por 'added_at' asc para reproducibilidad
    songs.sort(key=lambda s: float(s.get("added_at", 0.0)))
    return {"name": name, "songs": songs}


async def export_playlist(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Exporta una playlist a XLSX (canción, bpm) en carpeta temporal del SO.
      In:
        - name: str (obligatorio)
        - workspace?: str
      Out:
        - uri: file://... ruta absoluta
        - rows: int (número de canciones exportadas)
    """
    try:
        import openpyxl  # type: ignore
    except Exception:
        raise RuntimeError("openpyxl no está instalado. Instala con: pip install openpyxl")

    name = _require_arg(args, "name", "string")
    ws = await STORE.get_ws(pick_workspace(args))
    ids = list(ws.get("playlists", {}).get(name, []))
    lib_index = _index_library(ws)
    songs = [lib_index[i] for i in ids if i in lib_index]

    wb = openpyxl.Workbook()
    wsx = wb.active
    wsx.title = "playlist"
    wsx.append(["canción", "bpm"])

    for s in songs:
        display = f'{s.get("title","")}'
        artists = s.get("artists", "")
        if artists:
            display += f' — {artists}'
        wsx.append([display, s.get("bpm", "")])

    # Archivo temporal seguro
    prefix = f"playlist_{name.lower().replace(' ', '_')}_"
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".xlsx")
    os.close(fd)
    wb.save(path)

    return {"uri": f"file://{os.path.abspath(path)}", "rows": len(songs)}


async def clear_library(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Vacía canciones y asociaciones del workspace; conserva nombres de playlists.
      In:
        - workspace?: str
      Out:
        - removed_songs: int
        - playlists_affected: int
    """
    # Podemos aprovechar el helper robusto del STORE:
    ws_name = pick_workspace(args)
    result = await STORE.clear_library(ws_name, keep_playlists=True)
    # El helper ya devuelve removed_songs y playlists_affected
    return result
