cd "$1" && ./check.sh >/dev/null 2>&1 && grep -q "Módulos" README.md && ! grep -q "Modlos" README.md
