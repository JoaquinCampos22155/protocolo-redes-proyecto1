# src/setlist_architect/server.py
import sys, json, traceback
from typing import Any, Dict

from .audio_analyzer import batch_analyze_folder
from .setlist_logic import suggest_order
from .io_utils import export_setlist_csv

STATE: Dict[str, Any] = {
    "tracks": [],        # última tabla analizada
    "suggestion": []     # último orden sugerido
}

TOOLS = [
    {
        "name": "batch_analyze",
        "description": "Analiza una carpeta con .mp3/.wav y devuelve tabla {path,title,bpm,key,energy,duration_s}.",
        "parameters": {
            "type": "object",
            "properties": {
                "folder": {"type": "string", "description": "Ruta a la carpeta con audio"}
            },
            "required": ["folder"]
        }
    },
    {
        "name": "suggest_setlist",
        "description": "Sugiere un orden (rampa u ola) respetando saltos de BPM y cercanía tonal.",
        "parameters": {
            "type": "object",
            "properties": {
                "curve": {"type": "string", "enum": ["rampa", "ola"], "default": "rampa"},
                "max_gap_bpm": {"type": "number", "default": 6},
                "prefer_key_neighbors": {"type": "boolean", "default": True}
            }
        }
    },
    {
        "name": "export_setlist",
        "description": "Exporta el último setlist sugerido a CSV.",
        "parameters": {
            "type": "object",
            "properties": {
                "csv_path": {"type": "string", "description": "Ruta del archivo CSV de salida"}
            },
            "required": ["csv_path"]
        }
    }
]

def rpc_result(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}

def rpc_error(id_, code=-32603, message="Internal error", data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}

def handle_initialize(_params):
    return {
        "protocol": "mcp/1.0",
        "serverInfo": {"name": "setlist-architect", "version": "0.1.0"},
        "capabilities": {"tools": True}
    }

def handle_tools_list(_params):
    return {"tools": TOOLS}

def handle_tools_call(params):
    name = params.get("name")
    args = params.get("arguments", {}) or {}

    if name == "batch_analyze":
        folder = args["folder"]
        tracks = batch_analyze_folder(folder)
        STATE["tracks"] = tracks
        STATE["suggestion"] = []
        return {"tracks": tracks}

    if name == "suggest_setlist":
        if not STATE["tracks"]:
            return {"warning": "Primero llama batch_analyze(folder).", "suggestion": []}
        curve = args.get("curve", "rampa")
        max_gap_bpm = args.get("max_gap_bpm", 6)
        prefer_key_neighbors = args.get("prefer_key_neighbors", True)
        suggestion = suggest_order(
            STATE["tracks"], curve=curve,
            max_gap_bpm=max_gap_bpm,
            prefer_key_neighbors=prefer_key_neighbors
        )
        STATE["suggestion"] = suggestion
        return {"suggestion": suggestion}

    if name == "export_setlist":
        if not STATE["suggestion"]:
            return {"warning": "No hay sugerencia previa. Llama suggest_setlist()."}
        csv_path = args["csv_path"]
        export_setlist_csv(csv_path, STATE["suggestion"])
        return {"ok": True, "csv_path": csv_path}

    return {"warning": f"Herramienta desconocida: {name}"}

HANDLERS = {
    "initialize": handle_initialize,
    "tools/list": handle_tools_list,
    "tools/call": handle_tools_call,
}

def main():
    # Bucle por STDIN/STDOUT (un mensaje JSON por línea)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            id_ = req.get("id")
            method = req.get("method")
            params = req.get("params", {}) or {}

            handler = HANDLERS.get(method)
            if not handler:
                sys.stdout.write(json.dumps(rpc_error(id_, -32601, f"Method not found: {method}")) + "\n")
                sys.stdout.flush()
                continue

            result = handler(params)
            sys.stdout.write(json.dumps(rpc_result(id_, result)) + "\n")
            sys.stdout.flush()
        except Exception as e:
            tb = traceback.format_exc()
            sys.stdout.write(json.dumps(rpc_error(req.get("id"), -32603, str(e), {"traceback": tb})) + "\n")
            sys.stdout.flush()

if __name__ == "__main__":
    main()
