"""Arredondamento e formatação de números no padrão do certificado da Schulz."""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal


def arredondar(valor: float, casas: int = 3) -> float:
    """Arredonda como o Excel (metade para longe do zero), e não como o round() do Python."""
    if valor is None or not math.isfinite(valor):
        return valor
    quantizador = Decimal(1).scaleb(-casas)
    return float(Decimal(repr(valor)).quantize(quantizador, rounding=ROUND_HALF_UP))


def fmt_ptbr(valor: float | None, casas: int = 3) -> str:
    """Formata com vírgula decimal e o número de casas pedido. Ausente vira '-'."""
    if valor is None:
        return "-"
    numero = arredondar(valor, casas)
    if numero == 0:
        numero = 0.0  # evita o "-0,000"
    return f"{numero:.{casas}f}".replace(".", ",")
