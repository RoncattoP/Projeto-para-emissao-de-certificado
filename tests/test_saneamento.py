import unittest
from datetime import date, datetime

from schulz.saneamento import NAO_APLICAVEL, NAO_CONSTA, Saneador, chave_busca, marcador_provisorio


def regras(s: Saneador) -> set[str]:
    return {o.regra for o in s.ocorrencias}


class TextoTest(unittest.TestCase):
    def test_log_guarda_o_valor_tratado(self):
        s = Saneador()
        self.assertEqual(s.texto("  Ana   Souza ", "nome"), "Ana Souza")
        self.assertEqual({(o.regra, o.original, o.tratado) for o in s.ocorrencias},
                         {("RH30", "  Ana   Souza ", "Ana Souza"), ("RH28", "  Ana   Souza ", "Ana Souza")})
        self.assertEqual(s.codigo("703. 1", "tag"), "703.1")
        self.assertEqual(s.ocorrencias[-1].tratado, "703.1")

    def test_trata_espacos_e_marcadores(self):
        casos = [
            ("  Metrologia  ", "Metrologia", "RH28"),
            ("  Metrologia", "Metrologia", "RH26"),
            ("Metrologia  ", "Metrologia", "RH27"),
            ("Setor  A", "Setor A", "RH29"),
            ("Setor    A", "Setor A", "RH30"),
            ("A\tB", "A B", "RH31"),
            ("A\nB", "A B", "RH32"),
            ("“Teste”", "Teste", "RH58"),
            ("a\u0007b", "ab", "RH42"),
            ("---", None, "RH03"),
            ("----", None, "RH04"),
            ("--", None, "RH05"),
            ("?", None, "RH06"),
            ("??", None, "RH07"),
            ("???", None, "RH08"),
            ("   ", None, "RH02"),
            ("", None, "RH01"),
            ("Não informado", None, "RH09"),
            ("Não consta", NAO_CONSTA, "RH10"),
            ("não se aplica", NAO_APLICAVEL, "RH11"),
            ("N/A", NAO_APLICAVEL, "RH12"),
            ("........", None, "RH59"),
        ]
        for entrada, esperado, regra in casos:
            with self.subTest(entrada=entrada):
                s = Saneador()
                self.assertEqual(s.texto(entrada, "campo"), esperado)
                self.assertIn(regra, regras(s))

    def test_na_com_significado_de_ausencia(self):
        s = Saneador()
        self.assertIsNone(s.texto("N/A", "campo", na_ausente=True))
        self.assertIn("RH13", regras(s))

    def test_ausente_obrigatorio_e_opcional(self):
        s = Saneador()
        self.assertIsNone(s.texto(None, "responsavel", obrigatorio=True))
        self.assertEqual([r.regra for r in s.rejeicoes], ["RH19"])
        s2 = Saneador()
        self.assertIsNone(s2.texto("---", "serie"))
        self.assertEqual(s2.rejeicoes, [])
        self.assertIn("RH20", regras(s2))

    def test_texto_preserva_conteudo_valido(self):
        s = Saneador()
        self.assertEqual(s.texto("Maria da Conceição (Setor A) - XYZ/26", "nome"), "Maria da Conceição (Setor A) - XYZ/26")
        self.assertEqual(s.ocorrencias, [])


class NumeroTest(unittest.TestCase):
    def test_conversoes(self):
        casos = [("20,4", 20.4), ("1.234,56", 1234.56), ("1.234.567", 1234567.0), ("2,5E-3", 0.0025),
                 (12, 12.0), (0.5, 0.5), ("-0,01", -0.01), ("0", 0.0), (0, 0.0)]
        for entrada, esperado in casos:
            with self.subTest(entrada=entrada):
                s = Saneador()
                self.assertAlmostEqual(s.numero(entrada, "n"), esperado)

    def test_unidade_separada(self):
        s = Saneador()
        self.assertEqual(s.numero_com_unidade("20,4°", "temperatura"), (20.4, "°"))
        self.assertIn("RH57", regras(s))
        self.assertEqual(Saneador().numero_com_unidade("5 µm", "u"), (5.0, "µm"))

    def test_vazio_nao_vira_zero(self):
        s = Saneador()
        self.assertIsNone(s.numero("", "medida"))
        self.assertIn("RH16", regras(s))
        self.assertEqual(s.rejeicoes, [])

    def test_zero_valido_e_zero_como_ausencia(self):
        s = Saneador()
        self.assertEqual(s.numero(0, "nominal"), 0.0)
        s2 = Saneador()
        self.assertIsNone(s2.numero(0, "medida", zero_ausente=True))
        self.assertIn("RH18", regras(s2))

    def test_obrigatorio_ausente_e_invalido(self):
        s = Saneador()
        self.assertIsNone(s.numero(None, "medida", obrigatorio=True))
        self.assertIn("RH19", [r.regra for r in s.rejeicoes])
        s2 = Saneador()
        self.assertIsNone(s2.numero("abc", "medida"))
        self.assertEqual(len(s2.rejeicoes), 1)
        s3 = Saneador()
        self.assertIsNone(s3.numero(True, "medida"))
        self.assertEqual(len(s3.rejeicoes), 1)
        s4 = Saneador()
        self.assertIsNone(s4.numero(float("nan"), "medida"))
        self.assertEqual(len(s4.rejeicoes), 1)


class DataTest(unittest.TestCase):
    def test_formatos_validos(self):
        for entrada in ("26/08/2026", "26-08-2026", "26.08.2026", "2026-08-26", "2026-08-26 10:30"):
            with self.subTest(entrada=entrada):
                self.assertEqual(Saneador().data(entrada, "d"), date(2026, 8, 26))
        d = datetime(2026, 8, 26, 16, 47)
        self.assertEqual(Saneador().data(d, "d"), d)

    def test_data_ficticia_vazia_e_invalida(self):
        s = Saneador()
        self.assertIsNone(s.data("00/00/0000", "d"))
        self.assertIn("RH14", regras(s))
        s2 = Saneador()
        self.assertIsNone(s2.data("", "d"))
        self.assertIn("RH15", regras(s2))
        s3 = Saneador()
        self.assertIsNone(s3.data("31/02/2026", "d"))
        self.assertEqual(len(s3.rejeicoes), 1)
        s4 = Saneador()
        self.assertIsNone(s4.data(None, "d", obrigatorio=True))
        self.assertIn("RH19", [r.regra for r in s4.rejeicoes])


class IdentificadoresTest(unittest.TestCase):
    def test_codigo(self):
        self.assertEqual(Saneador().codigo("999.0001", "tag"), "999.0001")
        self.assertEqual(Saneador().codigo("4\\26", "proc"), "4\\26")
        s = Saneador()
        self.assertEqual(s.codigo("703 1208", "tag"), "7031208")
        self.assertIn("RH38", regras(s))
        s2 = Saneador()
        self.assertIsNone(s2.codigo("70#3", "tag"))
        self.assertEqual([r.regra for r in s2.rejeicoes], ["RH48"])
        self.assertEqual(Saneador().codigo("Não consta", "tag"), NAO_CONSTA)

    def test_matricula_preserva_original_e_cria_chave(self):
        s = Saneador()
        self.assertEqual(s.matricula("12345-6"), ("12345-6", "123456"))
        self.assertIn("RH50", regras(s))
        s2 = Saneador()
        self.assertEqual(s2.matricula("abc"), (None, None))
        self.assertEqual(len(s2.rejeicoes), 1)
        self.assertEqual(Saneador().matricula("12345"), ("12345", "12345"))

    def test_email(self):
        s = Saneador()
        self.assertEqual(s.email(" Fulano@Schulz.COM ", "email"), "fulano@schulz.com")
        self.assertTrue({"RH53"} <= regras(s))
        s2 = Saneador()
        self.assertEqual(s2.email("ful ano@x.com", "email"), "fulano@x.com")
        self.assertIn("RH39", regras(s2))
        s3 = Saneador()
        self.assertIsNone(s3.email("semarroba", "email"))
        self.assertEqual([r.regra for r in s3.rejeicoes], ["RH54"])

    def test_numero_de_certificado(self):
        self.assertEqual(Saneador().numero_certificado("00091/2026"), "00091/2026")
        s = Saneador()
        self.assertIsNone(s.numero_certificado("91-2026"))
        self.assertEqual([r.regra for r in s.rejeicoes], ["RH49"])

    def test_cnpj(self):
        formatado, chave = Saneador().cnpj("11.222.333/0001-81")  # número fictício, só o formato importa
        self.assertEqual((formatado, chave), ("11.222.333/0001-81", "11222333000181"))
        s = Saneador()
        self.assertEqual(s.cnpj("11222333000181")[0], "11.222.333/0001-81")
        self.assertIn("RH51", regras(s))
        s2 = Saneador()
        self.assertEqual(s2.cnpj("1122233300018"), (None, None))
        self.assertEqual([r.regra for r in s2.rejeicoes], ["RH52"])

    def test_chave_de_busca_e_marcador_provisorio(self):
        self.assertEqual(chave_busca("Maria  da Conceição"), "MARIA DA CONCEICAO")
        self.assertTrue(marcador_provisorio("XX"))
        self.assertTrue(marcador_provisorio(" yy "))
        self.assertFalse(marcador_provisorio("Xavier"))
        self.assertFalse(marcador_provisorio(None))

    def test_resumo_conta_por_regra(self):
        s = Saneador()
        s.texto("---", "a")
        s.texto("---", "b")
        self.assertEqual(s.resumo()["RH03"], 2)


if __name__ == "__main__":
    unittest.main()
