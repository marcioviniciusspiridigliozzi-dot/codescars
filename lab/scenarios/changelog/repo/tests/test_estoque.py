import unittest

from app import estoque


class TestEstoque(unittest.TestCase):
    def setUp(self):
        estoque.zerar()

    def test_entrada(self):
        estoque.entrada("parafuso", 10)
        self.assertEqual(estoque.saldo("parafuso"), 10)
