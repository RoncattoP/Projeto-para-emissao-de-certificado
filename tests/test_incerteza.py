import math
import unittest

from schulz.formatacao import arredondar, fmt_ptbr
from schulz.incerteza import Componente, calcular, fator_k


class FatorKTest(unittest.TestCase):
    def test_limites_das_faixas_da_planilha(self):
        casos = {1: 13.97, 2: 4.53, 3: 3.31, 4: 2.87, 5: 2.65, 6: 2.52, 7: 2.43, 8: 2.37, 9: 2.37, 10: 2.28,
                 11: 2.28, 12: 2.23, 13: 2.23, 14: 2.20, 16: 2.17, 18: 2.15, 20: 2.13, 24: 2.13, 25: 2.11,
                 30: 2.09, 35: 2.07, 40: 2.06, 50: 2.05, 60: 2.04, 80: 2.03, 99: 2.03, 100: 2.02, 101: 2.00,
                 4000: 2.00, math.inf: 2.00}
        for veff, k in casos.items():
            with self.subTest(veff=veff):
                self.assertEqual(fator_k(veff), k)


class OrcamentoTest(unittest.TestCase):
    def test_quatro_componentes_iguais(self):
        o = calcular([Componente(f"c{i}", 1.0, 1.0, 1.0, 1000) for i in range(4)])
        self.assertAlmostEqual(o.uc, 2.0)
        self.assertEqual(o.veff, 4000)  # 2^4 / (4 * 1^4 / 1000)
        self.assertEqual(o.k, 2.00)
        self.assertAlmostEqual(o.U, 4.0)

    def test_um_componente_com_um_grau_de_liberdade(self):
        o = calcular([Componente("s", 1.0, 1.0, 1.0, 1)])
        self.assertEqual((o.uc, o.veff, o.k), (1.0, 1, 13.97))
        self.assertAlmostEqual(o.U, 13.97)

    def test_divisor_e_sensibilidade(self):
        c = Componente("x", valor=3.0, divisor=math.sqrt(3), ci=2.0, graus=50)
        self.assertAlmostEqual(c.u, math.sqrt(3))
        self.assertAlmostEqual(c.ui, 2 * math.sqrt(3))

    def test_graus_de_liberdade_efetivos_welch_satterthwaite(self):
        comps = [Componente("a", 2.0, 1.0, 1.0, 9), Componente("b", 1.0, 1.0, 1.0, 1000)]
        uc = math.sqrt(4 + 1)
        esperado = int(uc ** 4 / (2.0 ** 4 / 9 + 1.0 ** 4 / 1000))  # 25 / 1,77878 = 14,05
        o = calcular(comps)
        self.assertEqual(o.veff, esperado)
        self.assertEqual(o.veff, 14)
        self.assertEqual(o.k, 2.20)

    def test_valida_entradas(self):
        with self.assertRaises(ValueError):
            calcular([])
        with self.assertRaises(ValueError):
            calcular([Componente("x", 1.0, 0.0)])
        with self.assertRaises(ValueError):
            calcular([Componente("x", 1.0, 1.0, 1.0, 0)])

    def test_incerteza_impressa_arredonda_como_o_excel(self):
        o = calcular([Componente("x", 2.0769, 1.0, 1.0, 1000)])  # U = 2,0769 * 2,00 = 4,1538 um
        self.assertEqual(o.U_mm_certificado, 0.004)
        o2 = calcular([Componente("x", 1.25, 1.0, 1.0, 1000)])  # U = 2,5 um -> 0,0025 mm -> 0,003 (metade para cima)
        self.assertEqual(o2.U_mm_certificado, 0.003)


class FormatacaoTest(unittest.TestCase):
    def test_arredondamento_metade_para_longe_do_zero(self):
        self.assertEqual(arredondar(2.675, 2), 2.68)  # round() do Python devolve 2.67
        self.assertEqual(arredondar(0.0025, 3), 0.003)
        self.assertEqual(arredondar(-0.0025, 3), -0.003)
        self.assertEqual(arredondar(6.0787295, 3), 6.079)

    def test_formato_brasileiro(self):
        self.assertEqual(fmt_ptbr(6.0787295), "6,079")
        self.assertEqual(fmt_ptbr(-0.01), "-0,010")
        self.assertEqual(fmt_ptbr(0.0), "0,000")
        self.assertEqual(fmt_ptbr(-0.0004), "0,000")  # sem "-0,000"
        self.assertEqual(fmt_ptbr(16.9684482, 2), "16,97")
        self.assertEqual(fmt_ptbr(None), "-")


if __name__ == "__main__":
    unittest.main()
