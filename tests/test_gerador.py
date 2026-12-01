import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gerador", RAIZ / "07_gerador_certificado.py")
gerador = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gerador)

TEM_REPORTLAB = importlib.util.find_spec("reportlab") is not None
PLANILHA = os.environ.get("SCHULZ_PLANILHA_EXEMPLO")


class GeradorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_arquivo_inexistente(self):
        r = gerador.processar(self.dir / "nao_existe.xlsx", self.dir / "t.db", self.dir)
        self.assertEqual(r.situacao, gerador.ERRO)

    def test_arquivo_corrompido_e_recusado_e_registrado(self):
        ruim = self.dir / "corrompido.xlsx"
        ruim.write_bytes(b"isto nao e um xlsx")
        r = gerador.processar(ruim, self.dir / "t.db", self.dir)
        self.assertEqual(r.situacao, gerador.RECUSADO)
        self.assertIn("CC01", r.mensagens[0])
        self.assertEqual(gerador.main(["--historico", "--banco", str(self.dir / "t.db")]), 0)

    @unittest.skipUnless(PLANILHA and Path(PLANILHA).is_file(), "defina SCHULZ_PLANILHA_EXEMPLO")
    def test_fluxo_completo_e_duplicidade(self):
        r = gerador.processar(PLANILHA, self.dir / "t.db", self.dir / "saida", emitir_pdf=TEM_REPORTLAB)
        self.assertTrue(r.ok, r.mensagens)
        self.assertIn("RESULTADO GERAL", r.resumo)
        if TEM_REPORTLAB:
            self.assertTrue(r.pdf.is_file())
        de_novo = gerador.processar(PLANILHA, self.dir / "t.db", self.dir / "saida")
        self.assertEqual(de_novo.situacao, gerador.DUPLICADO)


if __name__ == "__main__":
    unittest.main()
