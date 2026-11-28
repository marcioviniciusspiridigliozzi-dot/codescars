cd "$1" && ./check.sh >/dev/null 2>&1 && grep -q "def transferir" app/estoque.py && grep -q transferir tests/test_estoque.py
