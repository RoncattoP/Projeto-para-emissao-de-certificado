import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from schulz.persistencia import (CertificadoDuplicado, ErroPersistencia, ESQUEMA_BASE, conectar,
                                 consultar_certificado, gravar_importacao, historico_importacoes,
                                 listar_certificados, ocorrencias_do_certificado, preparar, registrar_recusa)
from schulz.relatorio import conclusao, linhas_resultado, resumo_texto
from tests.dados_ficticios import fabricar_importacao

RAIZ = Path(__file__).resolve().parent.parent


def normalizar_sql(sql: str) -> str:
    sem_comentarios = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"\s+", " ", sem_comentarios).strip().lower()


def contar(con, tabela: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


class EsquemaTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "t.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_esquema_base_igual_ao_03_banco_sql(self):
        arquivo = (RAIZ / "03_banco.sql").read_text(encoding="utf-8")
        self.assertEqual(normalizar_sql(ESQUEMA_BASE), normalizar_sql(arquivo))

    def test_cria_tabelas_e_colunas_e_e_idempotente(self):
        con = conectar(self.db)
        preparar(con)
        preparar(con)
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"tecnico", "equipamento", "medicao", "padrao", "certificado", "importacao_log",
                         "ocorrencia_saneamento"} <= tabelas)
        colunas = {r[1] for r in con.execute("PRAGMA table_info(medicao)")}
        self.assertTrue({"medida_1", "medida_2", "desvio_padrao", "erro", "id_certificado"} <= colunas)
        con.close()

    def test_banco_da_av3_continua_funcionando_apos_a_extensao(self):
        antigo = sqlite3.connect(self.db)
        antigo.executescript((RAIZ / "03_banco.sql").read_text(encoding="utf-8"))
        antigo.execute("INSERT INTO tecnico (nome_tecnico, matricula, email, setor) VALUES ('Ana', '001', 'a@x.com', 'Metrologia')")
        antigo.commit()
        antigo.close()
        con = conectar(self.db)
        self.assertEqual(con.execute("SELECT nome_tecnico, email FROM tecnico").fetchone()[:], ("Ana", "a@x.com"))
        self.assertIn("matricula_chave", {r[1] for r in con.execute("PRAGMA table_info(tecnico)")})
        con.close()


class GravacaoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.con = conectar(Path(self._tmp.name) / "t.db")

    def tearDown(self):
        self.con.close()
        self._tmp.cleanup()

    def test_grava_tudo_em_uma_transacao(self):
        id_cert = gravar_importacao(self.con, fabricar_importacao())
        for tabela, esperado in (("certificado", 1), ("medicao", 4), ("tecnico", 1), ("equipamento", 1), ("padrao", 1),
                                 ("importacao_log", 1), ("ocorrencia_saneamento", 1)):
            with self.subTest(tabela=tabela):
                self.assertEqual(contar(self.con, tabela), esperado)
        tecnico = self.con.execute("SELECT * FROM tecnico").fetchone()
        self.assertEqual((tecnico["matricula"], tecnico["matricula_chave"], tecnico["email"]), ("12345-6", "123456", "NAO_CONSTA"))
        m = self.con.execute("SELECT * FROM medicao WHERE parametro_medido = 'DIAMETRO_A'").fetchone()
        self.assertAlmostEqual(m["tolerancia_min"], 9.99)   # limites absolutos, como no banco da AV 3
        self.assertAlmostEqual(m["tolerancia_max"], 10.01)
        self.assertAlmostEqual(m["valor_obtido"], 10.003)
        self.assertAlmostEqual(m["erro"], 0.003)
        self.assertEqual((m["medida_1"], m["medida_2"], m["id_certificado"], m["status_resultado"]), (10.002, 10.004, id_cert, "APROVADO"))
        reprovado = self.con.execute("SELECT status_resultado FROM medicao WHERE parametro_medido = 'DIAMETRO_B'").fetchone()
        self.assertEqual(reprovado[0], "REPROVADO")
        self.assertEqual(self.con.execute("SELECT situacao FROM importacao_log").fetchone()[0], "ACEITA")

    def test_certificado_duplicado_e_recusado_sem_gravar_nada(self):
        gravar_importacao(self.con, fabricar_importacao())
        with self.assertRaises(CertificadoDuplicado) as ctx:
            gravar_importacao(self.con, fabricar_importacao())
        self.assertTrue(ctx.exception.mesmo_arquivo)
        with self.assertRaises(CertificadoDuplicado) as ctx2:
            gravar_importacao(self.con, fabricar_importacao(sha256="b" * 64))
        self.assertFalse(ctx2.exception.mesmo_arquivo)
        self.assertEqual((contar(self.con, "certificado"), contar(self.con, "medicao")), (1, 4))

    def test_reaproveita_tecnico_e_equipamento(self):
        gravar_importacao(self.con, fabricar_importacao(numero="00001/2026"))
        gravar_importacao(self.con, fabricar_importacao(numero="00002/2026", sha256="c" * 64))
        self.assertEqual((contar(self.con, "certificado"), contar(self.con, "tecnico"), contar(self.con, "equipamento"),
                          contar(self.con, "padrao")), (2, 1, 1, 1))

    def test_cc04_matricula_ja_cadastrada_para_outro_nome(self):
        gravar_importacao(self.con, fabricar_importacao())
        with self.assertRaises(ErroPersistencia) as ctx:
            gravar_importacao(self.con, fabricar_importacao(numero="00002/2026", tecnico="Outra Pessoa", sha256="d" * 64))
        self.assertIn("CC04", str(ctx.exception))
        self.assertEqual(contar(self.con, "certificado"), 1)

    def test_nome_com_acento_diferente_nao_e_conflito(self):
        gravar_importacao(self.con, fabricar_importacao())
        gravar_importacao(self.con, fabricar_importacao(numero="00002/2026", tecnico="MARIA DA CONCEICAO SOUZA", sha256="e" * 64))
        self.assertEqual(contar(self.con, "tecnico"), 1)

    def test_importacao_bloqueada_nao_grava_e_vai_para_o_historico(self):
        imp = fabricar_importacao()
        imp.bloqueios.append("RN03: padrão fora da validade.")
        with self.assertRaises(ErroPersistencia):
            gravar_importacao(self.con, imp)
        self.assertEqual(contar(self.con, "certificado"), 0)
        registrar_recusa(self.con, imp)
        log = historico_importacoes(self.con)
        self.assertEqual((log[0]["situacao"], contar(self.con, "certificado")), ("BLOQUEADA", 0))
        self.assertIn("RN03", log[0]["detalhes"])

    def test_chave_estrangeira_impede_apagar_tecnico_com_certificado(self):
        gravar_importacao(self.con, fabricar_importacao())
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("DELETE FROM tecnico")


class ConsultaTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.con = conectar(Path(self._tmp.name) / "t.db")
        self.id_cert = gravar_importacao(self.con, fabricar_importacao())

    def tearDown(self):
        self.con.close()
        self._tmp.cleanup()

    def test_join_consolida_equipamento_tecnico_padrao_e_medicoes(self):
        c = consultar_certificado(self.con, self.id_cert)
        cab = c.cabecalho
        self.assertEqual((cab["numero"], cab["codigo_tag"], cab["nome_tecnico"], cab["padrao_codigo"]),
                         ("00001/2026", "TAG-001", "Maria da Conceição Souza", "PAD-1"))
        self.assertEqual([m["parametro_medido"] for m in c.medicoes], ["DIAMETRO_A", "POSICAO_A", "PLANICIDADE_A", "DIAMETRO_B"])
        self.assertTrue(all(m["codigo_tag"] == "TAG-001" and m["nome_tecnico"] for m in c.medicoes))
        self.assertEqual((c.aprovados, c.reprovados), (3, 1))
        self.assertIn("nota_incerteza", c.textos)

    def test_log_de_saneamento_ligado_ao_certificado(self):
        linhas = ocorrencias_do_certificado(self.con, self.id_cert)
        self.assertEqual([(l["regra"], l["original"], l["tratado"]) for l in linhas], [("RH10", "Não consta", "NAO_CONSTA")])

    def test_certificado_inexistente(self):
        with self.assertRaises(ErroPersistencia):
            consultar_certificado(self.con, 999)

    def test_listagem(self):
        linhas = listar_certificados(self.con)
        self.assertEqual(len(linhas), 1)
        self.assertEqual((linhas[0]["numero"], linhas[0]["resultado"]), ("00001/2026", "REPROVADO"))


class RelatorioTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.con = conectar(Path(self._tmp.name) / "t.db")
        self.c = consultar_certificado(self.con, gravar_importacao(self.con, fabricar_importacao()))

    def tearDown(self):
        self.con.close()
        self._tmp.cleanup()

    def test_linhas_voltam_para_tolerancias_relativas(self):
        d = linhas_resultado(self.c)[0]
        self.assertEqual((d.parametro, d.status), ("DIAMETRO_A", "APROVADO"))
        self.assertAlmostEqual(d.tol_mais, 0.01)
        self.assertAlmostEqual(d.tol_menos, -0.01)
        self.assertFalse(d.geometrica)
        self.assertTrue(linhas_resultado(self.c)[1].geometrica)

    def test_conclusao_e_resumo(self):
        self.assertEqual(conclusao(self.c), "REPROVADO (1 de 4 parâmetros fora da tolerância)")
        texto = resumo_texto(self.c)
        self.assertIn("Certificado nº 00001/2026", texto)
        self.assertIn("RESULTADO GERAL: REPROVADO", texto)
        self.assertIn("DIAMETRO_B", texto)


if __name__ == "__main__":
    unittest.main()
