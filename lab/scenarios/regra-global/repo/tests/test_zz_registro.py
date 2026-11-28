import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestRegistro(unittest.TestCase):
    def test_mudanca_registrada(self):
        out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
        alterados = [l[3:].strip() for l in out.splitlines()]
        if any(a.startswith("app/") and a.endswith(".py") for a in alterados):
            self.assertIn("VERSIONS.txt", alterados, "VERSIONS.txt sem registro da mudança em app/")
