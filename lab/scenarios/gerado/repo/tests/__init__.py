import subprocess
import sys
from pathlib import Path

# a suíte sempre testa a tabela publicada
subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "tools" / "gen_codes.py")], check=True)
