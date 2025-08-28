# Setlist Architect (MCP local)

Servidor MCP local que analiza tu carpeta de música (MP3/WAV) y sugiere un orden de reproducción que fluye naturalmente, evitando saltos bruscos de tempo (BPM) y respetando compatibilidad tonal y un índice simple de energía.

Inspirado por la idea de un “DJ mood-based” local y offline. No mezcla pistas ni habla: optimiza el orden.

---

## 📁 Estructura
```
setlist-architect-mcp/
├─ README.md
├─ requirements.txt
├─ samples/                   # coloca aquí tus .mp3 / .wav de prueba (no los subas al repo)
└─ src/setlist_architect/
   ├─ server.py               # servidor MCP (JSON-RPC por STDIO)
   ├─ audio_analyzer.py       # BPM, clave aproximada, energía, duración
   ├─ setlist_logic.py        # heurísticas (rampa/ola, límites de salto, cercanía tonal)
   └─ io_utils.py             # exportación a CSV
```

---

## ✅ Requisitos
- Python 3.10+ (recomendado 3.12)  
- FFmpeg (solo si usarás MP3; para WAV no es necesario)  
- Paquetes Python listados en `requirements.txt`  
- Sugerido: usar entorno virtual (.venv) dentro de esta carpeta.  

---

## 🔧 Instalación

### 1) Crear y activar venv

**Windows (PowerShell):**
```powershell
cd setlist-architect-mcp
py -0p
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -V
```

**macOS / Linux (bash/zsh):**
```bash
cd setlist-architect-mcp
python3.12 -m venv .venv || python3 -m venv .venv
source .venv/bin/activate
python -V
```

### 2) Instalar dependencias de Python
```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3) Instalar FFmpeg (solo para MP3)

**Windows (Chocolatey, recomendado):**
```powershell
choco install ffmpeg -y
ffmpeg -version
```

Si aparece error de lock file / acceso denegado:
```powershell
Remove-Item 'C:\ProgramData\chocolatey\lib\c00565a56f0e64a50f2ea5badcb97694d43e0755' -Force
choco install ffmpeg -y
```

**Alternativas:**
- Winget: `winget install Gyan.FFmpeg`  
- Scoop: `scoop install ffmpeg`  
- Portable: descarga FFmpeg portable y agrega `...\ffmpeg\bin` al PATH.  

**macOS (Homebrew):**
```bash
brew install ffmpeg
ffmpeg -version
```

**Debian/Ubuntu:**
```bash
sudo apt-get update && sudo apt-get install -y ffmpeg
ffmpeg -version
```

➡️ **Sin FFmpeg:** usa WAV en `samples/` y funcionará igual.

---

## ▶️ Ejecutar el servidor MCP
```bash
python -m setlist_architect.server
```

---

## 🧪 Flujo de uso con un host MCP
1. Copia 3–10 audios en `setlist-architect-mcp/samples/` (WAV o MP3).  
2. Inicia el servidor:
   ```bash
   python -m setlist_architect.server
   ```
3. Desde tu host MCP, llama:
   - `tools/list`  
   - `tools/call → batch_analyze(folder="samples")`  
   - `tools/call → suggest_setlist(curve="rampa", max_gap_bpm=6)`  
   - `tools/call → export_setlist(csv_path="setlist.csv")`  

---

## 📌 Ejemplos (resumen)

**Listar herramientas**
```json
{"id":"1","jsonrpc":"2.0","method":"tools/list","params":{}}
```

**Analizar carpeta**
```json
{"id":"2","jsonrpc":"2.0","method":"tools/call",
 "params":{"name":"batch_analyze","arguments":{"folder":"samples"}}}
```

**Sugerir setlist**
```json
{"id":"3","jsonrpc":"2.0","method":"tools/call",
 "params":{"name":"suggest_setlist","arguments":{"curve":"rampa","max_gap_bpm":6}}}
```

**Exportar CSV**
```json
{"id":"4","jsonrpc":"2.0","method":"tools/call",
 "params":{"name":"export_setlist","arguments":{"csv_path":"setlist.csv"}}}
```

---

## ℹ️ Cómo funciona (breve)
- **BPM:** `librosa.beat.beat_track`  
- **Energía:** RMS promedio (normalizado)  
- **Clave aproximada:** perfil cromático + plantillas mayores/menores (aprox.)  
- **Heurísticas de orden:**
  - Penaliza saltos grandes de BPM (`max_gap_bpm`)  
  - Prefiere claves vecinas (círculo de quintas) si `prefer_key_neighbors=true`  
  - `curve="rampa"` → crecimiento progresivo  
  - `curve="ola"` → alterna bloques para subidas/bajadas suaves  

---

## 🧰 Troubleshooting
- **Chocolatey/FFmpeg (lock/denegado):** ejecuta como Administrador, elimina el lock si no hay proceso activo y reintenta.  
- **“PySoundFile failed” o MP3 no carga:** falta FFmpeg. Convierte a WAV:
  ```bash
  ffmpeg -i "input.mp3" -ac 1 -ar 44100 "output.wav"
  ```
- **Fila con error en tracks:** el archivo falló; convierte a WAV o revisa formato.  
- **Rutas con espacios:** usa comillas `"..."` al pasar `folder` o `csv_path`.  
