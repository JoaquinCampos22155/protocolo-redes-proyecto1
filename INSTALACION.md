¿Qué es este servidor?

mcp.playlistor es un servidor MCP (JSON-RPC sobre stdio) que expone cinco herramientas para que el chatbot las invoque:

add_song – Busca/valida una canción, completa métricas (bpm, key, energy, brightness, etc.) y la asigna a una playlist por heurística.

list_playlists – Lista todas las playlists disponibles con conteo de canciones.

get_playlist – Devuelve canciones y métricas de una playlist específica.

export_playlist – Exporta una playlist a .xlsx (columnas: canción, bpm).

clear_library – Vacía las canciones de todas las playlists (no elimina las playlists).

Importante: add_song opera en dos pasos: primero devuelve candidatos para confirmación del usuario; luego, con la confirmación, agrega y clasifica.

Requisitos

Sistema operativo: Windows 10+, macOS 12+, o Linux (x86_64).

Python: 3.10 o superior.

Pip / Virtualenv: Recomendado crear entorno virtual.

Git: Para clonar el repositorio.

Opcional (para features avanzadas):

API keys de proveedores musicales si decides habilitar fuentes oficiales (p. ej., Spotify, YouTube). No son obligatorias para la instalación básica.

Clonar e instalar dependencias
# 1) Clonar
git clone https://github.com/tu-usuario/mcp-playlistor.git
cd mcp-playlistor

# 2) Crear entorno virtual
# Linux/macOS:
python3 -m venv .venv
source .venv/bin/activate
# Windows (PowerShell):
# py -3 -m venv .venv
# .\.venv\Scripts\Activate.ps1

# 3) Instalar dependencias
pip install -U pip
pip install -r requirements.txt


Si no existe requirements.txt aún, instala lo mínimo:

pip install pydantic==2.* rich openpyxl


(El proyecto puede añadir más paquetes como sqlite-utils, requests, beautifulsoup4, etc., según la implementación.)

Configuración (variables de entorno)

Crea un archivo .env en la raíz del repo (opcional, pero recomendado):

# .env
MCP_PLAYLISTOR_DB_PATH=./data/playlistor.db
MCP_PLAYLISTOR_EXPORT_DIR=./exports

# Proveedores (OPCIONAL, usar sólo si habilitas APIs oficiales)
# SPOTIFY_CLIENT_ID=...
# SPOTIFY_CLIENT_SECRET=...
# YOUTUBE_API_KEY=...


Si no defines nada, el servidor usará rutas por defecto:

DB en ./data/playlistor.db

Exportaciones en ./exports

Arranque del servidor
# Asegúrate de tener activado el entorno virtual
# Linux/macOS:
python server.py --stdio

# Windows:
# py server.py --stdio


El proceso queda a la espera de mensajes JSON-RPC por stdin/stdout (esto lo gestiona el host/chatbot).

Verificación rápida (sin host)

Si quieres probar el servidor sin el host, crea un archivo scripts/probar_mcp.py con este contenido y ejecútalo. Este script lanza el servidor por subprocess, envía initialize y list_tools, e imprime la respuesta:

# scripts/probar_mcp.py
import json, subprocess, sys, os, tempfile, time

PY = sys.executable
CMD = [PY, "server.py", "--stdio"]

proc = subprocess.Popen(CMD, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def rpc(method, params=None, _id=1):
    msg = {"jsonrpc":"2.0","id":_id,"method":method}
    if params is not None:
        msg["params"] = params
    data = json.dumps(msg) + "\n"
    proc.stdin.write(data); proc.stdin.flush()
    line = proc.stdout.readline()
    return json.loads(line)

try:
    # 1) initialize
    print("→ initialize")
    print(rpc("initialize", {"clientInfo":{"name":"selftest","version":"0.1.0"}}, _id=1))
    # 2) list_tools
    print("→ tools/list")
    print(rpc("tools/list", {}, _id=2))
finally:
    try:
        proc.terminate()
    except Exception:
        pass


Ejecuta:

python scripts/probar_mcp.py


Deberías ver un JSON con info del servidor y la lista de tools.

Conectar con el host/chatbot

Nota: El host (tu chatbot) debe soportar MCP (JSON-RPC por stdio) y tener la capacidad de:

Descubrir el binario/command del servidor.

Realizar initialize, tools/list, y tools/call.

Mostrar al usuario los resultados y manejar el flujo de confirmación de add_song.

1) Registrar el servidor en el host

En el archivo de configuración del host (por ejemplo host.config.json o .yaml), agrega una entrada que indique cómo lanzar este servidor. Ejemplo genérico:

{
  "mcpServers": {
    "playlistor": {
      "command": "python",
      "args": ["server.py", "--stdio"],
      "workingDirectory": "/ruta/absoluta/a/mcp-playlistor"
    }
  }
}


En Windows, puedes usar "command": "py" en lugar de "python".
Asegúrate de que el workingDirectory apunte al repo clonado y que el entorno virtual esté activado si tu host no lo hace automáticamente.

2) Habilitar logs de llamadas

Activa en el host el logging de MCP (requests/responses) para depurar. Si tu host permite una opción (ej. --mcp-log), habilítala. Si no, puedes añadir un logger en tu propio host que capture todas las llamadas y respuestas.

Uso desde el host (ejemplos)

Una vez el host está conectado, podrás invocar herramientas con la sintaxis que se muestra en el UI/CLI del chatbot. Ejemplos de intención:

Añadir canción (paso 1: candidatos)

Run the tool add_song with {"title":"Viva La Vida", "artists":"Coldplay"}


El servidor devolverá NEEDS_CONFIRMATION con una lista de candidates.

Añadir canción (paso 2: confirmar candidato)

Run the tool add_song with {"title":"Viva La Vida", "confirm": true, "candidate_id":"<id_devuelto>"}


Ver playlists

Run the tool list_playlists with {}