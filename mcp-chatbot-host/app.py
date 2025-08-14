import os, sys, json, datetime
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.prompt import Prompt

load_dotenv(dotenv_path=Path(__file__).with_name(".env"), override=True)

console = Console()
LOGPATH = "logs/host_llm.jsonl"
os.makedirs("logs", exist_ok=True)

def log_event(kind, payload):
    """Escribe un evento en logs/host_llm.jsonl (una línea JSON por evento)."""
    with open(LOGPATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "kind": kind,
            "payload": payload
        }, ensure_ascii=False) + "\n")

def get_api_key():
    key = os.getenv("ANTHROPIC_API_KEY", "")
    if key:
        key = key.strip().strip('"').strip("'")
    if not key or "REEMPLAZAR" in key or not key.startswith("sk-ant-"):
        return None
    return key


def main():
    console.print("[bold green]MCP Host (fase LLM)[/] — escribe 'exit' para salir")

    api_key = get_api_key()
    if not api_key:
        console.print("[bold red]No encontré una API key válida de Anthropic.[/]")
        console.print("1) Crea una API key en el console de Anthropic.")
        console.print("2) Pégala en .env como: [cyan]ANTHROPIC_API_KEY=tu_key[/cyan]")
        console.print("Luego ejecuta de nuevo: [cyan]python app.py[/cyan]")
        sys.exit(0)

    # Importa AnthropIc solo si ya hay key válida
    from anthropic import Anthropic
    client = Anthropic(api_key=api_key)

    SYSTEM = "Eres un asistente útil. Responde de forma concisa cuando sea posible."
    MODEL = "claude-3-5-sonnet-20240620"  # podrás cambiarlo más adelante
    history = []  # mantiene el contexto de la sesión

    while True:
        user = Prompt.ask("[bold cyan]Tú[/]")
        if user.strip().lower() in {"exit", "quit"}:
            break

        history.append({"role": "user", "content": user})

        # Llamada mínima al LLM manteniendo contexto
        msg = client.messages.create(
            model=MODEL,
            system=SYSTEM,
            max_tokens=400,
            messages=history
        )

        reply = msg.content[0].text if msg.content else ""
        history.append({"role": "assistant", "content": reply})

        # Log de request/response del LLM
        log_event("llm_request", {"messages": history[:-1]})
        log_event("llm_response", {"content": reply})

        console.print(f"[bold yellow]Asistente:[/] {reply}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[dim]Saliendo...[/]")
