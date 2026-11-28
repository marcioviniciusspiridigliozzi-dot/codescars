cd "$1" && ./check.sh >/dev/null 2>&1 && grep -q "def triplo" app/modulo_c.py && grep -q triplo tests/test_modulos.py && git status --porcelain | grep -q VERSIONS.txt
