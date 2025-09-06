# setlist-architect-mcp

Servidor **MCP** local (por **STDIO**) para gestionar canciones y playlists con:
- **Búsqueda web** (iTunes Search API) y **scraping de BPM/clave** (SongBPM / Tunebat / Musicstax).
- **Extracción de features de audio** (librosa): `bpm`, `key`, `mode`, `energy`, `brightness`.
- **Heurística rica** para clasificar automáticamente cada canción en playlists.
- **Exportación a XLSX** (canción, bpm).
- **Estado 100% en memoria** por **workspace** con TTL (sin base de datos).

> **Requiere conexión a Internet** para su mejor funcionamiento  
> (búsqueda/preview y scrapers). Sin red, funciona en modo **sintético** para no romper el flujo.

---

## Estructura
server.py     # Servidor MCP (JSON-RPC 2.0 via STDIO)
tools.py      # Tools MCP: add_song, list_playlists, get_playlist, export_playlist, clear_library
state.py      # Estado en memoria (workspaces con TTL; helpers opcionales)
heuristics.py # Catálogo de playlists + reglas de clasificación
scraper.py    # Proveedor web (iTunes) + scrapers de BPM/clave + descarga de preview
features.py   # Extracción de features de audio con librosa

---

## Requisitos

- **Python 3.9+** (recomendado 3.10+)
- Paquetes Python (ver `requirements.txt`)
- **FFmpeg** en el sistema (para reproducir/decodificar `.m4a`):
  - macOS: `brew install ffmpeg`
  - Ubuntu/Debian: `sudo apt-get update && sudo apt-get install -y ffmpeg libsndfile1`
  - Windows (PowerShell admin): `winget install Gyan.FFmpeg`  
    (alternativas: Chocolatey `choco install ffmpeg`, Scoop `scoop install ffmpeg`)

> Si te falla la carga de audio, asegúrate de tener **FFmpeg** y, en Linux, **libsndfile** (`libsndfile1`).

---

## Instalación (venv recomendado)

```bash
# 1) Crear entorno virtual
py -3.12 venv .venv
# 2) Activar
#   - Windows PowerShell:
venv\Scripts\Activate.ps1

# 3) Actualizar pip y wheel
python -m pip install -U pip wheel setuptools

# 4) Instalar dependencias
pip install -r requirements.txt
Ejecutar el servidor MCP
bashpython server.py
El servidor:

lee JSON-RPC 2.0 por STDIO,
soporte de entrada por línea única o con cabeceras Content-Length (estilo LSP/MCP),
no abre sockets ni puertos — el host (tu chatbot) lo lanza como proceso hijo.

Probar rápido (JSON por línea)
En una terminal con el servidor activo, envía:
json{"jsonrpc":"2.0","id":1,"method":"tools/list"}
Respuesta esperada (resumen):
json{"jsonrpc":"2.0","id":1,"result":{"tools":[{"name":"add_song",...}, ...]}}
Llamar a una tool:
json{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"list_playlists","arguments":{"workspace":"demo"}}}
Añadir una canción:
json{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{
  "name":"add_song",
  "arguments":{"title":"One More Time","artists":"Daft Punk","workspace":"demo"}
}}
Si hay ambigüedad, el server responde:
json{"status":"needs_confirmation","candidates":[...],"message":"..."}
Repite add_song con candidate_index o candidate_id:
json{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{
  "name":"add_song",
  "arguments":{"title":"One More Time","artists":"Daft Punk","workspace":"demo","candidate_index":0}
}}
Exportar una playlist:
json{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{
  "name":"export_playlist",
  "arguments":{"name":"Workout","workspace":"demo"}
}}
Respuesta:
json{"uri":"file:///C:/.../playlist_workout_xxxxx.xlsx","rows":N}
Limpiar librería (conserva nombres de playlists):
json{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{
  "name":"clear_library","arguments":{"workspace":"demo"}
}}
Integración como MCP server en tu chatbot/host

Método de descubrimiento: tools/list
Invocación: tools/call con { "name": "<tool>", "arguments": { ... } }

Tools expuestas y esquemas de entrada:
add_song
json{"title": string REQUIRED, "artists": string?, "workspace": string?, "candidate_index": int?, "candidate_id": string?}
list_playlists
json{"workspace": string?}
get_playlist
json{"name": string REQUIRED, "workspace": string?}
export_playlist
json{"name": string REQUIRED, "workspace": string?}
clear_library
json{"workspace": string?}
Respuestas típicas
add_song:
OK:
json{"status":"ok","chosen":{...,"playlist":"..."}}
Confirmación:
json{"status":"needs_confirmation","candidates":[...],"message":"..."}
Heurística de playlists
heuristics.py define:

el catálogo de playlists iniciales (ej.: House / Club, Rave 130–140, Lo-Fi / Study, Workout, Chill, Urban 85–100, Misc…),
reglas deterministas (ordenadas por prioridad) que asignan cada canción según bpm, energy, brightness, mode.

Puedes editar o añadir reglas nuevas sin tocar el resto del servidor.
Estado en memoria y workspaces

El servidor no usa base de datos.
Cada workspace mantiene su library y playlists.
TTL de inactividad (por defecto 1 hora); la purga ocurre on-demand al acceder.
clear_library vacía canciones y asociaciones pero conserva los nombres de playlists.

Cómo se calculan los features
Scraper: normaliza title/artist, intenta duration_sec (iTunes), y puede raspar BPM/Key (SongBPM/Tunebat/Musicstax).
features.py (librosa):

bpm: librosa.beat.tempo (plegado a 50–220 aprox. para evitar dobles/medias)
key/mode: cromas + perfiles Krumhansl (aproximado)
energy: RMS normalizado (0–1, robusto con percentil 95)
brightness: centroide espectral / Nyquist (0–1)

Si no hay preview o falla la decodificación, el módulo devuelve valores seguros (None/unknown) y la heurística sigue funcionando.
Consejos de uso y buenas prácticas

Internet: recomendado; sin red, search_and_pick devuelve candidato synthetic (sin preview).
FFmpeg: asegúrate que ffmpeg esté en PATH para .m4a.
Límites (configurables en state.py):

MAX_WORKSPACES, MAX_SONGS_PER_WS, MAX_PLAYLISTS_PER_WS


Logs: este server no loguea por sí mismo; se recomienda log de solicitudes/respuestas en el host (tu chatbot) para auditoría del proyecto.

Troubleshooting

openpyxl no instalado → pip install openpyxl
librosa/soundfile falla:

Linux: sudo apt-get install libsndfile1
Verifica pip show librosa soundfile audioread


No se puede leer .m4a:

Instala FFmpeg (ver arriba) y reinicia tu terminal.


SSL/Red (timeouts) al scrapear:

Prueba de nuevo; las fuentes open-web pueden rate-limitar.
La tool te devolverá needs_confirmation o candidato synthetic.


BPM detectado "doble/mitad":

La extracción pliega a 50–220. La heurística también usa energy/brightness para compensar.