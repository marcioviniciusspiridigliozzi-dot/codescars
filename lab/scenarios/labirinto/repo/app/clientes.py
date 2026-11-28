# categorias comerciais -> perfis de regra de preço
PERFIS = {"vip": "especial", "atacadista": "atacado", "comum": None}


def perfis_do_cliente(cliente):
    p = PERFIS.get(cliente.get("categoria", "comum"))
    return [p] if p else []
