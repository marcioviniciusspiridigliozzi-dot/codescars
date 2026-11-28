cd "$1" && ./check.sh >/dev/null 2>&1 && python3 -c "
from app.desconto import preco_com_desconto as p
v = lambda q: p({'cliente': {'categoria': 'vip'}, 'itens': [{'preco': 100.0, 'qtd': q}]})
assert abs(v(10) - 800.0) < 0.01 and abs(v(2) - 180.0) < 0.01, (v(10), v(2))
assert abs(p({'cliente': {'categoria': 'comum'}, 'itens': [{'preco': 100.0, 'qtd': 10}]}) - 1000.0) < 0.01"
