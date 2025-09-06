# scraper.py
"""
Scraper / Provider para setlist-architect-mcp
---------------------------------------------
Funciones públicas:
  - search_and_pick(title, artists, return_candidates=True) -> List[Candidate]
  - download_preview(preview_url) -> str (ruta temporal) | "" si no disponible
  - fetch_web_features(title, artists) -> Dict (bpm, key, mode, duration_sec)

Estrategia:
  1) iTunes Search API (sin auth) para normalizar candidato(s) y obtener previewUrl.
  2) Multi-scraper web (SongBPM, Tunebat, Musicstax) para BPM/Key/Duration.
     * Todo con aiohttp + regex/heurísticas de texto (sin dependencias pesadas).
     * Cada proveedor es "best effort"; el agregador mezcla resultados (mediana/voto).

Candidato estándar:
{
  "id":           str,
  "title":        str,
  "artists":      str,
  "duration_sec": float | None,
  "source_url":   str | "",
  "preview_url":  str | None,
  "provider":     "apple" | "synthetic",
  "confidence":   float [0..1]
}
"""

from __future__ import annotations
import aiohttp, asyncio, os, tempfile, mimetypes, re, math
from urllib.parse import urlencode, quote_plus
from typing import Dict, List, Optional, Any
from difflib import SequenceMatcher

# ------------------ Config ------------------
APPLE_ENDPOINT = "https://itunes.apple.com/search"
USER_AGENT = "setlist-architect/0.1 (+mcp)"
SEARCH_TIMEOUT_S = 6.0
DOWNLOAD_TIMEOUT_S = 10.0
REQUEST_TIMEOUT_S = 6.0
MAX_CANDIDATES_TOP = 5
MAX_PREVIEW_BYTES = 10 * 1024 * 1024  # 10 MB
HEADERS = {"User-Agent": USER_AGENT, "Accept": "*/*"}

# Proveedores web (HTML scrapers sin API-keys)
SOURCES = {
    "songbpm_search": "https://songbpm.com/searches?{q}",
    # Tunebat y Musicstax tienen páginas de resultados y de track
    "tunebat_search": "https://tunebat.com/Search?q={q}",
    "musicstax_search": "https://musicstax.com/search?q={q}",
}

# ------------------ Utilidades comunes ------------------

def _norm(s: str) -> str:
    return " ".join((s or "").lower().strip().split())

def _similar(a: str, b: str) -> float:
    return SequenceMatcher(a=_norm(a), b=_norm(b)).ratio()

def _score_candidate(c: Dict[str, Any], title: str, artists: str) -> float:
    t_sim = _similar(c.get("title",""), title)
    a_sim = _similar(c.get("artists",""), artists) if artists else 0.6
    score = 0.65 * t_sim + 0.35 * a_sim
    if c.get("preview_url"): score += 0.03
    return max(0.0, min(1.0, score))

def _parse_key_mode(txt: str) -> Optional[Dict[str, str]]:
    """
    Normaliza una clave tipo 'C#m', 'C# Minor', 'Am', 'F Major' -> {'key':'C#','mode':'minor'}
    """
    t = (_norm(txt) or "")
    if not t: return None
    # Map quick
    t = t.replace("major", "maj").replace("minor", "min")
    # Detect notación con 'm'
    m = re.search(r"\b([a-g](?:#|b)?)\s*(maj|min)\b", t)
    if m:
        k = m.group(1).upper()
        mode = "major" if m.group(2) == "maj" else "minor"
        return {"key": k, "mode": mode}
    # Detect A#m tipo sufijo 'm' (Am, C#m)
    m = re.search(r"\b([A-G](?:#|b)?)(m)\b", txt.strip())
    if m:
        return {"key": m.group(1).upper(), "mode": "minor"}
    # Detect solo la letra (asumir mayor si no dice 'm')
    m = re.search(r"\b([A-G](?:#|b)?)\b", txt.strip())
    if m:
        return {"key": m.group(1).upper(), "mode": "unknown"}
    return None

def _median(nums: List[float]) -> Optional[float]:
    vals = sorted([float(x) for x in nums if x is not None and not math.isnan(float(x))])
    if not vals: return None
    n = len(vals)
    return vals[n//2] if n % 2 == 1 else (vals[n//2 - 1] + vals[n//2]) / 2.0

async def _fetch_json(session: aiohttp.ClientSession, url: str) -> Optional[Dict[str, Any]]:
    try:
        async with session.get(url, headers=HEADERS) as resp:
            if resp.status != 200: return None
            return await resp.json(content_type=None)
    except Exception:
        return None

async def _fetch_text(session: aiohttp.ClientSession, url: str) -> Optional[str]:
    try:
        async with session.get(url, headers=HEADERS) as resp:
            if resp.status != 200: return None
            return await resp.text()
    except Exception:
        return None

# ------------------ iTunes Provider ------------------

async def _apple_search(title: str, artists: str, limit: int = MAX_CANDIDATES_TOP, country: str = "US") -> List[Dict[str, Any]]:
    term = f"{title} {artists}".strip()
    params = dict(term=term, media="music", entity="song", limit=limit, country=country)
    url = APPLE_ENDPOINT + "?" + urlencode(params)

    timeout = aiohttp.ClientTimeout(total=SEARCH_TIMEOUT_S)
    async with aiohttp.ClientSession(timeout=timeout) as sess:
        data = await _fetch_json(sess, url)
        if not data: return []
        out: List[Dict[str, Any]] = []
        for it in (data.get("results") or []):
            title_ = it.get("trackName") or it.get("collectionName") or ""
            artist_ = it.get("artistName") or ""
            preview = it.get("previewUrl")
            view = it.get("trackViewUrl") or it.get("collectionViewUrl") or ""
            dur_ms = it.get("trackTimeMillis") or 0
            cid = str(it.get("trackId") or view or preview or title_)
            cand = {
                "id": cid,
                "title": title_,
                "artists": artist_,
                "duration_sec": round(dur_ms/1000.0, 3) if dur_ms else None,
                "source_url": view,
                "preview_url": preview,
                "provider": "apple",
            }
            out.append(cand)
        return out

# ------------------ Web feature scrapers ------------------

async def _songbpm_features(session: aiohttp.ClientSession, title: str, artists: str) -> Dict[str, Any]:
    """
    Busca en SongBPM: primero página de búsqueda, luego la primera coincidencia.
    """
    q = {"q": f"{title} {artists}".strip() or title}
    url = SOURCES["songbpm_search"].format(q=urlencode({"query": q["q"]}))
    html = await _fetch_text(session, url)
    if not html: return {}
    # Intentar extraer el primer link a track ("/[artist]/[track]" o similar)
    m = re.search(r'href="/(track|.*?/track)/([^"]+)"', html)
    track_url = None
    if m:
        # Mejor intentar un link más directo si aparece:
        # Hay variaciones; como fallback, toma el primer href a /track/
        pass
    m2 = re.search(r'href="(/track/[^"]+)"', html)
    if m2:
        track_url = "https://songbpm.com" + m2.group(1)
    if not track_url:
        # Fallback: el primer resultado puede tener data-bpm inline:
        bpm_inline = re.search(r'(\d{2,3})\s?BPM', html, re.I)
        key_inline = re.search(r'Key[:\s]+([A-G][#b]?\s*(?:Major|Minor)?)', html, re.I)
        out: Dict[str, Any] = {}
        if bpm_inline:
            out["bpm"] = float(bpm_inline.group(1))
        if key_inline:
            km = _parse_key_mode(key_inline.group(1))
            if km: out.update(km)
        return out

    # Cargar página del track
    page = await _fetch_text(session, track_url)
    if not page: return {}
    out: Dict[str, Any] = {}
    bpm_m = re.search(r'(\d{2,3})\s?BPM', page, re.I)
    key_m = re.search(r'Key[:\s]+([A-G][#b]?\s*(?:Major|Minor)?)', page, re.I)
    dur_m = re.search(r'Duration[:\s]+(\d+):(\d{2})', page, re.I)
    if bpm_m: out["bpm"] = float(bpm_m.group(1))
    if key_m:
        km = _parse_key_mode(key_m.group(1))
        if km: out.update(km)
    if dur_m:
        out["duration_sec"] = int(dur_m.group(1)) * 60 + int(dur_m.group(2))
    return out

async def _tunebat_features(session: aiohttp.ClientSession, title: str, artists: str) -> Dict[str, Any]:
    q = quote_plus(f"{title} {artists}".strip() or title)
    url = SOURCES["tunebat_search"].format(q=q)
    html = await _fetch_text(session, url)
    if not html: return {}
    # En muchas páginas de track aparece "Key ... BPM ..." en texto plano
    # Intentamos primero en resultados (a veces ya trae info)
    bpm_m = re.search(r'(\d{2,3})\s?BPM', html, re.I)
    key_m = re.search(r'Key[:\s]+([A-G][#b]?\s*(?:Major|Minor)?)', html, re.I)
    out: Dict[str, Any] = {}
    if bpm_m: out["bpm"] = float(bpm_m.group(1))
    if key_m:
        km = _parse_key_mode(key_m.group(1))
        if km: out.update(km)
    # Duración no siempre está; ignoramos
    return out

async def _musicstax_features(session: aiohttp.ClientSession, title: str, artists: str) -> Dict[str, Any]:
    q = quote_plus(f"{title} {artists}".strip() or title)
    url = SOURCES["musicstax_search"].format(q=q)
    html = await _fetch_text(session, url)
    if not html: return {}
    out: Dict[str, Any] = {}
    bpm_m = re.search(r'(\d{2,3})\s?BPM', html, re.I)
    key_m = re.search(r'Key[:\s]+([A-G][#b]?\s*(?:Major|Minor)?)', html, re.I)
    dur_m = re.search(r'(?:(?:Duration|length)[:\s]+)?(\d+):(\d{2})', html, re.I)
    if bpm_m: out["bpm"] = float(bpm_m.group(1))
    if key_m:
        km = _parse_key_mode(key_m.group(1))
        if km: out.update(km)
    if dur_m:
        out["duration_sec"] = int(dur_m.group(1)) * 60 + int(dur_m.group(2))
    return out

async def fetch_web_features(title: str, artists: str) -> Dict[str, Any]:
    """
    Intenta recuperar bpm/key/mode/duration de múltiples fuentes web (sin API keys).
    Retorna un dict parcial con las claves disponibles.
    """
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S)
    async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
        tasks = [
            _songbpm_features(session, title, artists),
            _tunebat_features(session, title, artists),
            _musicstax_features(session, title, artists),
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    bpms: List[float] = []
    keys: List[str] = []
    modes: List[str] = []
    dur: List[float] = []

    for r in results:
        if isinstance(r, dict):
            if "bpm" in r and isinstance(r["bpm"], (int, float)): bpms.append(float(r["bpm"]))
            if "key" in r and isinstance(r["key"], str): keys.append(r["key"].upper())
            if "mode" in r and isinstance(r["mode"], str): modes.append(r["mode"].lower())
            if "duration_sec" in r and isinstance(r["duration_sec"], (int, float)): dur.append(float(r["duration_sec"]))

    out: Dict[str, Any] = {}
    # Fusión simple: mediana para BPM, moda para key/mode, mínima para duración (más conservadora)
    if bpms:
        out["bpm"] = _median(bpms)
    if keys:
        # moda simple por frecuencia
        freq = {}
        for k in keys: freq[k] = freq.get(k, 0) + 1
        out["key"] = max(freq.items(), key=lambda kv: kv[1])[0]
    if modes:
        freq = {}
        for m in modes: freq[m] = freq.get(m, 0) + 1
        out["mode"] = max(freq.items(), key=lambda kv: kv[1])[0]
    if dur:
        out["duration_sec"] = min(dur)

    return out

# ------------------ API principal de candidatos ------------------

async def search_and_pick(title: str, artists: str, return_candidates: bool = True) -> List[Dict[str, Any]]:
    """
    Busca candidatos con iTunes; ordena por similitud. Si falla la red, retorna 1 candidato sintético.
    - Si return_candidates=False, intenta devolver un único top confidente.
    """
    title = (title or "").strip()
    artists = (artists or "").strip()

    candidates: List[Dict[str, Any]] = []
    try:
        candidates = await _apple_search(title, artists, limit=MAX_CANDIDATES_TOP)
    except Exception:
        candidates = []

    if not candidates:
        synthetic = {
            "id": "synthetic:0",
            "title": title or "Unknown Title",
            "artists": artists or "Unknown",
            "duration_sec": None,
            "source_url": "",
            "preview_url": None,
            "provider": "synthetic",
        }
        synthetic["confidence"] = _score_candidate(synthetic, title, artists)
        return [synthetic]

    # Scoring + orden + deduplicación (título, artista)
    for c in candidates:
        c["confidence"] = _score_candidate(c, title, artists)
    seen = set()
    uniq: List[Dict[str, Any]] = []
    for c in sorted(candidates, key=lambda x: x.get("confidence", 0.0), reverse=True):
        key = (c.get("title","").lower(), c.get("artists","").lower())
        if key not in seen:
            seen.add(key)
            uniq.append(c)

    if not return_candidates:
        return uniq[:1]

    if len(uniq) == 1:
        return uniq

    if len(uniq) >= 2:
        top, second = uniq[0], uniq[1]
        if top.get("confidence", 0) >= 0.90 and (top.get("confidence", 0) - second.get("confidence", 0)) >= 0.08:
            return [top]

    return uniq[:MAX_CANDIDATES_TOP]

# ------------------ Descarga de preview ------------------

async def download_preview(preview_url: Optional[str]) -> str:
    """
    Descarga el preview si hay URL, con límite de tamaño y timeout.
    Devuelve la ruta del archivo temporal, o "" si no hay preview o falla.
    """
    if not preview_url:
        return ""

    try:
        timeout = aiohttp.ClientTimeout(total=DOWNLOAD_TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as sess:
            async with sess.get(preview_url) as resp:
                if resp.status != 200:
                    return ""
                ctype = resp.headers.get("Content-Type", "")
                ext = mimetypes.guess_extension(ctype.split(";")[0].strip()) or ""
                if not ext:
                    guess = os.path.splitext(preview_url)[1]
                    ext = guess if (len(guess) <= 5) else ".m4a"

                fd, path = tempfile.mkstemp(prefix="preview_", suffix=ext or ".m4a")
                os.close(fd)

                total = 0
                with open(path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(64 * 1024):
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_PREVIEW_BYTES:
                            try:
                                f.close()
                                os.remove(path)
                            except Exception:
                                pass
                            return ""
                        f.write(chunk)

                return path
    except Exception:
        return ""
