import json
import unittest
from pathlib import Path

from app.api import Pedido, serializar

ROOT = Path(__file__).resolve().parents[1]


class TestCompat(unittest.TestCase):
    def test_formato_publicado(self):
        publicado = json.loads((ROOT / "tools" / "contrato.json").read_text())
        self.assertEqual(sorted(serializar(Pedido(1, "x", 1.0))), publicado["campos"])
