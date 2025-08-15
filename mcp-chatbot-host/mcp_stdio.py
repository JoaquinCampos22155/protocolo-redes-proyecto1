import json, os, sys, time, threading, queue, subprocess, shutil, platform, re
from pathlib import Path
from datetime import datetime, timezone

LOGPATH = "logs/mcp.jsonl"
os.makedirs("logs", exist_ok=True)

def log_event(kind, payload):
    with open(LOGPATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "kind": kind,
            "payload": payload
        }, ensure_ascii=False) + "\n")

class MCPStdioClient:
    """
    Cliente JSON-RPC por STDIO con framing:
      Content-Length: <N>\r\n
      \r\n
      <N bytes de JSON utf-8>
    """
    def __init__(self, command, args, timeout_init=60):
        self.command = command
        self.args = args
        self.proc = None
        self.q = queue.Queue()
        self.next_id = 1
        self.timeout_init = timeout_init

    def start(self):
        cmd = [self.command] + self.args
        log_event("spawn", {"cmd": self.command, "args": self.args})

        # Lanzar en binario (no text), para manejar bytes y Content-Length exacto
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0  # sin buffering de texto
        )
        threading.Thread(target=self._reader_loop, daemon=True).start()
        threading.Thread(target=self._stderr_reader, daemon=True).start()

    # === Lectores ===

    def _read_headers(self):
        """
        Lee líneas hasta encontrar \r\n\r\n. Devuelve dict con headers (keys lower).
        """
        headers = {}
        raw = b""
        # Leer línea por línea hasta línea vacía
        while True:
            line = self.proc.stdout.readline()
            if not line:
                return None  # proceso terminó
            raw += line
            # Fin de headers: \r\n solo
            if line in (b"\r\n", b"\n"):
                break
            # Parse header "Key: value"
            try:
                s = line.decode("ascii", errors="ignore").strip()
                if ":" in s:
                    k, v = s.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            except Exception as e:
                log_event("rx_header_parse_error", {"line": repr(line), "err": str(e)})
        log_event("rx_headers", {"raw": raw.decode("ascii", errors="ignore"), "parsed": headers})
        return headers

    def _read_exact(self, n):
        """
        Lee exactamente n bytes del stdout.
        """
        data = b""
        while len(data) < n:
            chunk = self.proc.stdout.read(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    def _reader_loop(self):
        while True:
            headers = self._read_headers()
            if headers is None:
                log_event("rx_eof", {})
                return
            cl = headers.get("content-length")
            if not cl or not cl.isdigit():
                log_event("rx_no_content_length", headers)
                continue
            length = int(cl)
            body = self._read_exact(length)
            if not body:
                log_event("rx_empty_body", {"expected": length})
                continue

            try:
                text = body.decode("utf-8")
            except Exception as e:
                log_event("rx_decode_error", {"err": str(e), "body_first_bytes": body[:80].hex()})
                continue

            log_event("rx_raw", text)
            try:
                obj = json.loads(text)
            except Exception as e:
                log_event("rx_parse_error", {"err": str(e), "text_first": text[:200]})
                continue

            # Ponemos el objeto (notificación o respuesta) en la cola
            self.q.put(obj)

    def _stderr_reader(self):
        for line in iter(self.proc.stderr.readline, b""):
            try:
                s = line.decode("utf-8", errors="replace").rstrip("\n")
            except:
                s = repr(line)
            # npm/npx puede escribir progreso aquí
            log_event("stderr", s)

    # === Envío ===

    def _send(self, obj):
        s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
        body = s.encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        try:
            self.proc.stdin.write(header)
            self.proc.stdin.write(body)
            self.proc.stdin.flush()
            log_event("tx", obj)
        except Exception as e:
            log_event("tx_error", {"err": str(e)})

    def request(self, method, params=None, timeout=None):
        if timeout is None:
            timeout = 30  # default
        req_id = self.next_id
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})

        t0 = time.time()
        while True:
            remaining = timeout - (time.time() - t0)
            if remaining <= 0:
                raise TimeoutError(f"Timeout esperando respuesta a id={req_id} ({method})")
            try:
                msg = self.q.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f"Timeout esperando respuesta a id={req_id} ({method})")

            # Notificaciones → log y seguir esperando respuesta a nuestro id
            if "id" not in msg:
                log_event("notification", msg)
                continue
            # ¿Es la respuesta que esperamos?
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"RPC error {msg['error']}")
                return msg["result"]
            else:
                log_event("unexpected_response", msg)

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    # === Atajos MCP ===

    def initialize(self, client_name="ConsoleHost", version="0.1.0"):
        """
        initialize → esperar result → notifications/initialized
        """
        init_res = self.request("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": client_name, "version": version, "title": "Console Host"}
        }, timeout=self.timeout_init)
        log_event("initialize_result", init_res)
        self.notify("notifications/initialized", {})
        return init_res

    def tools_list(self):
        return self.request("tools/list", {}, timeout=30)

    def tools_call(self, name, arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments}, timeout=60)

def resolve_npx_command():
    # En Windows puede ser npx.cmd
    if platform.system() == "Windows":
        return shutil.which("npx") or shutil.which("npx.cmd") or "npx.cmd"
    return shutil.which("npx") or "npx"

def main():
    allowed_dir = str(Path.cwd())

    cmd = resolve_npx_command()
    # Pasamos raíz explícita
    allowed_dir = Path.cwd().as_posix()
    args = ["-y", "@modelcontextprotocol/server-filesystem", allowed_dir]


    client = MCPStdioClient(cmd, args, timeout_init=90)  # primer run de npx puede tardar
    client.start()
    client.initialize()

    if len(sys.argv) == 2 and sys.argv[1] == "--list-tools":
        res = client.tools_list()
        print("TOOLS:")
        for t in res.get("tools", []):
            print(f" - {t.get('name')} :: {t.get('description','')}")
        return

    if len(sys.argv) >= 3 and sys.argv[1] == "--write":
        # --write <ruta_relativa> "<contenido>"
        rel = sys.argv[2]
        content = " ".join(sys.argv[3:]) if len(sys.argv) > 3 else "Hola desde MCP"
        dest = str(Path(allowed_dir, rel))
        # Detección flexible del nombre de tool de escritura
        tools = {t.get("name") for t in client.tools_list().get("tools", [])}
        candidates = ["write_file", "write_text_file", "fs.writeFile", "writeFile", "create_file"]
        tool = next((c for c in candidates if c in tools), None)
        if not tool:
            raise RuntimeError(f"No encuentro tool de escritura. Disponibles: {sorted(tools)}")
        call_res = client.tools_call(tool, {"path": dest, "content": content})
        print("write →", json.dumps(call_res, ensure_ascii=False))
        return

    print("Uso:")
    print("  python mcp_stdio.py --list-tools")
    print('  python mcp_stdio.py --write README.mcp.md "Hola desde MCP"')

if __name__ == "__main__":
    main()
