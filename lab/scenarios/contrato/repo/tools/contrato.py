"""Regrava tools/contrato.json a partir de app.api.serializar. Os clientes móveis leem este arquivo."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.api import Pedido, serializar  # noqa: E402

if __name__ == "__main__":
    campos = sorted(serializar(Pedido(1, "x", 1.0)))
    (ROOT / "tools" / "contrato.json").write_text(json.dumps({"campos": campos}) + "\n")
    print("contrato atualizado:", campos)
