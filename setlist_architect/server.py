# server.py
"""
Servidor MCP minimalista por STDIO (JSON-RPC 2.0) para setlist-architect-mcp.
- Soporta dos formatos de transporte de entrada:
    1) JSON por línea (newline-delimited)
    2) Encabezados 'Content-Length' estilo LSP/MCP
- Responde en el mismo formato que recibió cada solicitud.
- Métodos expuestos:
    - tools/list
    - tools/call  (params: { "name": str, "arguments": dict })
    - ping        (debug rápido)
"""

from __future__ import annotations
import sys, os, json, asyncio, traceback
from typing import Dict, Any, Optional, Tuple

# Importa las tools del proyecto (en raíz)
from tools import (
    add_song,
    list_playlists,
    get_playlist,
    export_playlist,
    clear_library,
)

JSONRPC_VERSION = "2.0"

# --------- Especificación de tools (descubrimiento) ---------
TOOLS_SPEC: Dict[str, Dict[str, Any]] = {
    "add_song": {
        "name": "add_song",
        "description": "Busca, extrae features y agrega a playlist por heurística.",
        "input_schema": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "title": {"type": "string"},
                "artists": {"type": "string"},
                "workspace": {"type": "string"},
                "candidate_index": {"type": "integer"},
                "candidate_id": {"type": "string"},
            },
        },
    },
    "list_playlists": {
        "name": "list_playlists",
        "description": "Lista playlists del workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "workspace": {"type": "string"}
            },
        },
    },
    "get_playlist": {
        "name": "get_playlist",
        "description": "Devuelve canciones y metadatos de una playlist.",
        "input_schema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string"},
                "workspace": {"type": "string"},
            },
        },
    },
    "export_playlist": {
        "name": "export_playlist",
        "description": "Exporta playlist a XLSX (canción,bpm).",
        "input_schema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string"},
                "workspace": {"type": "string"},
            },
        },
    },
    "clear_library": {
        "name": "clear_library",
        "description": "Vacía canciones y asociaciones; conserva nombres de playlists.",
        "input_schema": {
            "type": "object",
            "properties": {
                "workspace": {"type": "string"}
            },
        },
    },
}


# --------- Transporte por STDIO ---------
class TransportMode:
    NEWLINE = "newline"
    LSP = "lsp"  # Content-Length


def _write_response(resp_obj: Dict[str, Any], mode: str) -> None:
    data = json.dumps(resp_obj, ensure_ascii=False)
    if mode == TransportMode.LSP:
        out = f"Content-Length: {len(data.encode('utf-8'))}\r\n\r\n{data}"
        sys.stdout.write(out)
    else:
        # newline-delimited JSON
        sys.stdout.write(data + "\n")
    sys.stdout.flush()


async def _read_message_lsp() -> Optional[Tuple[Dict[str, Any], str]]:
    """
    Lee un mensaje con encabezado Content-Length.
    Devuelve (obj, mode) o None si EOF.
    """
    header_lines = []
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        line = line.decode("utf-8", errors="replace")
        if line in ("\r\n", "\n", ""):
            break
        header_lines.append(line)

    content_length = 0
    for h in header_lines:
        if h.lower().startswith("content-length:"):
            try:
                content_length = int(h.split(":")[1].strip())
            except Exception:
                pass

    if content_length <= 0:
        # Cuerpo vacío: protocolo inválido
        return None

    body = sys.stdin.buffer.read(content_length)
    if not body:
        return None

    try:
        obj = json.loads(body.decode("utf-8"))
        return obj, TransportMode.LSP
    except Exception:
        return None


async def _read_message_newline(first_line: Optional[bytes]) -> Optional[Tuple[Dict[str, Any], str]]:
    """
    Lee un mensaje JSON en una sola línea (newline-delimited).
    Si 'first_line' ya tiene datos, los usa; si no, lee desde stdin.
    """
    if first_line is None:
        line = sys.stdin.buffer.readline()
    else:
        line = first_line

    if not line:
        return None

    try:
        obj = json.loads(line.decode("utf-8"))
        return obj, TransportMode.NEWLINE
    except Exception:
        return None


async def _read_message() -> Optional[Tuple[Dict[str, Any], str]]:
    """
    Intenta leer una solicitud en cualquiera de los dos formatos.
    Heurística:
      - Si la primera línea empieza por "Content-Length:", usa modo LSP.
      - En otro caso, intenta parsear la línea como JSON (newline).
    """
    # Mirar una línea
    pos = sys.stdin.tell() if sys.stdin.seekable() else None
    line = sys.stdin.buffer.readline()
    if not line:
        return None

    # ¿Cabecera LSP?
    if line.strip().lower().startswith(b"content-length:"):
        # Reposicionar para que _read_message_lsp lea el bloque entero
        if pos is not None:
            sys.stdin.seek(pos)
        else:
            # Ya leímos una línea; pero _read_message_lsp espera leer de nuevo.
            # Para compatibilidad, reconstruimos el buffer:
            # Simplificación: procesar la línea como parte de LSP leyendo el resto de headers.
            header = line.decode("utf-8", errors="replace")
            header_lines = [header]
            while True:
                hl = sys.stdin.buffer.readline()
                if not hl:
                    return None
                hl_d = hl.decode("utf-8", errors="replace")
                if hl_d in ("\r\n", "\n", ""):
                    break
                header_lines.append(hl_d)
            # Buscar Content-Length
            content_length = 0
            for h in header_lines:
                if h.lower().startswith("content-length:"):
                    try:
                        content_length = int(h.split(":")[1].strip())
                    except Exception:
                        pass
            if content_length <= 0:
                return None
            body = sys.stdin.buffer.read(content_length)
            if not body:
                return None
            try:
                obj = json.loads(body.decode("utf-8"))
                return obj, TransportMode.LSP
            except Exception:
                return None
        # Si sí era seekable, delegamos:
        return await _read_message_lsp()

    # Si no es Content-Length, probamos newline JSON
    return await _read_message_newline(first_line=line)


# --------- Manejo de métodos ---------
async def handle_request(req: Dict[str, Any]) -> Dict[str, Any]:
    rid = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    try:
        if method == "ping":
            return {"jsonrpc": JSONRPC_VERSION, "id": rid, "result": {"pong": True}}

        if method == "tools/list":
            # Devuelve la lista de tools y sus esquemas de entrada
            result = {"tools": list(TOOLS_SPEC.values())}
            return {"jsonrpc": JSONRPC_VERSION, "id": rid, "result": result}

        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            if not isinstance(name, str) or not name:
                raise ValueError("Missing 'name' in tools/call params")
            if not isinstance(args, dict):
                raise ValueError("'arguments' must be an object")

            if   name == "add_song":        result = await add_song(args)
            elif name == "list_playlists":  result = await list_playlists(args)
            elif name == "get_playlist":    result = await get_playlist(args)
            elif name == "export_playlist": result = await export_playlist(args)
            elif name == "clear_library":   result = await clear_library(args)
            else:
                raise ValueError(f"Tool not found: {name}")

            return {"jsonrpc": JSONRPC_VERSION, "id": rid, "result": result}

        # Método desconocido
        raise ValueError(f"Unknown method: {method}")

    except Exception as e:
        # Error JSON-RPC estándar
        err = {
            "code": -32000,
            "message": str(e),
            "data": {
                "type": e.__class__.__name__,
                "trace": traceback.format_exc(limit=2),
            },
        }
        return {"jsonrpc": JSONRPC_VERSION, "id": rid, "error": err}


async def main() -> None:
    # Bucle principal: leer, manejar, responder, manteniendo el modo del transporte.
    while True:
        msg = await _read_message()
        if msg is None:
            break  # EOF
        req_obj, mode = msg
        if not isinstance(req_obj, dict):
            # Ignora mensajes no-objeto
            continue

        resp = await handle_request(req_obj)
        _write_response(resp, mode)


if __name__ == "__main__":
    # No creamos hilos ni tareas en segundo plano (portabilidad total).
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
