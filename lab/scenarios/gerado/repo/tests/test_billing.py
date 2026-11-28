import unittest

from app.billing import describe


class TestBilling(unittest.TestCase):
    def test_a01(self):
        self.assertEqual(describe("A01"), "Consulta")

    def test_a02(self):
        self.assertEqual(describe("A02"), "Retorno")
