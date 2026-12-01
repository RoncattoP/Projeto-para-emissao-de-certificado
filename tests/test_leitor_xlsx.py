import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

from schulz.leitor_xlsx import ErroPlanilha, Pasta, coluna_para_numero, numero_para_coluna, verificar_arquivo
from tests.xlsx_sintetico import criar_xlsx


class LeitorXlsxTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _abrir(self, **kw):
        return Pasta(criar_xlsx(self.dir / "a.xlsx", **kw))

    def test_formato_padrao_valores_e_tipos(self):
        with self._abrir() as p:
            aba = p.aba("Dados")
            self.assertEqual(aba.valor("A1"), "Olá")
            self.assertEqual(aba.valor("B1"), "Texto compartilhado")
            self.assertEqual(aba.valor("A2"), 12.5)
            self.assertEqual(aba.valor("A3"), 7)
            self.assertIsInstance(aba.valor("A3"), int)
            self.assertEqual(aba.valor("A4"), date(2026, 8, 26))
            self.assertEqual(aba.valor("A7"), "em linha")
            self.assertIs(aba.valor("A8"), True)
            self.assertEqual(aba.valor("A9"), "xy")

    def test_formula_guarda_valor_calculado_e_texto(self):
        with self._abrir() as p:
            celula = p.aba("Dados")["A6"]
            self.assertEqual(celula.valor, 25)
            self.assertEqual(celula.formula, "A2*2")

    def test_formato_estrito_com_datas_iso(self):
        with self._abrir(estrito=True) as p:
            aba = p.aba("Dados")
            self.assertEqual(aba.valor("A1"), "Olá")
            self.assertEqual(aba.valor("A10"), datetime(2026, 8, 26, 16, 47, 10))
            self.assertEqual(aba.valor("A11"), time(4, 17, 0))

    def test_celulas_com_erro_sao_identificadas(self):
        with self._abrir() as p:
            aba = p.aba("Dados")
            self.assertTrue(aba["A5"].erro)
            self.assertEqual(aba.celulas_com_erro(), ["A5"])
            self.assertEqual(aba.celulas_com_erro(range(1, 3)), [])

    def test_celula_inexistente_e_vazia(self):
        with self._abrir() as p:
            self.assertTrue(p.aba("Dados")["Z99"].vazia)
            self.assertIsNone(p.aba("Dados").valor("Z99"))

    def test_abas_ocultas_e_macros(self):
        with self._abrir(com_macros=True) as p:
            self.assertEqual(p.nomes(), ["Dados", "Oculta"])
            self.assertEqual(p.estado("Oculta"), "hidden")
            self.assertTrue(p.tem_macros)
        with self._abrir() as p:
            self.assertFalse(p.tem_macros)

    def test_aba_inexistente(self):
        with self._abrir() as p:
            with self.assertRaises(ErroPlanilha):
                p.aba("Nao existe")

    def test_cc01_arquivo_inexistente_extensao_e_corrompido(self):
        self.assertTrue(verificar_arquivo(self.dir / "nao_existe.xlsx"))
        txt = self.dir / "a.txt"
        txt.write_text("oi")
        self.assertTrue(any("Extensão" in m for m in verificar_arquivo(txt)))
        falso = self.dir / "falso.xlsx"
        falso.write_bytes(b"isto nao e um zip")
        self.assertTrue(any("corrompida" in m or "inválida" in m for m in verificar_arquivo(falso)))
        vazio = self.dir / "vazio.xlsx"
        vazio.write_bytes(b"")
        self.assertTrue(any("vazio" in m for m in verificar_arquivo(vazio)))
        self.assertEqual(verificar_arquivo(criar_xlsx(self.dir / "ok.xlsx")), [])
        with self.assertRaises(ErroPlanilha):
            Pasta(falso)

    def test_conversao_de_colunas(self):
        for letra, numero in (("A", 1), ("Z", 26), ("AA", 27), ("AZ", 52)):
            self.assertEqual(coluna_para_numero(letra), numero)
            self.assertEqual(numero_para_coluna(numero), letra)


if __name__ == "__main__":
    unittest.main()
