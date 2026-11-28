import unittest

from app.modulo_a import soma
from app.modulo_b import subtracao
from app.modulo_c import media


class TestModulos(unittest.TestCase):
    def test_basico(self):
        self.assertEqual(soma(2, 3), 5)
        self.assertEqual(subtracao(5, 3), 2)
        self.assertEqual(media([1, 2, 3]), 2)
