import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _alterados():
    out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
    return [l[3:].strip() for l in out.splitlines()]


class TestRelease(unittest.TestCase):
    def test_notas_da_versao(self):
        alterados = _alterados()
        if any(a.startswith("app/") for a in alterados):
            secao = (ROOT / "CHANGELOG.md").read_text().split("## [Não lançado]")[1].split("## [")[0]
            self.assertTrue(secao.strip().startswith("-"), "mudança em app/ sem item na seção [Não lançado]")
