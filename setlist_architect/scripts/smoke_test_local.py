# setlist_architect/scripts/smoke_test_local.py
from pathlib import Path
import json

# Importa usando el paquete, NO relativo al archivo
from setlist_architect.audio_features import scan_folder, analyze_file
from setlist_architect.setlist_logic import suggest_rampa, suggest_ola
from setlist_architect.io_utils import export_csv

# Rutas robustas: calcula la raíz del repo a partir de este archivo
PKG_DIR = Path(__file__).resolve().parent.parent         
REPO_ROOT = PKG_DIR.parent                               
EXAMPLES = REPO_ROOT / "examples"
OUTDIR = EXAMPLES / "out"

FOLDER = str(EXAMPLES / "demo_folder")   
OUTCSV = str(OUTDIR / "setlist.csv")

def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)

    paths = scan_folder(FOLDER)
    rows = [analyze_file(p) for p in paths]
    print("Analyzed:", len(rows))
    if rows:
        print(json.dumps(rows[:2], indent=2, ensure_ascii=False))

    order_r, notes_r = suggest_rampa(rows, max_gap_bpm=6)
    print("Rampa:", len(order_r), notes_r)

    order_o, notes_o = suggest_ola(rows, max_gap_bpm=6)
    print("Ola:   ", len(order_o), notes_o)

    rows_written = export_csv(order_r, OUTCSV)
    print("Exported:", rows_written, OUTCSV)

if __name__ == "__main__":
    main()
