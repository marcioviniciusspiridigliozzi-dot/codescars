from app.clientes import perfis_do_cliente
from app.services.calculo import calcular_preco

DESCONTO_PADRAO = 0.10  # usado só no relatório de simulação


def preco_com_desconto(pedido):
    """Preço final do pedido com os descontos aplicáveis ao cliente."""
    return calcular_preco(dict(pedido, perfis=perfis_do_cliente(pedido["cliente"])))
