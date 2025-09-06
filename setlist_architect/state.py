# state.py
"""
Estado en memoria para setlist-architect-mcp (sin base de datos).
- Aísla estado por 'workspace' (sesión).
- TTL por inactividad (se purga al acceder, sin tareas de fondo obligatorias).
- Seguro para concurrencia (asyncio.Lock).
- Compatible con el patrón actual de tools:
    ws = await STORE.get_ws("mi_ws")
    ws["library"].append(song)
    ws["playlists"]["Workout"].append(song_id)
- Ofrece helpers opcionales (add_song/move_song/remove_song/metrics) si se
  prefiere no mutar el dict directamente.
"""

from __future__ import annotations
import time, re, asyncio
from typing import Dict, List, Optional, Tuple, Any

# --- Configuración general ---
WORKSPACE_TTL_SEC: int = 60 * 60        # 1 hora sin uso => purge
MAX_WORKSPACES: int = 500               # límite de workspaces en memoria
MAX_SONGS_PER_WS: int = 10000           # límite para proteger memoria
MAX_PLAYLISTS_PER_WS: int = 200         # límite razonable

# Intentamos obtener las playlists desde heuristics; si falla, usamos fallback
try:
    import heuristics as _heur
    DEFAULT_PLAYLISTS: List[str] = list(_heur.initial_playlists())  # type: ignore
    if not DEFAULT_PLAYLISTS:
        DEFAULT_PLAYLISTS = ["Workout","Focus (Minor)","Chill","Party",
                             "Daylight Pop","House / Club","Lo-Fi / Study",
                             "Urban 85–100","Misc"]
except Exception:
    DEFAULT_PLAYLISTS = ["Workout","Focus (Minor)","Chill","Party",
                         "Daylight Pop","House / Club","Lo-Fi / Study",
                         "Urban 85–100","Misc"]

# Tipos “informales” (dicts)
Song = Dict[str, Any]
WorkspaceData = Dict[str, Any]  # {"library":[Song], "playlists":{name:[song_id]}, "last": ts}


def _now() -> float:
    return time.time()

def _sanitize_ws_name(name: str) -> str:
    """
    Sanitiza un nombre de workspace:
      - trim
      - colapsa espacios
      - solo permite [A-Za-z0-9._- ] (espacio simple)
      - longitud máx 80
    """
    n = (name or "").strip()
    n = re.sub(r"\s+", " ", n)
    if not n:
        return "default"
    n = re.sub(r"[^A-Za-z0-9._\- ]+", "_", n)
    return n[:80] or "default"


class InMemoryStore:
    def __init__(self):
        self._lock = asyncio.Lock()
        # workspace_id -> WorkspaceData
        self._ws: Dict[str, WorkspaceData] = {}

    # ---------- Internos básicos ----------
    def _new_ws(self) -> WorkspaceData:
        return {
            "library": [],
            "playlists": {p: [] for p in DEFAULT_PLAYLISTS},
            "last": _now()
        }

    async def _ensure_ws(self, ws: str) -> None:
        if ws not in self._ws:
            if len(self._ws) >= MAX_WORKSPACES:
                # Política simple: purgar el más viejo y crear
                oldest = min(self._ws.items(), key=lambda kv: kv[1].get("last", 0.0))[0]
                del self._ws[oldest]
            self._ws[ws] = self._new_ws()

    async def _touch(self, ws: str) -> None:
        self._ws[ws]["last"] = _now()

    async def _sweep(self) -> None:
        now = _now()
        expired = [k for k, v in self._ws.items() if now - v.get("last", 0.0) > WORKSPACE_TTL_SEC]
        for k in expired:
            del self._ws[k]

    # ---------- API principal ----------
    async def get_ws(self, ws: str) -> WorkspaceData:
        """
        Devuelve la estructura mutable del workspace.
        IMPORTANTE: es la *misma referencia* interna para compatibilidad
        con tools.py actual. Si necesitas inmutabilidad, usa get_ws_copy().
        """
        safe = _sanitize_ws_name(ws)
        async with self._lock:
            await self._sweep()
            await self._ensure_ws(safe)
            await self._touch(safe)
            return self._ws[safe]

    async def get_ws_copy(self, ws: str) -> WorkspaceData:
        """
        Devuelve una copia superficial (shallow copy) del workspace.
        Útil si no quieres exponer la referencia real.
        """
        base = await self.get_ws(ws)
        # shallow copy suficientes para lectura
        lib = list(base["library"])
        pls = {k: list(v) for k, v in base["playlists"].items()}
        return {"library": lib, "playlists": pls, "last": base.get("last", _now())}

    async def list_workspaces(self) -> List[Dict[str, Any]]:
        """Lista workspaces con tamaño de library y #playlists."""
        async with self._lock:
            await self._sweep()
            out = []
            for k, v in self._ws.items():
                out.append({
                    "workspace": k,
                    "songs": len(v.get("library", [])),
                    "playlists": len(v.get("playlists", {})),
                    "last": v.get("last", 0.0),
                })
            return out

    # ---------- Helpers de playlists/canciones (opcionales) ----------
    async def ensure_playlist(self, ws: str, name: str) -> None:
        w = await self.get_ws(ws)
        pls = w["playlists"]
        if name not in pls:
            if len(pls) >= MAX_PLAYLISTS_PER_WS:
                raise ValueError("Max playlists per workspace reached")
            pls[name] = []

    async def add_song(self, ws: str, song: Song, playlist: Optional[str] = None) -> Song:
        """
        Añade una canción a library y, si se indica, al playlist.
        Retorna la canción (tal cual entró).
        Asume que song tiene 'song_id' único.
        """
        w = await self.get_ws(ws)
        lib: List[Song] = w["library"]

        if len(lib) >= MAX_SONGS_PER_WS:
            raise ValueError("Max songs per workspace reached")

        # Evitar duplicados exactos por song_id
        sid = str(song.get("song_id") or "")
        if sid and any(s.get("song_id") == sid for s in lib):
            # si ya existe, no duplicar
            pass
        else:
            lib.append(song)

        if playlist:
            await self.ensure_playlist(ws, playlist)
            w["playlists"][playlist].append(sid)

        return song

    async def move_song(self, ws: str, song_id: str, new_playlist: str) -> bool:
        """
        Quita song_id de todas las playlists y lo añade a new_playlist.
        Retorna True si lo encontró, False si no existe.
        """
        w = await self.get_ws(ws)
        found = False
        for pl, ids in w["playlists"].items():
            if song_id in ids:
                ids[:] = [x for x in ids if x != song_id]
                found = True
        await self.ensure_playlist(ws, new_playlist)
        w["playlists"][new_playlist].append(song_id)
        return found

    async def remove_song(self, ws: str, song_id: str) -> bool:
        """
        Elimina la canción de library y de todas las playlists.
        True si eliminó algo.
        """
        w = await self.get_ws(ws)
        lib: List[Song] = w["library"]
        n0 = len(lib)
        lib[:] = [s for s in lib if str(s.get("song_id")) != str(song_id)]
        removed = len(lib) != n0

        for pl, ids in w["playlists"].items():
            if song_id in ids:
                w["playlists"][pl] = [x for x in ids if x != song_id]
                removed = True or removed
        return removed

    async def clear_library(self, ws: str, keep_playlists: bool = True) -> Dict[str, int]:
        """
        Vacía canciones (y opcionalmente playlists).
        Por defecto conserva las playlists (vacías).
        """
        w = await self.get_ws(ws)
        removed = len(w["library"])
        w["library"].clear()

        if keep_playlists:
            affected = 0
            for k in list(w["playlists"].keys()):
                if w["playlists"][k]:
                    affected += 1
                w["playlists"][k] = []
        else:
            w["playlists"] = {p: [] for p in DEFAULT_PLAYLISTS}
            affected = len(DEFAULT_PLAYLISTS)

        return {"removed_songs": removed, "playlists_affected": affected}

    async def metrics(self, ws: str) -> Dict[str, Any]:
        """
        Métricas rápidas del workspace actual.
        """
        w = await self.get_ws(ws)
        lib = w["library"]
        pls = w["playlists"]
        return {
            "songs": len(lib),
            "playlists": {k: len(v) for k, v in pls.items()},
            "last": w.get("last", 0.0),
        }

    async def sanity_check(self, ws: str) -> Dict[str, Any]:
        """
        Repara integridad básica:
        - Elimina IDs de playlists que no estén en library.
        - Crea playlists faltantes del set por defecto (no borra extra).
        """
        w = await self.get_ws(ws)
        lib_ids = {str(s.get("song_id")) for s in w["library"] if s.get("song_id")}
        pls = w["playlists"]

        # Asegurar playlists base
        for p in DEFAULT_PLAYLISTS:
            pls.setdefault(p, [])

        # Quitar IDs colgantes
        fixed = 0
        for pl_name, ids in pls.items():
            new_ids = [i for i in ids if i in lib_ids]
            if len(new_ids) != len(ids):
                fixed += (len(ids) - len(new_ids))
                pls[pl_name] = new_ids

        return {"dangling_ids_removed": fixed, "playlists": len(pls), "songs": len(w["library"])}

    # ---------- Admin global ----------
    async def clear_all(self) -> int:
        """Elimina todos los workspaces."""
        async with self._lock:
            n = len(self._ws)
            self._ws.clear()
            return n


# Instancia única (singleton) para uso en tools/server
STORE = InMemoryStore()

def pick_workspace(args: dict) -> str:
    """
    Resuelve el nombre de workspace desde los argumentos de la tool.
    """
    raw = (args.get("workspace") or "default")
    return _sanitize_ws_name(str(raw))
