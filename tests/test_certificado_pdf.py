import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from schulz.persistencia import conectar, consultar_certificado, gravar_importacao
from tests.dados_ficticios import fabricar_importacao

TEM_REPORTLAB = importlib.util.find_spec("reportlab") is not None


@unittest.skipUnless(TEM_REPORTLAB, "instale a biblioteca reportlab para testar o PDF")
class CertificadoPdfTest(unittest.TestCase):
    def _gerar(self, **kw) -> bytes:
        from schulz.certificado_pdf import gerar_certificado_pdf
        with tempfile.TemporaryDirectory() as tmp:
            con = conectar(Path(tmp) / "t.db")
            c = consultar_certificado(con, gravar_importacao(con, fabricar_importacao(**kw)))
            destino = gerar_certificado_pdf(c, Path(tmp) / "saida" / "cert.pdf")
            con.close()
            self.assertTrue(destino.is_file())
            return destino.read_bytes()

    @staticmethod
    def _paginas(pdf: bytes) -> int:
        return len(re.findall(rb"/Type\s*/Page[^s]", pdf))

    def test_gera_pdf_valido_com_certificado_e_anexo(self):
        pdf = self._gerar()
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
        self.assertEqual(self._paginas(pdf), 2)  # página do certificado + anexo de conformidade

    def test_logotipo_do_banco_e_aceito(self):
        pdf = self._gerar(com_logo=True)
        self.assertEqual(self._paginas(pdf), 2)
        self.assertIn(b"/Subtype /Image", pdf)

    def test_sem_logotipo_usa_texto_de_reserva(self):
        pdf = self._gerar(com_logo=False)
        self.assertNotIn(b"/Subtype /Image", pdf)

    def test_muitos_parametros_geram_mais_paginas(self):
        from schulz import calibracao as cal
        from schulz.certificado_pdf import gerar_certificado_pdf
        with tempfile.TemporaryDirectory() as tmp:
            con = conectar(Path(tmp) / "t.db")
            imp = fabricar_importacao()
            imp.parametros = [cal.Parametro(f"PARAMETRO_{i:02d}", 10.0, 0.01, -0.01, 10.0, 10.001) for i in range(35)]
            imp.avaliacoes = [cal.avaliar(p, imp.incerteza_mm) for p in imp.parametros]
            imp.resultado = cal.resultado_geral(imp.avaliacoes)
            c = consultar_certificado(con, gravar_importacao(con, imp))
            pdf = gerar_certificado_pdf(c, Path(tmp) / "c.pdf").read_bytes()
            con.close()
        self.assertGreaterEqual(self._paginas(pdf), 3)


if __name__ == "__main__":
    unittest.main()
