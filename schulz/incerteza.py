"""Incerteza de medição expandida, conforme o orçamento da planilha da Schulz.

Passos (idênticos aos da aba "Incerteza"):
  1. cada componente tem incerteza padrão u = valor / divisor e contribuição ui = u * ci;
  2. incerteza combinada uc = raiz da soma dos quadrados de ui;
  3. graus de liberdade efetivos veff = INT(uc^4 / soma(ui^4 / vi));
  4. fator de abrangência k, por faixas de veff (tabela t de Student da planilha);
  5. incerteza expandida U = k * uc.
Os valores dos componentes estão em micrômetros.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .formatacao import arredondar

# (limite superior exclusivo de veff, k). veff < 2 usa 13,97; veff = 100 usa 2,02; acima de 100, 2,00.
FAIXAS_K = [
    (3, 4.53), (4, 3.31), (5, 2.87), (6, 2.65), (7, 2.52), (8, 2.43), (10, 2.37),
    (12, 2.28), (14, 2.23), (16, 2.20), (18, 2.17), (20, 2.15), (25, 2.13),
    (30, 2.11), (35, 2.09), (40, 2.07), (50, 2.06), (60, 2.05), (80, 2.04), (100, 2.03),
]


def fator_k(veff: float) -> float:
    if veff < 2:
        return 13.97
    for limite, k in FAIXAS_K:
        if veff < limite:
            return k
    return 2.02 if veff == 100 else 2.00


@dataclass(frozen=True)
class Componente:
    nome: str
    valor: float          # micrômetros
    divisor: float
    ci: float = 1.0       # coeficiente de sensibilidade
    graus: float = 1000.0  # graus de liberdade

    @property
    def u(self) -> float:
        return self.valor / self.divisor

    @property
    def ui(self) -> float:
        return self.u * self.ci


@dataclass(frozen=True)
class Orcamento:
    componentes: tuple[Componente, ...]
    uc: float      # incerteza combinada (µm)
    veff: float    # graus de liberdade efetivos
    k: float       # fator de abrangência
    U: float       # incerteza expandida (µm)

    @property
    def U_mm_certificado(self) -> float:
        """Valor impresso no certificado: U em milímetros, com 3 casas."""
        return arredondar(self.U / 1000, 3)


def calcular(componentes: list[Componente] | tuple[Componente, ...]) -> Orcamento:
    if not componentes:
        raise ValueError("O orçamento de incerteza não tem componentes.")
    for c in componentes:
        if c.divisor == 0:
            raise ValueError(f"Divisor zero no componente '{c.nome}'.")
        if c.graus <= 0:
            raise ValueError(f"Graus de liberdade inválidos no componente '{c.nome}'.")
    soma_quadrados = sum(c.ui ** 2 for c in componentes)
    uc = math.sqrt(soma_quadrados)
    soma_graus = sum(c.ui ** 4 / c.graus for c in componentes)
    veff = math.inf if soma_graus == 0 else float(int(uc ** 4 / soma_graus))
    k = fator_k(veff)
    return Orcamento(tuple(componentes), uc, veff, k, uc * k)
