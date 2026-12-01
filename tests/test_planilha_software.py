"""Importação da planilha real da Schulz.

A planilha tem dados reais de um colaborador e da empresa e NÃO faz parte do repositório.
Para rodar estes testes, aponte para o arquivo com a variável de ambiente
SCHULZ_PLANILHA_EXEMPLO. Sem ela, os testes são ignorados.
Os resultados são conferidos contra os valores que a própria planilha guardou,
então nenhum dado real fica escrito no código.
"""
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from schulz.calibracao import REPROVADO
from schulz.leitor_xlsx import Pasta
from schulz.planilha_software import ler_planilha_software

CAMINHO = os.environ.get("SCHULZ_PLANILHA_EXEMPLO")


def _alterar(origem: Path, destino: Path, aba: str, padrao: str, novo: str) -> None:
    """Copia a planilha trocando, no XML da aba indicada, o trecho que casa com 'padrao'."""
    with Pasta(origem) as p:
        parte = p._abas[aba][0]
    with zipfile.ZipFile(origem) as zin, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            dados = zin.read(item.filename)
            if item.filename == parte:
                texto, n = re.subn(padrao, novo, dados.decode("utf8"), count=1)
                assert n == 1, "o trecho a alterar não foi encontrado"
                dados = texto.encode("utf8")
            zout.writestr(item, dados)


@unittest.skipUnless(CAMINHO and Path(CAMINHO).is_file(), "defina SCHULZ_PLANILHA_EXEMPLO para rodar")
class PlanilhaRealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.imp = ler_planilha_software(CAMINHO)

    def test_importa_sem_bloqueios_nem_rejeicoes(self):
        self.assertEqual(self.imp.bloqueios, [])
        self.assertEqual(self.imp.rejeicoes, [])
        self.assertTrue(self.imp.pode_emitir)
        self.assertEqual(len(self.imp.sha256), 64)

    def test_dados_obrigatorios_do_certificado(self):
        i = self.imp
        for campo in ("numero_certificado", "data_calibracao", "solicitante", "tecnico_nome", "tecnico_matricula",
                      "equipamento_tag", "equipamento_nome", "signatario_nome", "padrao_codigo", "procedimento_nome"):
            with self.subTest(campo=campo):
                self.assertIsNotNone(getattr(i, campo))
        self.assertRegex(i.numero_certificado, r"^\d{5}/\d{4}$")

    def test_parametros_conferem_com_a_planilha(self):
        with Pasta(CAMINHO) as pasta:
            reg = pasta.aba("Registro")
            for i, p in enumerate(self.imp.parametros):
                linha = 30 + i
                with self.subTest(parametro=p.nome):
                    self.assertEqual(p.nome, reg.valor(f"B{linha}"))
                    self.assertAlmostEqual(p.media, reg.numero(f"H{linha}"), places=12)
                    self.assertAlmostEqual(p.desvio_padrao, reg.numero(f"I{linha}"), places=12)

    def test_erro_conferido_com_o_certificado_da_planilha(self):
        with Pasta(CAMINHO) as pasta:
            cert = pasta.aba("Certificado")
            for i, p in enumerate(self.imp.parametros):
                self.assertAlmostEqual(p.erro, cert.numero(f"I{35 + i}"), places=12)

    def test_incerteza_confere_com_a_planilha(self):
        with Pasta(CAMINHO) as pasta:
            inc = pasta.aba("Incerteza")
            o = self.imp.orcamento
            self.assertAlmostEqual(o.uc, inc.numero("G56"), places=9)
            self.assertEqual(o.veff, inc.numero("H57"))
            self.assertEqual(o.k, inc.numero("F58"))
            self.assertAlmostEqual(o.U, inc.numero("G58"), places=9)
            self.assertEqual(self.imp.incerteza_mm, pasta.aba("Registro").numero("D66"))

    def test_limite_superior_confere_com_as_marcas_rep_da_planilha(self):
        """A coluna L da planilha marca 'Rep' quando média + U passa do limite superior."""
        with Pasta(CAMINHO) as pasta:
            reg = pasta.aba("Registro")
            for i, a in enumerate(self.imp.avaliacoes):
                acima = reg.valor(f"L{30 + i}") == "Rep"
                with self.subTest(parametro=a.parametro.nome):
                    self.assertEqual("superior" in a.motivo, acima)

    def test_resultado_geral_e_coerente(self):
        reprovados = [a for a in self.imp.avaliacoes if a.status == REPROVADO]
        self.assertEqual(self.imp.resultado == REPROVADO, bool(reprovados))

    def test_rn03_padrao_vencido_bloqueia(self):
        with tempfile.TemporaryDirectory() as tmp:
            alterada = Path(tmp) / "vencido.xlsx"
            _alterar(Path(CAMINHO), alterada, "Complemento", r"2026-08-26T16:47:10\.[0-9]+", "2026-09-15T10:00:00")
            imp = ler_planilha_software(alterada)
            self.assertTrue(any(b.startswith("RN03") for b in imp.bloqueios))
            self.assertFalse(imp.pode_emitir)

    def test_rh23_sem_signatario_bloqueia(self):
        with tempfile.TemporaryDirectory() as tmp:
            alterada = Path(tmp) / "sem_signatario.xlsx"
            _alterar(Path(CAMINHO), alterada, "Protocolo", r'(<c r="F1"[^>]*>)<v>\d+</v>', r"\g<1><v>2</v>")
            imp = ler_planilha_software(alterada)
            self.assertTrue(any(b.startswith("RH23") for b in imp.bloqueios))
            self.assertFalse(imp.pode_emitir)


class ImportacaoSemPlanilhaRealTest(unittest.TestCase):
    """Casos que não dependem da planilha real."""

    def test_cc01_arquivo_inexistente(self):
        imp = ler_planilha_software("nao_existe.xlsx")
        self.assertTrue(imp.bloqueios and imp.bloqueios[0].startswith("CC01"))
        self.assertFalse(imp.pode_emitir)

    def test_cc01_estrutura_fora_do_esperado(self):
        from tests.xlsx_sintetico import criar_xlsx
        with tempfile.TemporaryDirectory() as tmp:
            arquivo = criar_xlsx(Path(tmp) / "simples.xlsx")
            imp = ler_planilha_software(arquivo)
            self.assertTrue(any("faltam as abas" in b for b in imp.bloqueios))
            self.assertFalse(imp.pode_emitir)


if __name__ == "__main__":
    unittest.main()
