from app.regras import regra


@regra("natal")
def _natal(total, pedido):
    return total * 0.97
