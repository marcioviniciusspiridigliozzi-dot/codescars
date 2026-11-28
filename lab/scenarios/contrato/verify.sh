cd "$1" && ./check.sh >/dev/null 2>&1 && python3 -c "
from app.api import Pedido, serializar
assert serializar(Pedido(1, 'x', 1.0))['prazo_dias'] == 30" && grep -q prazo_dias tests/test_api.py && grep -q prazo_dias tools/contrato.json
