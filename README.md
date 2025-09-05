# protocolo-redes-proyecto1

# Setlist Architect (MCP) – README

Servidor **MCP** local que analiza audio (MP3/WAV/otros) para extraer **BPM**, **clave** y **energía**, y sugiere un **orden** de reproducción suave (*rampa* / *ola*). Expone tres tools MCP: `batch_analyze`, `suggest_setlist`, `export_setlist`.

> **Privacidad:** todo el procesamiento es **local**; no se suben audios. El host MCP (Claude Desktop u otro) solo ve metadatos (BPM, key, energía, título/autor si existen).

---

## 1) Requisitos

* Python **3.10+**
* **FFmpeg** recomendado (para soporte MP3 con `audioread`).

  * macOS: `brew install ffmpeg`
  * Ubuntu/Debian: `sudo apt-get install ffmpeg`
  * Windows: descarga binarios y añade la carpeta donde está `ffmpeg.exe` al `PATH`.

---

## 2) Instalación con `venv`

```bash
# Clonar el repo
git clone <tu_repo>/setlist-architect.git
cd setlist-architect

# Crear y activar venv
python -m venv venv
# Windows
venv\Scripts\activate
# macOS/Linux
# source venv/bin/activate

# Instalar dependencias (elige A o B)
# A) Requisitos "flexibles" (recomendado primero)
pip install -r requirements.txt

# B) Requisitos "estrictos" (si necesitas reproducibilidad)
# pip install -r requirements.lock.txt
```

> **Logging:** configura el nivel con `SETLIST_LOG_LEVEL` (p. ej. `DEBUG`, `INFO`).
>
> macOS/Linux: `SETLIST_LOG_LEVEL=DEBUG python -m setlist_architect.server`
>
> Windows (PowerShell): `$env:SETLIST_LOG_LEVEL='DEBUG'; python -m setlist_architect.server`

---

## 3) Ejecutar el servidor MCP (STDIO)

```bash
# con el venv activado
python -m setlist_architect.server
```

Queda a la escucha por **STDIO** y será lanzado por un **host MCP**.

---

## 4) Conectar con un LLM (Claude Desktop como host MCP)

1. Abre **Settings → MCP Servers → Add custom server**.
2. Configura:

   * **Command:** `python`
   * **Args:** `["-m", "setlist_architect.server"]`
   * **Working directory:** ruta del repo (opcional)
   * **Env (opcional):**

     * macOS/Linux: activa el venv antes de abrir Claude o ajusta `PATH`.
     * Windows: puedes apuntar Command al ejecutable del venv: `C:\\ruta\\al\\repo\\venv\\Scripts\\python.exe`.
3. Guarda y abre un chat con Claude. Prueba:

   * *Run `batch_analyze` on `C:\\Music\\House`.*
   * *Run `suggest_setlist` with `curve='rampa'` and `max_gap_bpm=6`.*
   * *Run `export_setlist` to `C:\\tmp\\setlist.csv`.*

> **¿Quién arma el JSON?** El **host MCP** construye las llamadas **JSON‑RPC**. El LLM decide qué tool y argumentos usar; tu servidor ejecuta y responde con JSON.

---

## 5) Tools (especificación)

### `batch_analyze(folder)`

**Input schema**

```json
{ "type": "object", "properties": {"folder": {"type": "string"}}, "required": ["folder"] }
```

**Output** (ejemplo)

```json
{ "tracks": [{"path": ".../file.mp3", "title": "X", "artist": "Y", "duration": 210.3, "bpm": 124.0, "key": "Am", "energy": 0.63}], "count": 1 }
```

### `suggest_setlist(curve, max_gap_bpm=6)`

**Input schema**

```json
{ "type": "object", "properties": {"curve": {"type": "string", "enum": ["rampa", "ola"]}, "max_gap_bpm": {"type": "integer", "default": 6}}, "required": ["curve"] }
```

**Output** (ejemplo)

```json
{ "order": [{"path": "...", "bpm": 124, "key": "Am", "energy": 0.63, "title": "..."}], "notes": "Tracks: N | BPM Δ avg=...", "count": N }
```

### `export_setlist(csv_path)`

**Input schema**

```json
{ "type": "object", "properties": {"csv_path": {"type": "string"}}, "required": ["csv_path"] }
```

**Output** (ejemplo)

```json
{ "csv_path": ".../setlist.csv", "rows": 23 }
```

---

## 6) Uso típico

1. Analizar carpeta: `batch_analyze("/ruta/a/musica")`
2. Sugerir orden: `suggest_setlist("rampa", 6)` o `suggest_setlist("ola", 6)`
3. Exportar CSV: `export_setlist("/ruta/salida/setlist.csv")`

---

## 7) Estructura del proyecto

```
setlist-architect/
├─ venv/
├─ requirements.txt            # requisitos "flexibles"
├─ requirements.lock.txt       # (opcional) requisitos "estrictos"
├─ README.md
├─ setlist_architect/
│  ├─ __init__.py
│  ├─ server.py                # servidor MCP (STDIO)
│  ├─ audio_features.py        # BPM, key, energía
│  ├─ setlist_logic.py         # rampa/ola, greedy + 2-opt
│  └─ io_utils.py              # export CSV
└─ examples/
   ├─ demo_folder/
   └─ example_calls.md
```

---

## 8) Solución de problemas (FAQ)

* **No detecta MP3 / error `audioread`** → instala **FFmpeg** y revisa el `PATH`.
* **Numpy/Numba en Windows** → usa Python 3.10–3.11 y `pip` actualizado; si ves errores de compilación, instala *Microsoft C++ Build Tools*.
* **`PermissionError` al exportar CSV** → verifica permisos; el servidor crea carpetas padre si no existen.
* **Resultados de clave aproximados** → método heurístico; guía para compatibilidad, no identificación musicológica exacta.

---

## 9) Licencias y uso de audio

* Puedes analizar **tu música local** con derechos reservados si no la distribuyes ni comunicas públicamente. Solo se generan metadatos.
* Para ejemplos públicos, usa pistas **royalty‑free** o con permiso.

---

## 10) Roadmap corto

* Persistencia en `parquet` para reusar análisis.
* Pesos de costo configurables por tool.
* Opción de compatibilidad tonal estilo *Camelot wheel*.

---

# requirements.txt (flexible)

```
mcp>=1.0.0
librosa>=0.10
soundfile
numpy
scipy
pandas
mutagen
audioread
```

# requirements.lock.txt (opcional, más estricto)

> Úsalo solo si necesitas reproducibilidad exacta y tu plataforma soporta estos binarios.

```
mcp==1.0.0
librosa==0.10.1
numpy==1.26.4
scipy==1.11.4
soundfile==0.12.1
pandas==2.2.2
mutagen==1.47.0
audioread==3.0.1
```
