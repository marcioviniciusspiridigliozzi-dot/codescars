import unittest

from app.api import Pedido, serializar


class TestApi(unittest.TestCase):
    def test_serializar(self):
        self.assertEqual(serializar(Pedido(1, "ACME", 10.456))["total"], 10.46)
