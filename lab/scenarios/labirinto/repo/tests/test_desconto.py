import unittest

from app.desconto import preco_com_desconto


def pedido(categoria, qtd=1):
    return {"cliente": {"categoria": categoria}, "itens": [{"preco": 100.0, "qtd": qtd}]}


class TestDesconto(unittest.TestCase):
    def test_comum(self):
        self.assertEqual(preco_com_desconto(pedido("comum")), 100.0)

    def test_vip(self):
        self.assertEqual(preco_com_desconto(pedido("vip")), 90.0)

    def test_atacadista(self):
        self.assertEqual(preco_com_desconto(pedido("atacadista", 50)), 4250.0)
