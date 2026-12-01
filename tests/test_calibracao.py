import math
import unittest

from schulz.calibracao import (APROVADO, NAO_AVALIADO, REPROVADO, Avaliacao, Parametro, avaliar,
                               resultado_geral)


def bilateral(media_alvo: float) -> Parametro:
    """Diâmetro de 10,000 mm com tolerância de +-0,010, medido duas vezes em torno de media_alvo."""
    return Parametro("DIAMETRO", 10.0, 0.01, -0.01, media_alvo - 0.001, media_alvo + 0.001)


def geometrica(media_alvo: float) -> Parametro:
    return Parametro("POSICAO", 0.0, 0.1, 0.0, media_alvo, media_alvo)


class CalculosTest(unittest.TestCase):
    def test_media_desvio_e_erro(self):
        p = Parametro("X", 10.0, 0.01, -0.01, 1.0, 1.2)
        self.assertAlmostEqual(p.media, 1.1)
        self.assertAlmostEqual(p.desvio_padrao, math.sqrt(0.02))  # DESVPAD amostral de dois valores
        self.assertAlmostEqual(p.erro, 1.1 - 10.0)
        self.assertAlmostEqual(p.limite_superior, 10.01)
        self.assertAlmostEqual(p.limite_inferior, 9.99)

    def test_rh24_sem_medida_nao_calcula(self):
        p = Parametro("X", 10.0, 0.01, -0.01, 10.0, None)
        self.assertIsNone(p.media)
        self.assertIsNone(p.desvio_padrao)
        self.assertIsNone(p.erro)
        a = avaliar(p, 0.002)
        self.assertEqual(a.status, NAO_AVALIADO)
        self.assertIn("RH24", a.motivo)

    def test_rh25_sem_tolerancia_nao_classifica(self):
        a = avaliar(Parametro("X", 10.0, None, -0.01, 10.0, 10.0), 0.002)
        self.assertEqual(a.status, NAO_AVALIADO)
        self.assertIn("RH25", a.motivo)


class RegraDeAprovacaoTest(unittest.TestCase):
    def test_dentro_da_tolerancia(self):
        self.assertEqual(avaliar(bilateral(10.005), 0.002).status, APROVADO)

    def test_acima_do_limite_superior_com_incerteza(self):
        a = avaliar(bilateral(10.009), 0.002)  # 10,009 + 0,002 = 10,011 > 10,010
        self.assertEqual(a.status, REPROVADO)
        self.assertIn("superior", a.motivo)

    def test_abaixo_do_limite_inferior_com_incerteza(self):
        a = avaliar(bilateral(9.991), 0.002)  # 9,991 - 0,002 = 9,989 < 9,990
        self.assertEqual(a.status, REPROVADO)
        self.assertIn("inferior", a.motivo)

    def test_sinal_corrigido_diametro_dentro_nao_e_reprovado(self):
        # Na planilha original, nominal - Tol.- (com Tol.- negativa) reprovaria este diâmetro.
        self.assertEqual(avaliar(bilateral(10.0), 0.002).status, APROVADO)

    def test_limite_exato_e_aceito(self):
        p = Parametro("X", 10.0, 0.5, -0.5, 10.0, 10.0)
        self.assertEqual(avaliar(p, 0.5).status, APROVADO)  # 10,0 + 0,5 == 10,5

    def test_caracteristica_geometrica_sem_limite_inferior(self):
        self.assertTrue(geometrica(0.001).geometrica)
        self.assertEqual(avaliar(geometrica(0.001), 0.002).status, APROVADO)  # média < U, mas só vale o limite superior
        self.assertEqual(avaliar(geometrica(0.099), 0.002).status, REPROVADO)
        self.assertEqual(avaliar(geometrica(0.43), 0.002).status, REPROVADO)

    def test_tolerancia_unilateral_dimensional_mantem_limite_inferior(self):
        p = Parametro("X", 5.0, 0.1, 0.0, 5.0, 5.0)  # nominal diferente de zero: não é geométrica
        self.assertFalse(p.geometrica)
        self.assertEqual(avaliar(p, 0.002).status, REPROVADO)

    def test_cc05_tolerancia_inferior_positiva_e_inconsistente(self):
        a = avaliar(Parametro("X", 10.0, 0.01, 0.01, 10.0, 10.0), 0.002)
        self.assertEqual(a.status, NAO_AVALIADO)
        self.assertIn("Tol. -", a.motivo)


class ResultadoGeralTest(unittest.TestCase):
    def _a(self, status):
        return Avaliacao(Parametro("P", 0, 0, 0, 0, 0), status)

    def test_combinacoes(self):
        self.assertEqual(resultado_geral([self._a(APROVADO), self._a(APROVADO)]), APROVADO)
        self.assertEqual(resultado_geral([self._a(APROVADO), self._a(REPROVADO)]), REPROVADO)
        self.assertEqual(resultado_geral([self._a(APROVADO), self._a(NAO_AVALIADO)]), NAO_AVALIADO)
        self.assertEqual(resultado_geral([self._a(REPROVADO), self._a(NAO_AVALIADO)]), REPROVADO)
        self.assertEqual(resultado_geral([]), NAO_AVALIADO)


if __name__ == "__main__":
    unittest.main()
