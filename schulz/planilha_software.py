"""Importação da "Planilha do Software com a Calibração do Dispositivo" da Schulz.

Lê as abas Complemento, Registro, Padrões, Protocolo, Importação e Incerteza, aplica o
saneamento (RH), recalcula médias, erros e incerteza, confere com os valores gravados
na própria planilha (CC05) e decide se o certificado pode ser emitido (CC06, RN03, RH23).
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from . import calibracao as cal
from .incerteza import Componente, Orcamento, calcular
from .leitor_xlsx import ErroPlanilha, Pasta
from .saneamento import Ocorrencia, Rejeicao, Saneador, marcador_provisorio

ABAS_OBRIGATORIAS = ("Registro", "Incerteza", "Certificado", "Protocolo", "Padrões", "Complemento", "Importação")
PRIMEIRA_LINHA_DADOS = 7
MAX_PARAMETROS = 35
TOLERANCIA_CONFERENCIA = 1e-9


@dataclass
class ImportacaoCalibracao:
    arquivo: str = ""
    sha256: str = ""
    # cabeçalho do certificado
    numero_certificado: str | None = None
    data_calibracao: date | None = None
    proxima_calibracao: date | None = None
    solicitante: str | None = None
    temperatura_c: float | None = None
    # pessoas
    tecnico_nome: str | None = None
    tecnico_matricula: str | None = None
    tecnico_matricula_chave: str | None = None
    tecnico_setor: str | None = None
    signatario_nome: str | None = None
    signatario_cargo: str | None = None
    # equipamento calibrado
    equipamento_codigo_sistema: str | None = None
    equipamento_tag: str | None = None
    equipamento_nome: str | None = None
    equipamento_modelo: str | None = None
    equipamento_fabricante: str | None = None
    equipamento_serie: str | None = None
    # procedimento e padrão
    procedimento_nome: str | None = None
    procedimento_numero: str | None = None
    procedimento_codigo: str | None = None
    procedimento_revisao: str | None = None
    padrao_codigo: str | None = None
    padrao_descricao: str | None = None
    padrao_fabricante: str | None = None
    padrao_certificado: str | None = None
    padrao_data_calibracao: date | None = None
    padrao_proxima_calibracao: date | None = None
    # textos fixos do modelo de certificado e logotipo (vêm da planilha da empresa)
    observacoes: str | None = None
    textos: dict[str, str] = field(default_factory=dict)
    logo: bytes | None = None
    # medições e resultados
    programa_medicao: str | None = None
    parametros: list[cal.Parametro] = field(default_factory=list)
    orcamento: Orcamento | None = None
    incerteza_mm: float | None = None
    avaliacoes: list[cal.Avaliacao] = field(default_factory=list)
    resultado: str = cal.NAO_AVALIADO
    # rastreabilidade
    ocorrencias: list[Ocorrencia] = field(default_factory=list)
    rejeicoes: list[Rejeicao] = field(default_factory=list)
    bloqueios: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def pode_emitir(self) -> bool:
        return not self.bloqueios and not self.rejeicoes and self.resultado != cal.NAO_AVALIADO


def _como_texto(valor):
    """Números inteiros gravados como float viram texto sem '.0' (códigos e certificados)."""
    if isinstance(valor, float) and valor == int(valor):
        return str(int(valor))
    return valor


def _como_data(valor):
    return valor.date() if isinstance(valor, datetime) else valor


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_planilha_software(caminho: str | Path) -> ImportacaoCalibracao:
    caminho = Path(caminho)
    imp = ImportacaoCalibracao(arquivo=caminho.name)
    try:
        pasta = Pasta(caminho)
    except ErroPlanilha as erro:
        imp.bloqueios.append(f"CC01: {erro}")
        return imp
    with pasta:
        faltam = [a for a in ABAS_OBRIGATORIAS if a not in pasta.nomes()]
        if faltam:
            imp.bloqueios.append(f"CC01: estrutura fora do esperado, faltam as abas: {', '.join(faltam)}.")
            return imp
        imp.sha256 = _sha256(caminho)
        if pasta.tem_macros:
            imp.avisos.append("CC07: o arquivo contém macros. Elas foram ignoradas; só os valores foram lidos.")
        _ler_cabecalho(pasta, imp)
        _ler_parametros(pasta, imp)
        _calcular(pasta, imp)
        _ler_textos(pasta, imp)
    return imp


def _ler_cabecalho(pasta: Pasta, imp: ImportacaoCalibracao) -> None:
    s = Saneador()
    comp, reg, pad, prot = pasta.aba("Complemento"), pasta.aba("Registro"), pasta.aba("Padrões"), pasta.aba("Protocolo")

    imp.numero_certificado = s.numero_certificado(_como_texto(comp.valor("B75")), "numero_certificado", obrigatorio=True)
    data = s.data(comp.valor("B72"), "data_calibracao", obrigatorio=True)
    imp.data_calibracao = _como_data(data)
    imp.proxima_calibracao = _como_data(s.data(comp.valor("B73"), "proxima_calibracao"))
    imp.solicitante = s.texto(_como_texto(comp.valor("B24")), "solicitante", obrigatorio=True)
    imp.temperatura_c, _ = s.numero_com_unidade(reg.valor("H5"), "temperatura_ambiente")

    imp.tecnico_nome = s.nome_pessoa(comp.valor("B76"), "tecnico_nome", obrigatorio=True)
    imp.tecnico_matricula, imp.tecnico_matricula_chave = s.matricula(_como_texto(comp.valor("B77")), "tecnico_matricula", obrigatorio=True)
    imp.tecnico_setor = s.texto(comp.valor("B21"), "tecnico_setor")

    imp.equipamento_codigo_sistema = s.codigo(_como_texto(comp.valor("B39")), "equipamento_codigo_sistema")
    imp.equipamento_tag = s.codigo(_como_texto(comp.valor("B40")), "equipamento_tag", obrigatorio=True)
    imp.equipamento_nome = s.texto(comp.valor("B41"), "equipamento_nome", obrigatorio=True)
    imp.equipamento_modelo = s.texto(comp.valor("B42"), "equipamento_modelo")
    imp.equipamento_fabricante = s.texto(comp.valor("B43"), "equipamento_fabricante")
    imp.equipamento_serie = s.texto(comp.valor("B44"), "equipamento_serie")

    imp.procedimento_nome = s.texto(comp.valor("B2"), "procedimento_nome", obrigatorio=True)
    imp.procedimento_numero = s.codigo(_como_texto(comp.valor("B3")), "procedimento_numero")
    imp.procedimento_revisao = s.texto(_como_texto(comp.valor("B4")), "procedimento_revisao")
    imp.procedimento_codigo = s.codigo(_como_texto(comp.valor("B6")), "procedimento_codigo")

    # Padrão utilizado: a planilha indica 1 = MMC, 2 = projetor, 3 = os dois, 4 = micrômetro.
    escolha = reg.numero("C12")
    if escolha != 1:
        imp.bloqueios.append("Escopo do MVP: só o padrão 1 (máquina de medição por coordenadas) é tratado nesta versão.")
    imp.padrao_codigo = s.codigo(_como_texto(pad.valor("B3")), "padrao_codigo", obrigatorio=True)
    imp.padrao_descricao = s.texto(pad.valor("C3"), "padrao_descricao", obrigatorio=True)
    imp.padrao_fabricante = s.texto(pad.valor("G3"), "padrao_fabricante")
    imp.padrao_certificado = s.codigo(_como_texto(pad.valor("G5")), "padrao_certificado", obrigatorio=True)
    imp.padrao_data_calibracao = _como_data(s.data(pad.valor("F5"), "padrao_data_calibracao", obrigatorio=True))
    imp.padrao_proxima_calibracao = _como_data(s.data(pad.valor("I5"), "padrao_proxima_calibracao", obrigatorio=True))

    # Signatário autorizado: a aba Protocolo guarda até 4 nomes (linhas 3, 6, 9 e 12).
    indice = prot.numero("F1")
    if indice and 1 <= int(indice) <= 4:
        linha = 3 * int(indice)
        imp.signatario_nome = s.nome_pessoa(prot.valor(f"D{linha}"), "signatario_nome")
        imp.signatario_cargo = s.texto(prot.valor(f"D{linha + 1}"), "signatario_cargo")
    if imp.signatario_nome is None:
        imp.bloqueios.append("RH23: não há signatário autorizado válido. A emissão é impedida.")

    for nome, valor in (("solicitante", imp.solicitante), ("tecnico_nome", imp.tecnico_nome), ("equipamento_nome", imp.equipamento_nome)):
        if marcador_provisorio(valor):
            imp.bloqueios.append(f"CC06: marcador provisório no campo {nome}.")

    imp.ocorrencias.extend(s.ocorrencias)
    imp.rejeicoes.extend(s.rejeicoes)

    # RN03: o padrão precisa estar com a calibração vigente na data da calibração.
    if imp.data_calibracao and imp.padrao_proxima_calibracao and imp.padrao_data_calibracao:
        if not (imp.padrao_data_calibracao <= imp.data_calibracao <= imp.padrao_proxima_calibracao):
            imp.bloqueios.append(
                f"RN03: o padrão {imp.padrao_codigo} estava fora da validade em {imp.data_calibracao:%d/%m/%Y} "
                f"(calibrado em {imp.padrao_data_calibracao:%d/%m/%Y}, próxima em {imp.padrao_proxima_calibracao:%d/%m/%Y}).")


def _ler_parametros(pasta: Pasta, imp: ImportacaoCalibracao) -> None:
    s = Saneador()
    aba = pasta.aba("Importação")
    imp.programa_medicao = s.texto(aba.valor("C2"), "programa_medicao")
    nomes_vistos: set[str] = set()
    for linha in range(PRIMEIRA_LINHA_DADOS, PRIMEIRA_LINHA_DADOS + MAX_PARAMETROS):
        if all(aba[f"{c}{linha}"].vazia for c in "BCDEFG"):
            continue
        rotulo = f"linha {linha}"
        nome = s.texto(aba.valor(f"B{linha}"), f"{rotulo} parâmetro", obrigatorio=True)
        p = cal.Parametro(
            nome=nome or f"(linha {linha})",
            nominal=s.numero(aba.valor(f"C{linha}"), f"{rotulo} valor nominal", obrigatorio=True),
            tol_mais=s.numero(aba.valor(f"D{linha}"), f"{rotulo} Tol. +", obrigatorio=True),
            tol_menos=s.numero(aba.valor(f"E{linha}"), f"{rotulo} Tol. -", obrigatorio=True),
            medida1=s.numero(aba.valor(f"F{linha}"), f"{rotulo} medida 1", obrigatorio=True),
            medida2=s.numero(aba.valor(f"G{linha}"), f"{rotulo} medida 2", obrigatorio=True),
        )
        if p.nome in nomes_vistos:
            imp.bloqueios.append(f"CC04: o parâmetro '{p.nome}' aparece mais de uma vez.")
        nomes_vistos.add(p.nome)
        imp.parametros.append(p)
    if not imp.parametros:
        imp.bloqueios.append("Nenhum parâmetro encontrado na aba Importação.")
    imp.ocorrencias.extend(s.ocorrencias)
    imp.rejeicoes.extend(s.rejeicoes)

    erros = aba.celulas_com_erro(range(PRIMEIRA_LINHA_DADOS, PRIMEIRA_LINHA_DADOS + max(len(imp.parametros), 1)), "BCDEFG")
    if erros:
        imp.bloqueios.append(f"CC06: erros de fórmula na aba Importação: {', '.join(erros)}.")


CELULAS_DE_TEXTO = {
    "metodo": "A28", "temperatura": "A29", "nota_incerteza": "A64", "nota_resultados": "A65",
    "nota_reproducao": "A66", "nota_final": "A67", "rodape_1": "A70", "rodape_2": "A71",
}


def _ler_textos(pasta: Pasta, imp: ImportacaoCalibracao) -> None:
    """Textos fixos do certificado, na forma que a planilha da empresa os define.

    O modelo traz marcadores provisórios (k = XX, veff = YY) na nota da incerteza. Eles são
    substituídos pelos valores calculados (controle CC06)."""
    s = Saneador()
    aba = pasta.aba("Certificado")
    for chave, ref in CELULAS_DE_TEXTO.items():
        texto = s.texto(aba.valor(ref), f"certificado {ref}")
        if texto:
            imp.textos[chave] = texto
    imp.observacoes = s.texto(aba.valor("A54"), "observações")
    nota = imp.textos.get("nota_incerteza")
    if nota and imp.orcamento is not None:
        k = str(imp.orcamento.k).replace(".", ",")
        veff = "infinitos" if math.isinf(imp.orcamento.veff) else str(int(imp.orcamento.veff))
        nova = re.sub(r"\bYY\b", veff, re.sub(r"\bXX\b", k, nota))
        if nova != nota:
            s._log("CC06", "nota da incerteza", nota[:40] + "...", None, "marcadores XX e YY trocados por k e veff calculados")
        imp.textos["nota_incerteza"] = nova
    imp.logo = pasta.imagem_da_aba("Certificado")
    imp.ocorrencias.extend(s.ocorrencias)
    imp.rejeicoes.extend(s.rejeicoes)


def _componentes(pasta: Pasta, imp: ImportacaoCalibracao) -> list[Componente]:
    """Orçamento de incerteza da MMC (bloco volumétrico da aba Incerteza, linhas 48 a 55)."""
    aba = pasta.aba("Incerteza")
    n = aba.numero("C44") or 2
    comprimento = max((abs(p.nominal) for p in imp.parametros if p.nominal is not None), default=0.0)
    coef_objeto = aba.numero("H44") or 0.0
    variacao_temp = aba.numero("H45") or 0.0
    desvios = [p.desvio_padrao for p in imp.parametros if p.desvio_padrao is not None]
    dispersao_um = (max(desvios) if desvios else 0.0) * 1000

    def lido(coluna: str, linha: int) -> float:
        valor = aba.numero(f"{coluna}{linha}")
        if valor is None:
            raise ErroPlanilha(f"Incerteza!{coluna}{linha} está vazia ou com erro.")
        return valor

    componentes = [
        Componente(aba.texto("A48") or "Dispersão das medidas", dispersao_um, math.sqrt(n), lido("F", 48), n - 1 if n > 1 else 1),
    ]
    for linha in range(49, 54):
        componentes.append(Componente(aba.texto(f"A{linha}") or f"Componente {linha}", lido("B", linha), lido("C", linha), lido("F", linha), lido("H", linha)))
    componentes.append(Componente(aba.texto("A54") or "Temperatura em relação a 20 ºC", variacao_temp * 0.000002, lido("C", 54), comprimento * 1000, lido("H", 54)))
    dif_temp_padrao_objeto = aba.numero("C45") or 0.0
    componentes.append(Componente(aba.texto("A55") or "Temperatura entre padrão e objeto", dif_temp_padrao_objeto, lido("C", 55), comprimento * coef_objeto * 0.001, lido("H", 55)))
    return componentes


def _calcular(pasta: Pasta, imp: ImportacaoCalibracao) -> None:
    if not imp.parametros:
        return
    try:
        imp.orcamento = calcular(_componentes(pasta, imp))
    except (ErroPlanilha, ValueError) as erro:
        imp.bloqueios.append(f"CC05: não foi possível calcular a incerteza ({erro}).")
        return
    imp.incerteza_mm = imp.orcamento.U_mm_certificado
    imp.avaliacoes = [cal.avaliar(p, imp.incerteza_mm) for p in imp.parametros]
    imp.resultado = cal.resultado_geral(imp.avaliacoes)
    for a in imp.avaliacoes:
        if a.status == cal.NAO_AVALIADO:
            imp.bloqueios.append(f"CC05: '{a.parametro.nome}' não foi avaliado: {a.motivo}.")
    _conferir_com_planilha(pasta, imp)


def _conferir_com_planilha(pasta: Pasta, imp: ImportacaoCalibracao) -> None:
    """CC05: compara o recálculo com os valores calculados que a planilha guardou."""
    inc, reg = pasta.aba("Incerteza"), pasta.aba("Registro")
    o = imp.orcamento
    comparacoes = [("incerteza combinada (uc)", o.uc, inc.numero("G56")), ("graus de liberdade efetivos", o.veff, inc.numero("H57")),
                   ("fator k", o.k, inc.numero("F58")), ("incerteza expandida (U)", o.U, inc.numero("G58"))]
    for i, p in enumerate(imp.parametros):
        linha = 30 + i
        comparacoes.append((f"média de '{p.nome}'", p.media, reg.numero(f"H{linha}")))
        comparacoes.append((f"desvio padrão de '{p.nome}'", p.desvio_padrao, reg.numero(f"I{linha}")))
    comparacoes.append(("incerteza impressa (mm)", imp.incerteza_mm, reg.numero("D66")))
    divergentes = []
    for nome, calculado, planilha in comparacoes:
        if planilha is None or calculado is None:
            continue
        if not math.isclose(calculado, planilha, rel_tol=TOLERANCIA_CONFERENCIA, abs_tol=1e-12):
            divergentes.append(f"{nome}: calculado {calculado:.10g}, planilha {planilha:.10g}")
    if divergentes:
        imp.bloqueios.append("CC05: o recálculo diverge dos valores da planilha: " + "; ".join(divergentes) + ".")
    erros = inc.celulas_com_erro(range(48, 59), "BCDEFGHI")
    if erros:
        imp.bloqueios.append(f"CC06: erros de fórmula na aba Incerteza: {', '.join(erros)}.")
