"""Leitor mínimo de arquivos .xlsx, usando apenas a biblioteca padrão.

Lê os dois formatos de pasta de trabalho do Excel: o padrão (transitional) e o
estrito (strict, com os endereços purl.oclc.org), que bibliotecas comuns não abrem.
Nunca executa macros nem recalcula fórmulas: devolve os valores já gravados no
arquivo, junto com o texto da fórmula, quando existir (controle CC01 e CC07 da AV 1).
"""
from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

NS_PADRAO = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
NS_ESTRITO = {
    "m": "http://purl.oclc.org/ooxml/spreadsheetml/main",
    "r": "http://purl.oclc.org/ooxml/officeDocument/relationships",
}
LIMITE_BYTES = 50 * 1024 * 1024
FORMATOS_DATA_PADRAO = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))


class ErroPlanilha(Exception):
    """Arquivo inválido, corrompido ou fora da estrutura esperada."""


@dataclass(frozen=True)
class Celula:
    valor: object = None
    formula: str | None = None
    erro: bool = False

    @property
    def vazia(self) -> bool:
        return self.valor is None or (isinstance(self.valor, str) and not self.valor.strip())


CELULA_VAZIA = Celula()


def coluna_para_numero(coluna: str) -> int:
    n = 0
    for letra in coluna.upper():
        n = n * 26 + (ord(letra) - 64)
    return n


def numero_para_coluna(n: int) -> str:
    letras = ""
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def separar_ref(ref: str) -> tuple[str, int]:
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", ref)
    if not m:
        raise ErroPlanilha(f"Referência de célula inválida: {ref!r}")
    return m.group(1).upper(), int(m.group(2))


def verificar_arquivo(caminho: str | Path) -> list[str]:
    """Controle CC01: extensão, integridade, estrutura e tamanho do arquivo.

    Devolve a lista de problemas encontrados. Lista vazia significa arquivo aceito.
    """
    caminho = Path(caminho)
    problemas: list[str] = []
    if not caminho.is_file():
        return [f"Arquivo não encontrado: {caminho.name}"]
    if caminho.suffix.lower() not in (".xlsx", ".xlsm"):
        problemas.append(f"Extensão não aceita ({caminho.suffix or 'sem extensão'}). Use .xlsx.")
    tamanho = caminho.stat().st_size
    if tamanho == 0:
        problemas.append("O arquivo está vazio.")
    if tamanho > LIMITE_BYTES:
        problemas.append("O arquivo é maior que 50 MB.")
    if problemas:
        return problemas
    if not zipfile.is_zipfile(caminho):
        return ["O arquivo não é uma planilha válida (estrutura corrompida)."]
    try:
        with zipfile.ZipFile(caminho) as z:
            if z.testzip() is not None:
                problemas.append("O arquivo está corrompido (falha na verificação de integridade).")
            nomes = set(z.namelist())
            for parte in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels"):
                if parte not in nomes:
                    problemas.append(f"Estrutura incompleta: falta {parte}.")
    except (zipfile.BadZipFile, OSError) as erro:
        problemas.append(f"Não foi possível abrir o arquivo: {erro}")
    return problemas


class Pasta:
    """Pasta de trabalho aberta. Cada aba é lida só quando solicitada."""

    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        problemas = verificar_arquivo(self.caminho)
        if problemas:
            raise ErroPlanilha(" ".join(problemas))
        self._zip = zipfile.ZipFile(self.caminho)
        try:
            wb = ET.fromstring(self._zip.read("xl/workbook.xml"))
        except ET.ParseError as erro:
            raise ErroPlanilha(f"workbook.xml ilegível: {erro}") from erro
        self._ns = NS_ESTRITO if "purl.oclc.org" in wb.tag else NS_PADRAO
        rels = ET.fromstring(self._zip.read("xl/_rels/workbook.xml.rels"))
        destino = {r.get("Id"): r.get("Target") for r in rels}
        pr = wb.find("m:workbookPr", self._ns)
        self._data_1904 = pr is not None and pr.get("date1904") in ("1", "true")
        self._abas: dict[str, tuple[str, str]] = {}
        folhas = wb.find("m:sheets", self._ns)
        if folhas is None:
            raise ErroPlanilha("A planilha não tem abas.")
        for s in folhas:
            rid = s.get("{%s}id" % self._ns["r"])
            alvo = destino.get(rid, "")
            alvo = alvo.lstrip("/")
            caminho_aba = alvo if alvo.startswith("xl/") else "xl/" + alvo
            self._abas[s.get("name")] = (caminho_aba, s.get("state") or "visible")
        self.tem_macros = any(n.lower().startswith("xl/vbaproject") for n in self._zip.namelist())
        self._strings = self._ler_strings()
        self._formatos_data = self._ler_estilos()
        self._cache: dict[str, Aba] = {}

    def nomes(self) -> list[str]:
        return list(self._abas)

    def estado(self, nome: str) -> str:
        return self._abas[nome][1]

    def aba(self, nome: str) -> "Aba":
        if nome not in self._abas:
            raise ErroPlanilha(f"A aba '{nome}' não existe. Abas encontradas: {', '.join(self._abas)}.")
        if nome not in self._cache:
            self._cache[nome] = Aba(self, nome, self._abas[nome][0])
        return self._cache[nome]

    def imagem_da_aba(self, nome: str) -> bytes | None:
        """Primeira imagem (logotipo, por exemplo) desenhada sobre a aba, ou None."""
        nome_aba = self._abas[nome][0]
        pasta, arquivo = nome_aba.rsplit("/", 1)
        rels_aba = f"{pasta}/_rels/{arquivo}.rels"
        existentes = set(self._zip.namelist())
        if rels_aba not in existentes:
            return None
        for rel in ET.fromstring(self._zip.read(rels_aba)):
            if "drawing" not in (rel.get("Type") or ""):
                continue
            desenho = posixpath.normpath(posixpath.join(pasta, rel.get("Target", "")))
            pasta_d, arquivo_d = desenho.rsplit("/", 1)
            rels_desenho = f"{pasta_d}/_rels/{arquivo_d}.rels"
            if rels_desenho not in existentes:
                continue
            for r in ET.fromstring(self._zip.read(rels_desenho)):
                imagem = posixpath.normpath(posixpath.join(pasta_d, r.get("Target", "")))
                if imagem.lower().endswith((".jpeg", ".jpg", ".png")) and imagem in existentes:
                    return self._zip.read(imagem)
        return None

    def fechar(self) -> None:
        self._zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.fechar()

    # --- partes internas -------------------------------------------------
    def _ler_strings(self) -> list[str]:
        if "xl/sharedStrings.xml" not in self._zip.namelist():
            return []
        raiz = ET.fromstring(self._zip.read("xl/sharedStrings.xml"))
        m = "{%s}" % self._ns["m"]
        textos = []
        for si in raiz.findall("m:si", self._ns):
            partes = [t.text or "" for t in si.findall("m:t", self._ns)]
            for r in si.findall("m:r", self._ns):
                partes.extend(t.text or "" for t in r.findall("m:t", self._ns))
            textos.append("".join(partes))
        return textos

    def _ler_estilos(self) -> list[bool]:
        """Para cada estilo de célula, indica se o formato é de data/hora."""
        if "xl/styles.xml" not in self._zip.namelist():
            return []
        raiz = ET.fromstring(self._zip.read("xl/styles.xml"))
        personalizados = {}
        formatos = raiz.find("m:numFmts", self._ns)
        if formatos is not None:
            for f in formatos:
                personalizados[int(f.get("numFmtId"))] = f.get("formatCode", "")
        resultado = []
        xfs = raiz.find("m:cellXfs", self._ns)
        if xfs is not None:
            for xf in xfs:
                fid = int(xf.get("numFmtId", "0"))
                if fid in FORMATOS_DATA_PADRAO:
                    resultado.append(True)
                elif fid in personalizados:
                    codigo = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", personalizados[fid]).lower()
                    resultado.append(bool(re.search(r"[dmyhs]", codigo)))
                else:
                    resultado.append(False)
        return resultado

    def _serial_para_data(self, serial: float):
        base = datetime(1904, 1, 1) if self._data_1904 else datetime(1899, 12, 30)
        valor = base + timedelta(days=serial)
        if serial == int(serial):
            return valor.date()
        return valor.replace(microsecond=0)


class Aba:
    def __init__(self, pasta: Pasta, nome: str, caminho: str):
        self.nome = nome
        self._celulas: dict[str, Celula] = {}
        try:
            raiz = ET.fromstring(pasta._zip.read(caminho))
        except KeyError as erro:
            raise ErroPlanilha(f"Conteúdo da aba '{nome}' não encontrado.") from erro
        ns = pasta._ns
        m = "{%s}" % ns["m"]
        for c in raiz.iter(m + "c"):
            ref = c.get("r")
            if not ref:
                continue
            tipo = c.get("t")
            v = c.find("m:v", ns)
            f = c.find("m:f", ns)
            formula = (f.text or "") if f is not None else None
            texto = v.text if v is not None else None
            valor: object = None
            erro = False
            if tipo == "inlineStr":
                valor = "".join(t.text or "" for t in c.iter(m + "t"))
            elif texto is None:
                valor = None
            elif tipo == "s":
                indice = int(texto)
                valor = pasta._strings[indice] if indice < len(pasta._strings) else None
            elif tipo == "str":
                valor = texto
            elif tipo == "b":
                valor = texto in ("1", "true")
            elif tipo == "e":
                valor, erro = texto, True
            elif tipo == "d":
                valor = _ler_iso(texto)
            else:
                numero = float(texto)
                estilo = int(c.get("s", "0"))
                if estilo < len(pasta._formatos_data) and pasta._formatos_data[estilo]:
                    valor = pasta._serial_para_data(numero)
                else:
                    valor = int(numero) if numero == int(numero) and "." not in texto and "E" not in texto.upper() else numero
            if valor is None and formula is None:
                continue
            self._celulas[ref] = Celula(valor, formula, erro)

    def __getitem__(self, ref: str) -> Celula:
        return self._celulas.get(ref.upper(), CELULA_VAZIA)

    def valor(self, ref: str):
        return self[ref].valor

    def texto(self, ref: str) -> str | None:
        v = self.valor(ref)
        if v is None:
            return None
        return v if isinstance(v, str) else str(v)

    def numero(self, ref: str) -> float | None:
        v = self.valor(ref)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        return float(v)

    def ultima_linha(self) -> int:
        return max((separar_ref(r)[1] for r in self._celulas), default=0)

    def celulas_com_erro(self, linhas: range | None = None, colunas: str | None = None) -> list[str]:
        """Referências das células com erro de fórmula (#REF!, #VALUE! etc.)."""
        achadas = []
        for ref, cel in self._celulas.items():
            if not cel.erro:
                continue
            col, lin = separar_ref(ref)
            if linhas is not None and lin not in linhas:
                continue
            if colunas is not None and col not in colunas:
                continue
            achadas.append(ref)
        return sorted(achadas, key=lambda r: (separar_ref(r)[1], coluna_para_numero(separar_ref(r)[0])))


def _ler_iso(texto: str):
    """Datas e horas em ISO 8601, aceitando frações longas de segundo."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}):(\d{2}))?(?:\.\d+)?Z?", texto.strip())
    if m:
        ano, mes, dia, hh, mm, ss = m.groups()
        if hh is None:
            return date(int(ano), int(mes), int(dia))
        return datetime(int(ano), int(mes), int(dia), int(hh), int(mm), int(ss))
    h = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?", texto.strip())
    if h:
        return time(int(h.group(1)), int(h.group(2)), int(h.group(3)))
    return texto
