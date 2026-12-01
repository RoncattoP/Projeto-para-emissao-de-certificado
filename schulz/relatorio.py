"""Textos de apresentação do resultado: linhas de resultado, conclusão e resumo para o terminal."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .formatacao import fmt_ptbr
from .persistencia import CertificadoConsolidado
from .saneamento import NAO_APLICAVEL, NAO_CONSTA

ROTULOS = {NAO_CONSTA: "Não consta", NAO_APLICAVEL: "Não se aplica"}


def rotulo(valor) -> str:
    """Códigos controlados do banco viram o texto que o técnico lê."""
    if valor is None:
        return "-"
    return ROTULOS.get(valor, str(valor))


def data_br(texto: str | None) -> str:
    if not texto:
        return "-"
    d = date.fromisoformat(str(texto)[:10])
    return f"{d:%d/%m/%Y}"


@dataclass(frozen=True)
class LinhaResultado:
    parametro: str
    nominal: float
    tol_mais: float
    tol_menos: float
    limite_inferior: float
    limite_superior: float
    media: float
    erro: float
    status: str
    geometrica: bool


def linhas_resultado(c: CertificadoConsolidado) -> list[LinhaResultado]:
    linhas = []
    for m in c.medicoes:
        nominal = m["valor_nominal"]
        tol_mais = m["tolerancia_max"] - nominal
        tol_menos = m["tolerancia_min"] - nominal
        linhas.append(LinhaResultado(
            m["parametro_medido"], nominal, tol_mais, tol_menos, m["tolerancia_min"], m["tolerancia_max"],
            m["valor_obtido"], m["erro"], m["status_resultado"], abs(nominal) < 1e-12 and abs(tol_menos) < 1e-12))
    return linhas


def conclusao(c: CertificadoConsolidado) -> str:
    total = len(c.medicoes)
    resultado = c.cabecalho["resultado"]
    if resultado == "APROVADO":
        return f"APROVADO (os {total} parâmetros estão dentro da tolerância)"
    return f"REPROVADO ({c.reprovados} de {total} parâmetros fora da tolerância)"


def resumo_texto(c: CertificadoConsolidado) -> str:
    """Resposta final para o técnico: dados do certificado e situação de cada parâmetro."""
    cab = c.cabecalho
    u = fmt_ptbr(cab["incerteza_mm"])
    linhas = [
        f"Certificado nº {cab['numero']}   Data: {data_br(cab['data_calibracao'])}",
        f"Equipamento: {cab['codigo_tag']} - {cab['nome_equipamento']}   Solicitante: {cab['solicitante']}",
        f"Técnico executante: {cab['nome_tecnico']}   Signatário: {cab['signatario']}",
        f"Incerteza de medição: {u} mm   k = {fmt_ptbr(cab['fator_k'], 2)}",
        "",
        f"{'Parâmetro':<20} {'Nominal':>9} {'Obtido':>9} {'Erro':>9} {'Limite inf.':>11} {'Limite sup.':>11}  Resultado",
        "-" * 86,
    ]
    for r in linhas_resultado(c):
        inferior = "-" if r.geometrica else fmt_ptbr(r.limite_inferior)
        linhas.append(f"{r.parametro:<20} {fmt_ptbr(r.nominal):>9} {fmt_ptbr(r.media):>9} {fmt_ptbr(r.erro):>9} "
                      f"{inferior:>11} {fmt_ptbr(r.limite_superior):>11}  {r.status}")
    linhas += ["-" * 86, f"RESULTADO GERAL: {conclusao(c)}"]
    return "\n".join(linhas)
