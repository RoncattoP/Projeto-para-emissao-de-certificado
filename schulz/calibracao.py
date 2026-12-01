"""Média, erro, desvio padrão e regra de aprovação de cada parâmetro calibrado.

Convenção de tolerâncias (relatório da MMC e planilha da Schulz): "Tol. +" e "Tol. -"
são desvios em relação ao valor nominal, e "Tol. -" é zero ou negativa. Os limites são:
    limite superior = nominal + Tol. +        limite inferior = nominal + Tol. -

Regra de aprovação (critério "soma algébrica" da planilha, com o sinal corrigido):
o intervalo [média - U ; média + U] precisa caber nos limites. A planilha original
calcula o limite inferior como nominal - Tol. -, o que marca como reprovados todos os
parâmetros com Tol. - negativa. Aqui o limite inferior é nominal + Tol. -.
Em características geométricas (nominal 0 e Tol. - 0, como planicidade e posição) o valor
medido é um módulo, então só o limite superior é verificado.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

APROVADO = "APROVADO"
REPROVADO = "REPROVADO"
NAO_AVALIADO = "NAO_AVALIADO"
EPSILON = 1e-12


@dataclass(frozen=True)
class Parametro:
    nome: str
    nominal: float | None
    tol_mais: float | None
    tol_menos: float | None
    medida1: float | None
    medida2: float | None

    @property
    def medidas(self) -> list[float]:
        return [m for m in (self.medida1, self.medida2) if m is not None]

    @property
    def media(self) -> float | None:
        """RH24: sem as duas medidas obrigatórias, a média não é calculada."""
        if self.medida1 is None or self.medida2 is None:
            return None
        return statistics.fmean(self.medidas)

    @property
    def desvio_padrao(self) -> float | None:
        """Desvio padrão amostral (igual à função DESVPAD da planilha)."""
        if self.medida1 is None or self.medida2 is None:
            return None
        return statistics.stdev(self.medidas)

    @property
    def erro(self) -> float | None:
        if self.media is None or self.nominal is None:
            return None
        return self.media - self.nominal

    @property
    def limite_superior(self) -> float | None:
        if self.nominal is None or self.tol_mais is None:
            return None
        return self.nominal + self.tol_mais

    @property
    def limite_inferior(self) -> float | None:
        if self.nominal is None or self.tol_menos is None:
            return None
        return self.nominal + self.tol_menos

    @property
    def geometrica(self) -> bool:
        """Característica sem limite inferior (planicidade, posição, entre centros)."""
        return self.nominal == 0 and self.tol_menos == 0

    def inconsistencias(self) -> list[str]:
        """Controle CC05: valores incompatíveis que impedem a conferência."""
        problemas = []
        if self.tol_menos is not None and self.tol_menos > 0:
            problemas.append("Tol. - positiva (deveria ser zero ou negativa)")
        if self.tol_mais is not None and self.tol_mais < 0:
            problemas.append("Tol. + negativa")
        return problemas


@dataclass(frozen=True)
class Avaliacao:
    parametro: Parametro
    status: str
    motivo: str = ""


def avaliar(parametro: Parametro, incerteza_mm: float) -> Avaliacao:
    """Classifica um parâmetro como APROVADO, REPROVADO ou NAO_AVALIADO."""
    if parametro.media is None or parametro.nominal is None:
        return Avaliacao(parametro, NAO_AVALIADO, "medição ausente (RH24)")
    if parametro.tol_mais is None or parametro.tol_menos is None:
        return Avaliacao(parametro, NAO_AVALIADO, "tolerância ausente (RH25)")
    problemas = parametro.inconsistencias()
    if problemas:
        return Avaliacao(parametro, NAO_AVALIADO, "; ".join(problemas))
    media = parametro.media
    motivos = []
    if media + incerteza_mm > parametro.limite_superior + EPSILON:
        motivos.append("acima do limite superior")
    if not parametro.geometrica and media - incerteza_mm < parametro.limite_inferior - EPSILON:
        motivos.append("abaixo do limite inferior")
    if motivos:
        return Avaliacao(parametro, REPROVADO, " e ".join(motivos))
    return Avaliacao(parametro, APROVADO)


def resultado_geral(avaliacoes: list[Avaliacao]) -> str:
    """REPROVADO se qualquer parâmetro reprovar; NAO_AVALIADO se faltar dado; senão APROVADO."""
    if not avaliacoes:
        return NAO_AVALIADO
    if any(a.status == REPROVADO for a in avaliacoes):
        return REPROVADO
    if any(a.status == NAO_AVALIADO for a in avaliacoes):
        return NAO_AVALIADO
    return APROVADO
