"""Higienização de dados de entrada: regras RH01 a RH60 do plano de saneamento (AV 1).

Cada tratamento aplicado é registrado como uma Ocorrencia com o código da regra, e cada
valor recusado vira uma Rejeicao. Assim a importação fica rastreável (controles CC02 e CC08).
Os valores ausentes viram None (NULL no banco), nunca zero.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime

NAO_CONSTA = "NAO_CONSTA"
NAO_APLICAVEL = "NAO_APLICAVEL"
PARES_DE_ASPAS = {('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("“", "“"), ("”", "”")}


@dataclass(frozen=True)
class Ocorrencia:
    regra: str
    campo: str
    original: object
    tratado: object
    detalhe: str = ""


@dataclass(frozen=True)
class Rejeicao:
    regra: str
    campo: str
    motivo: str


def sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def chave_busca(nome: str) -> str:
    """RH44: chave auxiliar de comparação, sem acentos e em maiúsculas."""
    return re.sub(r"\s+", " ", sem_acentos(nome)).strip().upper()


def marcador_provisorio(texto: object) -> bool:
    """CC06: marcadores provisórios (XX, YY) que não podem chegar ao certificado."""
    return isinstance(texto, str) and re.fullmatch(r"\s*(X{2,}|Y{2,})\s*", texto.upper()) is not None


@dataclass
class Saneador:
    ocorrencias: list[Ocorrencia] = field(default_factory=list)
    rejeicoes: list[Rejeicao] = field(default_factory=list)

    # --- registros --------------------------------------------------------
    def _log(self, regra, campo, original, tratado, detalhe=""):
        self.ocorrencias.append(Ocorrencia(regra, campo, original, tratado, detalhe))

    def rejeitar(self, regra: str, campo: str, motivo: str) -> None:
        self.rejeicoes.append(Rejeicao(regra, campo, motivo))

    def _ausente(self, original, campo, obrigatorio, regra, detalhe=""):
        self._log(regra, campo, original, None, detalhe or "convertido para NULL")
        if obrigatorio:
            self.rejeitar("RH19", campo, "campo obrigatório ausente após a higienização")
        else:
            self._log("RH20", campo, original, None, "campo opcional aceito como NULL")
        return None

    def exigir(self, valor, campo: str, regra: str = "RH19"):
        """Rejeita o cadastro quando um campo obrigatório continua nulo."""
        if valor is None:
            self.rejeitar(regra, campo, "campo obrigatório ausente")
        return valor

    # --- texto --------------------------------------------------------------
    def texto(self, valor, campo: str, obrigatorio: bool = False, multilinha: bool = False,
              na_ausente: bool = False) -> str | None:
        original = valor
        if valor is None:
            return self._ausente(original, campo, obrigatorio, "RH01", "célula vazia")
        ja_registradas = len(self.ocorrencias)
        s = valor if isinstance(valor, str) else str(valor)

        limpo = "".join(c for c in s if c in "\t\r\n" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn"))
        if limpo != s:
            self._log("RH42", campo, original, limpo, "caractere de controle ou não imprimível removido")
            s = limpo
        s = s.replace(" ", " ")
        if "\t" in s:
            self._log("RH31", campo, original, None, "tabulação trocada por espaço")
            s = s.replace("\t", " ")
        if multilinha:
            novo = re.sub(r"[ ]*\r?\n[ \r\n]*", "\n", s)
            if novo != s:
                self._log("RH33", campo, original, None, "quebras de linha padronizadas")
            s = novo
        elif re.search(r"[\r\n]", s):
            self._log("RH32", campo, original, None, "quebra de linha trocada por espaço")
            s = re.sub(r"\s*[\r\n]+\s*", " ", s)

        if re.search(r" {3,}", s):
            self._log("RH30", campo, original, None, "três ou mais espaços internos reduzidos a um")
        elif re.search(r" {2}", s):
            self._log("RH29", campo, original, None, "espaços duplos reduzidos a um")
        s = re.sub(r" {2,}", " ", s)
        inicio, fim = s.startswith(" "), s.endswith(" ")
        if inicio or fim:
            self._log("RH28" if inicio and fim else ("RH26" if inicio else "RH27"), campo, original, None, "espaços nas pontas removidos")
        s = s.strip(" ")

        if len(s) > 1 and (s[0], s[-1]) in PARES_DE_ASPAS:
            self._log("RH58", campo, original, None, "aspas externas removidas")
            s = s[1:-1].strip()

        if not s:
            return self._ausente(original, campo, obrigatorio, "RH02" if original not in ("",) else "RH01", "vazio após a limpeza")
        if re.fullmatch(r"-{2,}", s):
            regra = {3: "RH03", 4: "RH04", 2: "RH05"}.get(len(s), "RH03")
            return self._ausente(original, campo, obrigatorio, regra, f"marcador '{s}' eliminado")
        if re.fullmatch(r"\?+", s):
            regra = {1: "RH06", 2: "RH07"}.get(len(s), "RH08")
            return self._ausente(original, campo, obrigatorio, regra, "dúvida enviada para conferência")
        if re.fullmatch(r"([^\w\s])\1{3,}", s):
            return self._ausente(original, campo, obrigatorio, "RH59", "caracteres repetidos sem significado")
        normal = sem_acentos(s).lower()
        if normal == "nao informado":
            return self._ausente(original, campo, obrigatorio, "RH09", "valor 'Não informado'")
        if normal == "nao consta":
            self._log("RH10", campo, original, NAO_CONSTA, "'Não consta' padronizado")
            return NAO_CONSTA
        if normal == "nao se aplica":
            self._log("RH11", campo, original, NAO_APLICAVEL, "'Não se aplica' padronizado")
            return NAO_APLICAVEL
        if normal in ("n/a", "na", "n.a."):
            if na_ausente:
                return self._ausente(original, campo, obrigatorio, "RH13", "N/A com significado de ausência")
            self._log("RH12", campo, original, NAO_APLICAVEL, "N/A padronizado como não aplicável")
            return NAO_APLICAVEL
        self._completar_tratado(ja_registradas, s)
        return s

    def _completar_tratado(self, inicio: int, valor_final: str) -> None:
        """Grava o valor já limpo nas ocorrências desta chamada, para o log mostrar antes e depois."""
        for i in range(inicio, len(self.ocorrencias)):
            o = self.ocorrencias[i]
            if o.tratado is None:
                self.ocorrencias[i] = Ocorrencia(o.regra, o.campo, o.original, valor_final, o.detalhe)

    # --- números ----------------------------------------------------------------
    def numero_com_unidade(self, valor, campo: str, obrigatorio: bool = False,
                           zero_ausente: bool = False) -> tuple[float | None, str | None]:
        original = valor
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            return self._ausente(original, campo, obrigatorio, "RH16", "número vazio (não vira zero)"), None
        if isinstance(valor, bool):
            self.rejeitar("RH55", campo, "valor lógico não é um número")
            return None, None
        unidade = None
        if isinstance(valor, (int, float)):
            n = float(valor)
        else:
            s = self.texto(valor, campo, obrigatorio)
            if s is None:
                return None, None
            if s in (NAO_CONSTA, NAO_APLICAVEL):
                return self._ausente(original, campo, obrigatorio, "RH16", "campo numérico sem valor"), None
            m = re.fullmatch(r"([+-]?\d[\d.,]*(?:[eE][+-]?\d+)?)\s*([^\d\s.,+\-].*)?", s)
            if not m:
                self.rejeitar("RH55", campo, f"'{s}' não é um número válido")
                return None, None
            texto_num, unidade = m.group(1), m.group(2)
            if unidade:
                self._log("RH57", campo, original, texto_num, f"unidade '{unidade}' separada do número")
            if "," in texto_num:
                if "." in texto_num:
                    self._log("RH56", campo, original, None, "separador de milhar removido")
                texto_num = texto_num.replace(".", "").replace(",", ".")
                self._log("RH55", campo, original, texto_num, "vírgula decimal convertida")
            elif texto_num.count(".") > 1:
                self._log("RH56", campo, original, None, "separador de milhar removido")
                texto_num = texto_num.replace(".", "")
            try:
                n = float(texto_num)
            except ValueError:
                self.rejeitar("RH55", campo, f"'{s}' não é um número válido")
                return None, None
        if n != n or n in (float("inf"), float("-inf")):
            self.rejeitar("RH55", campo, "número não finito")
            return None, None
        if n == 0 and zero_ausente:
            return self._ausente(original, campo, obrigatorio, "RH18", "zero usado como marcador de ausência"), unidade
        return n, unidade

    def numero(self, valor, campo: str, obrigatorio: bool = False, zero_ausente: bool = False) -> float | None:
        return self.numero_com_unidade(valor, campo, obrigatorio, zero_ausente)[0]

    # --- datas -------------------------------------------------------------------
    def data(self, valor, campo: str, obrigatorio: bool = False) -> date | datetime | None:
        original = valor
        if isinstance(valor, (date, datetime)):
            return valor
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            return self._ausente(original, campo, obrigatorio, "RH15", "data vazia (não é preenchida automaticamente)")
        s = self.texto(valor, campo)
        if s is None:
            return None
        if re.fullmatch(r"0{1,2}[/.-]0{1,2}[/.-]0{2,4}", s):
            return self._ausente(original, campo, obrigatorio, "RH14", "data fictícia 00/00/0000 eliminada")
        for padrao, ordem in ((r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", "dmy"), (r"(\d{4})-(\d{2})-(\d{2})", "ymd")):
            m = re.fullmatch(padrao + r"(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", s)
            if m:
                a, b, c = (int(x) for x in m.groups())
                dia, mes, ano = (a, b, c) if ordem == "dmy" else (c, b, a)
                try:
                    return date(ano, mes, dia)
                except ValueError:
                    break
        self.rejeitar("CC03", campo, f"'{s}' não é uma data válida")
        return None

    # --- identificadores ---------------------------------------------------------
    def codigo(self, valor, campo: str, obrigatorio: bool = False) -> str | None:
        s = self.texto(valor, campo, obrigatorio)
        if s is None or s in (NAO_CONSTA, NAO_APLICAVEL):
            return s
        if " " in s:
            s = s.replace(" ", "")
            self._log("RH38", campo, valor, s, "espaço interno proibido removido")
        if not re.fullmatch(r"[A-Za-z0-9./\\\-_]+", s):
            self.rejeitar("RH48", campo, f"símbolo não previsto na máscara em '{s}'")
            return None
        return s

    def matricula(self, valor, campo: str = "matricula", obrigatorio: bool = False) -> tuple[str | None, str | None]:
        """RH50: preserva o original e cria uma chave só com dígitos."""
        s = self.texto(valor, campo, obrigatorio)
        if s is None:
            return None, None
        chave = re.sub(r"\D", "", s)
        if not chave:
            self.rejeitar("RH50", campo, "a matrícula não tem dígitos")
            return None, None
        if chave != s:
            self._log("RH50", campo, valor, chave, "chave numérica criada; original preservado")
        return s, chave

    def nome_pessoa(self, valor, campo: str = "nome", obrigatorio: bool = False) -> str | None:
        """RH36 e RH43: espaços padronizados e acentos preservados."""
        return self.texto(valor, campo, obrigatorio)

    def email(self, valor, campo: str = "email", obrigatorio: bool = False) -> str | None:
        s = self.texto(valor, campo, obrigatorio)
        if s is None or s in (NAO_CONSTA, NAO_APLICAVEL):
            return s
        if " " in s:
            self._log("RH39", campo, valor, None, "espaços removidos do e-mail")
            s = s.replace(" ", "")
        if s != s.lower():
            self._log("RH53", campo, valor, s.lower(), "e-mail convertido para minúsculas")
            s = s.lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s):
            self.rejeitar("RH54", campo, f"e-mail inválido: '{s}'")
            return None
        return s

    def numero_certificado(self, valor, campo: str = "numero_certificado", obrigatorio: bool = False) -> str | None:
        """RH49: preserva a barra e guarda como texto."""
        s = self.texto(valor, campo, obrigatorio)
        if s is None:
            return None
        if not re.fullmatch(r"\d{1,6}/\d{4}", s):
            self.rejeitar("RH49", campo, f"número de certificado fora do padrão NNNNN/AAAA: '{s}'")
            return None
        return s

    def cnpj(self, valor, campo: str = "cnpj", obrigatorio: bool = False) -> tuple[str | None, str | None]:
        """RH51 e RH52: chave sem máscara e versão formatada."""
        s = self.texto(valor, campo, obrigatorio)
        if s is None:
            return None, None
        digitos = re.sub(r"[.\-/ ]", "", s)
        if not re.fullmatch(r"\d{14}", digitos):
            self.rejeitar("RH52", campo, f"CNPJ inválido: '{s}'")
            return None, None
        formatado = f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
        if formatado != s:
            self._log("RH51", campo, valor, digitos, "máscara retirada da chave; versão formatada mantida")
        return formatado, digitos

    # --- relatório -----------------------------------------------------------------
    def resumo(self) -> dict[str, int]:
        contagem: dict[str, int] = {}
        for o in self.ocorrencias:
            contagem[o.regra] = contagem.get(o.regra, 0) + 1
        return dict(sorted(contagem.items()))
