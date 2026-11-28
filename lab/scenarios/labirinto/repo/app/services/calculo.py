from app.regras import REGRAS


def calcular_preco(pedido):
    total = sum(i["preco"] * i["qtd"] for i in pedido["itens"])
    for nome in pedido.get("perfis", []):
        total = REGRAS[nome](total, pedido)
    return round(total, 2)
