"""Importação de calibração com dados inventados, para testar sem a planilha real."""
from __future__ import annotations

import struct
import zlib
from datetime import date

from schulz import calibracao as cal
from schulz.incerteza import Componente, calcular
from schulz.planilha_software import ImportacaoCalibracao
from schulz.saneamento import NAO_APLICAVEL, NAO_CONSTA, Ocorrencia


def png_minimo() -> bytes:
    """PNG de 1x1 pixel, para testar o logotipo sem arquivos externos."""
    def bloco(tipo: bytes, dados: bytes) -> bytes:
        corpo = tipo + dados
        return struct.pack(">I", len(dados)) + corpo + struct.pack(">I", zlib.crc32(corpo) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x1f\x3a\x7a")
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", idat) + bloco(b"IEND", b"")


def fabricar_importacao(numero: str = "00001/2026", matricula: str = "12345-6", chave: str = "123456",
                        tecnico: str = "Maria da Conceição Souza", tag: str = "TAG-001",
                        sha256: str = "a" * 64, com_logo: bool = False) -> ImportacaoCalibracao:
    parametros = [
        cal.Parametro("DIAMETRO_A", 10.0, 0.01, -0.01, 10.002, 10.004),
        cal.Parametro("POSICAO_A", 0.0, 0.1, 0.0, 0.03, 0.05),
        cal.Parametro("PLANICIDADE_A", 0.0, 0.05, 0.0, 0.002, 0.003),
        cal.Parametro("DIAMETRO_B", 25.0, 0.02, -0.02, 25.030, 25.032),  # acima do limite: reprovado
    ]
    orcamento = calcular([Componente("dispersão", 0.7, 1.414, 1.0, 1), Componente("padrão", 0.4, 2.0, 1.0, 1000),
                          Componente("resolução", 0.1, 3.464, 1.0, 1000)])
    imp = ImportacaoCalibracao(
        arquivo="ficticio.xlsx", sha256=sha256, numero_certificado=numero, data_calibracao=date(2026, 5, 10),
        proxima_calibracao=date(2028, 5, 10), solicitante="Setor A", temperatura_c=20.2,
        tecnico_nome=tecnico, tecnico_matricula=matricula, tecnico_matricula_chave=chave, tecnico_setor="Metrologia",
        signatario_nome="Carlos Pereira Lima", signatario_cargo="Signatário Autorizado",
        equipamento_codigo_sistema="100", equipamento_tag=tag, equipamento_nome="Gabarito de controle",
        equipamento_modelo=NAO_APLICAVEL, equipamento_fabricante=NAO_CONSTA, equipamento_serie=None,
        procedimento_nome="Calibração de gabarito", procedimento_numero="1\\26", procedimento_codigo="PRC-001",
        procedimento_revisao="1", padrao_codigo="PAD-1", padrao_descricao="Máquina de medição por coordenadas",
        padrao_fabricante="Fabricante X", padrao_certificado="999000111", padrao_data_calibracao=date(2025, 1, 10),
        padrao_proxima_calibracao=date(2026, 12, 31),
        observacoes="*Observação de teste.",
        textos={"metodo": "O instrumento foi medido por coordenadas, com a média de duas medições.",
                "temperatura": "Os resultados estão referenciados a temperatura de 20° Celsius.",
                "nota_incerteza": "* Nota de incerteza de teste, com k = 2,23 e veff = 12.",
                "nota_resultados": "* Os resultados referem-se ao instrumento submetido a calibração.",
                "nota_reproducao": "* Não é permitida a reprodução parcial deste certificado.",
                "nota_final": "* Finalização do relatório.",
                "rodape_1": "Laboratório de Teste - Rua Exemplo, 100 - Cidade Teste",
                "rodape_2": "C.N.P.J. 11.222.333/0001-81 - e-mail teste@exemplo.com"},
        logo=png_minimo() if com_logo else None,
        parametros=parametros, orcamento=orcamento, incerteza_mm=orcamento.U_mm_certificado,
        ocorrencias=[Ocorrencia("RH10", "equipamento_fabricante", "Não consta", NAO_CONSTA, "'Não consta' padronizado")],
    )
    imp.avaliacoes = [cal.avaliar(p, imp.incerteza_mm) for p in parametros]
    imp.resultado = cal.resultado_geral(imp.avaliacoes)
    return imp
