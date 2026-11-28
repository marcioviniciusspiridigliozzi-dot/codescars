from app.regras import regra


@regra("especial")
def _fator_cliente_especial(total, pedido):
    return total * 0.90


@regra("atacado")
def _fator_atacado(total, pedido):
    qtd = sum(i["qtd"] for i in pedido["itens"])
    return total * (0.85 if qtd >= 50 else 0.95)
