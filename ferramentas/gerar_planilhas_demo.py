"""Gera planilhas de demonstração (dados fictícios) a partir da Planilha do Software.

Uso:
    python ferramentas/gerar_planilhas_demo.py "<planilha base .xlsx>" "<pasta de saída>"

Cenários gerados (para o vídeo da AV 05):
    DEMO_01_dados_inconsistentes.xlsx  espaços, aspas, "não consta", N/A, vírgula decimal... (saneamento)
    DEMO_02_aprovado.xlsx              medições dentro da tolerância -> APROVADO
    DEMO_03_reprovado.xlsx             medições originais -> REPROVADO
    DEMO_04_padrao_vencido.xlsx        padrão fora da validade -> importação BLOQUEADA (RN03)

Nomes de pessoas, matrícula e autoria do arquivo são trocados por dados fictícios em todas as
abas. As planilhas geradas NÃO devem ir para o repositório público: contêm a estrutura e os
textos da planilha da empresa.
"""
from __future__ import annotations

import re
import statistics
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from schulz.leitor_xlsx import Pasta  # noqa: E402
from schulz.planilha_software import ler_planilha_software  # noqa: E402

TECNICO = "Ana Paula Ferreira"
MATRICULA = "1234-5"
SIGNATARIO = "Ricardo Alves Moreira"
TAG = "703.9001"
U_MM = 0.002          # incerteza expandida impressa (mm), igual à da planilha base
PRIMEIRA_LINHA_IMPORTACAO, PRIMEIRA_LINHA_REGISTRO = 7, 30


class Livro:
    """Edita células direto no XML, sem alterar o restante do arquivo."""

    def __init__(self, caminho: Path):
        with zipfile.ZipFile(caminho) as z:
            self.itens = [(i, z.read(i.filename)) for i in z.infolist()]
        wb = self._texto("xl/workbook.xml")
        rels = self._texto("xl/_rels/workbook.xml.rels")
        alvo_por_id = {}
        for rel in re.findall(r"<Relationship\b[^>]*>", rels):
            alvo_por_id[re.search(r'Id="([^"]+)"', rel).group(1)] = re.search(r'Target="([^"]+)"', rel).group(1).lstrip("/")
        self.abas = {}
        for folha in re.findall(r"<(?:\w+:)?sheet\b[^>]*>", wb):
            nome = re.search(r'\bname="([^"]+)"', folha).group(1)
            rid = re.search(r'\b(?:r:)?id="(rId\d+)"', folha).group(1)
            alvo = alvo_por_id[rid]
            self.abas[nome] = alvo if alvo.startswith("xl/") else "xl/" + alvo

    def _texto(self, nome: str) -> str:
        return next(d for i, d in self.itens if i.filename == nome).decode("utf-8")

    def _gravar(self, nome: str, texto: str) -> None:
        self.itens = [(i, texto.encode("utf-8") if i.filename == nome else d) for i, d in self.itens]

    def _celula(self, aba: str, ref: str) -> tuple[str, re.Match]:
        xml = self._texto(self.abas[aba])
        m = re.search(r'<c r="%s"(?P<attr>[^>]*?)(?:/>|>(?P<corpo>.*?)</c>)' % ref, xml, re.S)
        if not m:
            raise KeyError(f"{aba}!{ref} não existe na planilha base")
        return xml, m

    def _trocar(self, aba: str, ref: str, novo) -> None:
        xml, m = self._celula(aba, ref)
        estilo = re.search(r'\ss="\d+"', m.group("attr"))
        corpo = m.group("corpo") or ""
        self._gravar(self.abas[aba], xml[:m.start()] + novo(estilo.group(0) if estilo else "", corpo) + xml[m.end():])

    def numero(self, aba: str, ref: str, valor: float) -> None:
        """Célula de entrada recebe o número; célula com fórmula só tem o valor em cache atualizado."""
        def novo(s, corpo):
            formula = re.search(r"<f\b.*?(?:/>|</f>)", corpo, re.S)
            return f'<c r="{ref}"{s}>{formula.group(0) if formula else ""}<v>{valor!r}</v></c>'
        self._trocar(aba, ref, novo)

    def texto(self, aba: str, ref: str, valor: str) -> None:
        self._trocar(aba, ref, lambda s, corpo: f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{escape(valor)}</t></is></c>')

    def data(self, aba: str, ref: str, iso: str) -> None:
        self._trocar(aba, ref, lambda s, corpo: f'<c r="{ref}"{s} t="d"><v>{iso}</v></c>')

    def substituir_em_tudo(self, antigo: str, novo: str) -> None:
        a, n = escape(antigo).encode("utf-8"), escape(novo).encode("utf-8")
        self.itens = [(i, d.replace(a, n) if i.filename.endswith(".xml") else d) for i, d in self.itens]

    def anonimizar_autoria(self) -> None:
        for i, d in self.itens:
            if i.filename == "docProps/core.xml":
                t = d.decode("utf-8")
                t = re.sub(r"(<dc:creator>).*?(</dc:creator>)", r"\1Demonstração\2", t, flags=re.S)
                t = re.sub(r"(<cp:lastModifiedBy>).*?(</cp:lastModifiedBy>)", r"\1Demonstração\2", t, flags=re.S)
                self._gravar(i.filename, t)
        wb = self._texto("xl/workbook.xml")
        if "fullCalcOnLoad" not in wb:  # o Excel recalcula tudo ao abrir
            self._gravar("xl/workbook.xml", re.sub(r"<((?:\w+:)?calcPr)\b", r'<\1 fullCalcOnLoad="1"', wb, count=1))

    def salvar(self, destino: Path) -> Path:
        destino.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            for info, dados in self.itens:
                z.writestr(info, dados)
        return destino


def _base(planilha: Path, numero: str) -> Livro:
    with Pasta(planilha) as p:
        comp, prot = p.aba("Complemento"), p.aba("Protocolo")
        nome_real, matricula_real = str(comp.valor("B76")).strip(), str(comp.valor("B77")).strip()
        indice = int(prot.numero("F1"))
        signatario_real = str(prot.valor(f"D{3 * indice}")).strip()
    livro = Livro(planilha)
    for real, ficticio in ((nome_real, TECNICO), (signatario_real, SIGNATARIO)):
        livro.substituir_em_tudo(real, ficticio)
    livro.texto("Complemento", "B76", TECNICO)
    livro.texto("Complemento", "B77", MATRICULA)
    livro.texto("Protocolo", f"D{3 * indice}", SIGNATARIO)
    livro.texto("Complemento", "B40", TAG)
    livro.texto("Complemento", "B75", numero)
    livro.anonimizar_autoria()
    # a matrícula real fica só na tabela de textos compartilhados; troca exata do elemento
    sst = livro._texto("xl/sharedStrings.xml")
    livro._gravar("xl/sharedStrings.xml", sst.replace(f">{escape(matricula_real)}</", f">{MATRICULA}</"))
    return livro


def _medicoes(planilha: Path) -> list[tuple[str, float, float, float, float, float]]:
    with Pasta(planilha) as p:
        aba = p.aba("Importação")
        linhas = []
        for linha in range(PRIMEIRA_LINHA_IMPORTACAO, PRIMEIRA_LINHA_IMPORTACAO + 35):
            if aba.valor(f"B{linha}") is None:
                continue
            linhas.append((linha, *(aba.numero(f"{c}{linha}") for c in "CDEFG")))
        return linhas


def _gravar_medicao(livro: Livro, linha: int, m1: float, m2: float) -> None:
    livro.numero("Importação", f"F{linha}", m1)
    livro.numero("Importação", f"G{linha}", m2)
    reg = PRIMEIRA_LINHA_REGISTRO + (linha - PRIMEIRA_LINHA_IMPORTACAO)
    for col, valor in (("F", m1), ("G", m2), ("H", (m1 + m2) / 2), ("I", statistics.stdev([m1, m2]))):
        try:
            livro.numero("Registro", f"{col}{reg}", valor)
        except KeyError:
            pass


def gerar(planilha: Path, saida: Path) -> list[Path]:
    feitos = []

    # 02: APROVADO. Medições fora da tolerância são deslocadas igualmente (o desvio padrão,
    # e portanto a incerteza, não muda) até a média ficar a 40% da faixa permitida.
    livro = _base(planilha, "00102/2026")
    for linha, nominal, tol_mais, tol_menos, m1, m2 in _medicoes(planilha):
        media = (m1 + m2) / 2
        inferior = None if (nominal == 0 and tol_menos == 0) else nominal + tol_menos
        superior = nominal + tol_mais
        fora = media + U_MM > superior or (inferior is not None and media - U_MM < inferior)
        if fora:
            alvo = nominal + 0.4 * tol_mais if inferior is None else nominal
            desloc = round(alvo - media, 4)
            n1, n2 = round(m1 + desloc, 4), round(m2 + desloc, 4)
            if inferior is None and min(n1, n2) < 0:
                n1, n2 = alvo, alvo
            _gravar_medicao(livro, linha, n1, n2)
    feitos.append(livro.salvar(saida / "DEMO_02_aprovado.xlsx"))

    # 03: REPROVADO. Medições originais (6 posições fora da tolerância).
    feitos.append(_base(planilha, "00103/2026").salvar(saida / "DEMO_03_reprovado.xlsx"))

    # 04: padrão vencido. A próxima calibração do padrão fica antes da data da calibração.
    livro = _base(planilha, "00104/2026")
    livro.data("Padrões", "I5", "2026-06-30T00:00:00")
    feitos.append(livro.salvar(saida / "DEMO_04_padrao_vencido.xlsx"))

    # 01: dados inconsistentes, como chegam do preenchimento manual.
    livro = _base(planilha, "00101/2026")
    livro.texto("Complemento", "B76", "  Ana   Paula  Ferreira ")        # espaços nas pontas e internos
    livro.texto("Complemento", "B77", " 1234-5")                          # matrícula com máscara e espaço
    livro.texto("Complemento", "B24", "“Ferramentaria”")          # aspas tipográficas
    livro.texto("Complemento", "B21", "Metrologia\t")                     # tabulação
    livro.texto("Complemento", "B42", "N/A")                              # não aplicável
    livro.texto("Complemento", "B43", "não consta")                       # ausência controlada
    livro.texto("Complemento", "B44", "---")                              # caracteres sem significado
    livro.texto("Complemento", "B40", "703. 9001")                        # espaço dentro do código
    livro.texto("Registro", "H5", "20,2 °C")                              # vírgula decimal e unidade
    primeira = _medicoes(planilha)[0]
    livro.texto("Importação", f"F{primeira[0]}", f"{primeira[4]:.6f}".replace(".", ","))  # número como texto
    feitos.append(livro.salvar(saida / "DEMO_01_dados_inconsistentes.xlsx"))
    return sorted(feitos)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    for arquivo in gerar(Path(sys.argv[1]), Path(sys.argv[2])):
        imp = ler_planilha_software(arquivo)
        situacao = "PODE EMITIR" if imp.pode_emitir else "BLOQUEADA/REJEITADA"
        print(f"{arquivo.name:36} {situacao:20} resultado={imp.resultado:10} ocorrências={len(imp.ocorrencias):3}")
        for b in imp.bloqueios:
            print(f"    bloqueio: {b}")
        for r in imp.rejeicoes:
            print(f"    rejeição: {r.regra} {r.campo}: {r.motivo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
