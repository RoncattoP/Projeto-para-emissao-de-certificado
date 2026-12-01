"""Emissão do certificado de calibração em PDF, no layout do modelo da Schulz.

A página do certificado segue o modelo (cabeçalho, seções 1 a 6, assinatura, notas e rodapé).
O modelo não tem coluna de aprovação, então o resultado de cada parâmetro vai em um anexo,
identificado como parte do sistema e não do modelo da empresa. Os textos fixos e o logotipo
vêm da planilha importada, não do código.
Requer a biblioteca reportlab.
"""
from __future__ import annotations

import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)
from xml.sax.saxutils import escape

from .formatacao import fmt_ptbr
from .persistencia import CertificadoConsolidado
from .relatorio import conclusao, data_br, linhas_resultado, rotulo

AZUL = colors.HexColor("#0B3470")
CINZA = colors.HexColor("#C9C9C9")
MARGEM = 1.6 * cm
LARGURA, ALTURA = A4


class _CanvasNumerado(pdf_canvas.Canvas):
    """Canvas que conhece o total de páginas, para escrever 'Folha 01/02'."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._paginas = []

    def showPage(self):
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._paginas)
        for estado in self._paginas:
            self.__dict__.update(estado)
            self._rodape_pagina(total)
            super().showPage()
        super().save()

    def _rodape_pagina(self, total: int):
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.black)
        self.drawCentredString(LARGURA / 2, 1.95 * cm, f"Folha {self._pageNumber:02d}/{total:02d}")


def _estilos():
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=8.8, leading=11.5, spaceAfter=1.5)
    return {
        "base": base,
        "secao": ParagraphStyle("secao", parent=base, fontName="Helvetica-Bold", fontSize=9.2, spaceBefore=7, spaceAfter=3),
        "just": ParagraphStyle("just", parent=base, alignment=TA_JUSTIFY, spaceAfter=3),
        "recuo": ParagraphStyle("recuo", parent=base, leftIndent=0.6 * cm),
        "centro": ParagraphStyle("centro", parent=base, alignment=TA_CENTER),
        "nota": ParagraphStyle("nota", parent=base, fontSize=6.6, leading=8.1, alignment=TA_JUSTIFY, spaceAfter=1),
        "celula": ParagraphStyle("celula", parent=base, fontSize=8.2, leading=10, alignment=TA_CENTER, spaceAfter=0),
        "titulo": ParagraphStyle("titulo", parent=base, fontName="Helvetica-Bold", fontSize=12, spaceAfter=6),
    }


def _p(texto, estilo):
    return Paragraph(escape(str(texto)), estilo)


def _cabecalho(canv, doc, c: CertificadoConsolidado):
    cab = c.cabecalho
    canv.saveState()
    topo = ALTURA - 0.9 * cm
    canv.setFillColor(AZUL)
    canv.rect(MARGEM, topo, LARGURA - 2 * MARGEM, 0.28 * cm, stroke=0, fill=1)
    canv.setFillColor(CINZA)
    canv.rect(6.7 * cm, topo - 1.55 * cm, LARGURA - MARGEM - 6.7 * cm, 0.42 * cm, stroke=0, fill=1)
    if cab["logo"]:
        try:
            leitor = ImageReader(io.BytesIO(cab["logo"]))
            w, h = leitor.getSize()
            largura = 4.3 * cm
            canv.drawImage(leitor, MARGEM + 0.3 * cm, topo - 1.95 * cm, width=largura, height=largura * h / w, mask="auto")
        except Exception:
            canv.setFont("Helvetica-BoldOblique", 26)
            canv.setFillColor(AZUL)
            canv.drawString(MARGEM + 0.3 * cm, topo - 1.5 * cm, "SCHULZ")
    texto = canv.beginText(7.0 * cm, topo - 1.5 * cm)
    texto.setFont("Helvetica-Bold", 25)
    texto.setHorizScale(74)
    texto.setFillColor(AZUL)
    texto.textOut("Certificado de Calibração")
    canv.drawText(texto)
    canv.setFillColor(colors.black)
    canv.setFont("Helvetica-Bold", 10.5)
    canv.drawCentredString(LARGURA / 2 - 0.4 * cm, topo - 2.75 * cm,
                           f"Certificado de Calibração nº  {cab['numero']}        Data:  {data_br(cab['data_calibracao'])}")
    # rodapé: linhas de endereço da empresa
    textos = c.textos
    canv.setStrokeColor(colors.black)
    canv.setLineWidth(0.8)
    canv.line(MARGEM, 2.35 * cm, LARGURA - MARGEM, 2.35 * cm)
    canv.setFont("Helvetica", 6.3)
    for i, chave in enumerate(("rodape_1", "rodape_2")):
        if textos.get(chave):
            canv.drawCentredString(LARGURA / 2, 1.5 * cm - i * 0.33 * cm, textos[chave])
    canv.setFillColor(AZUL)
    canv.rect(MARGEM, 0.7 * cm, LARGURA - 2 * MARGEM, 0.22 * cm, stroke=0, fill=1)
    canv.restoreState()


def _tabela_resultados(c: CertificadoConsolidado, est):
    cab = ["Parâmetro avaliado", "Valor nominal", "Tol. +", "Tol. -", "Valor obtido", "Erro"]
    dados = [[Paragraph(f"<b>{t}</b>", est["celula"]) for t in cab]]
    for r in linhas_resultado(c):
        dados.append([_p(r.parametro, est["celula"])] + [_p(fmt_ptbr(v), est["celula"])
                      for v in (r.nominal, r.tol_mais, r.tol_menos, r.media, r.erro)])
    largura = LARGURA - 2 * MARGEM - 1.0 * cm
    tabela = Table(dados, colWidths=[largura * f for f in (0.30, 0.14, 0.14, 0.14, 0.16, 0.12)], repeatRows=1)
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DADADA")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.1),
    ]))
    return tabela


def _corpo(c: CertificadoConsolidado):
    est = _estilos()
    cab, t = c.cabecalho, c.textos
    k = fmt_ptbr(cab["fator_k"], 2)
    corpo = [
        Paragraph(f"<b>Solicitante:</b> {escape(cab['solicitante'])}", est["base"]),
        Paragraph("1. Descrição do instrumento calibrado", est["secao"]),
        Paragraph(f"Denominação: {escape(cab['nome_equipamento'])}", est["base"]),
        Paragraph(f"Código: {escape(cab['codigo_tag'])}", est["base"]),
        Paragraph(f"Fabricante: {escape(rotulo(cab['equipamento_fabricante']))}", est["base"]),
        Paragraph("2. Padrão utilizado", est["secao"]),
        Paragraph(f"*{escape(cab['padrao_descricao'])} {escape(cab['padrao_codigo'])} - {escape(rotulo(cab['padrao_fabricante']))}", est["base"]),
        Paragraph(f"Certificado de Calibração n° {escape(cab['padrao_certificado'])} - {escape(rotulo(cab['padrao_fabricante']))}; "
                  f"de {data_br(cab['padrao_data_calibracao'])} - Próxima Calibração: {data_br(cab['padrao_proxima_calibracao'])}", est["base"]),
        Paragraph("3. Procedimento de calibração", est["secao"]),
        Paragraph(f"Nr. do procedimento / revisão: {escape(cab['procedimento'])}.", est["recuo"]),
    ]
    if t.get("metodo"):
        corpo.append(_p(t["metodo"], est["just"]))
    if t.get("temperatura"):
        corpo.append(_p(t["temperatura"], est["just"]))
    corpo += [
        Paragraph("4. Resultados (mm)", est["secao"]),
        _tabela_resultados(c, est),
        Spacer(1, 7),
        Paragraph(f"<b>5. Incerteza de medição:</b>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{fmt_ptbr(cab['incerteza_mm'])} mm&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;k = {k}", est["base"]),
        Paragraph("6. Observações", est["secao"]),
    ]
    if cab["observacoes"]:
        corpo.append(_p(cab["observacoes"], est["just"]))
    corpo += [
        Spacer(1, 8),
        Paragraph(f"<b>Técnico executante:</b>&nbsp;&nbsp;&nbsp;{escape(cab['nome_tecnico'])}", est["base"]),
        Spacer(1, 14),
        Paragraph("______________________________", est["centro"]),
        Paragraph(escape(cab["signatario"]), est["centro"]),
        Paragraph(f"<font size=7>{escape(cab['signatario_cargo'] or 'Signatário Autorizado')}</font>", est["centro"]),
        Spacer(1, 5),
    ]
    notas = [Paragraph("Notas:", ParagraphStyle("n0", parent=est["nota"], fontName="Helvetica-Bold"))]
    for chave in ("nota_incerteza", "nota_resultados", "nota_reproducao", "nota_final"):
        if t.get(chave):
            notas.append(_p(t[chave], est["nota"]))
    corpo.append(KeepTogether(notas))
    return corpo, est


def _anexo(c: CertificadoConsolidado, est):
    cab = c.cabecalho
    u = fmt_ptbr(cab["incerteza_mm"])
    cabec = ["Parâmetro", "Limite inferior", "Limite superior", "Valor obtido", "Situação"]
    dados = [[Paragraph(f"<b>{t}</b>", est["celula"]) for t in cabec]]
    for r in linhas_resultado(c):
        inferior = "-" if r.geometrica else fmt_ptbr(r.limite_inferior)
        dados.append([_p(r.parametro, est["celula"]), _p(inferior, est["celula"]), _p(fmt_ptbr(r.limite_superior), est["celula"]),
                      _p(fmt_ptbr(r.media), est["celula"]), Paragraph(f"<b>{r.status}</b>", est["celula"])])
    largura = LARGURA - 2 * MARGEM - 1.0 * cm
    tabela = Table(dados, colWidths=[largura * f for f in (0.30, 0.18, 0.18, 0.16, 0.18)], repeatRows=1)
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DADADA")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    return [
        PageBreak(),
        Paragraph(f"Anexo ao certificado nº {escape(cab['numero'])}: avaliação de conformidade", est["titulo"]),
        Paragraph("Este anexo é emitido pelo sistema e não faz parte do modelo de certificado da Schulz. Ele informa se cada "
                  "parâmetro atende à tolerância.", est["just"]),
        Paragraph(f"<b>Regra aplicada:</b> um parâmetro é APROVADO quando o intervalo [valor obtido - U ; valor obtido + U] cabe "
                  f"nos limites de tolerância, com U = {u} mm (incerteza expandida, k = {fmt_ptbr(cab['fator_k'], 2)}). Os limites são o "
                  "valor nominal somado a Tol. + e a Tol. -. Em características geométricas (valor nominal 0 e Tol. - 0, como "
                  "planicidade e posição) só o limite superior é verificado.", est["just"]),
        Spacer(1, 6),
        tabela,
        Spacer(1, 10),
        Paragraph(f"<b>Resultado geral da calibração:</b> {conclusao(c)}", ParagraphStyle("res", parent=est["base"], fontSize=10.5, leading=14)),
    ]


def gerar_certificado_pdf(c: CertificadoConsolidado, destino: str | Path) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    corpo, est = _corpo(c)
    corpo += _anexo(c, est)
    doc = SimpleDocTemplate(
        str(destino), pagesize=A4, leftMargin=MARGEM + 0.5 * cm, rightMargin=MARGEM + 0.5 * cm,
        topMargin=4.3 * cm, bottomMargin=2.55 * cm,
        title=f"Certificado de Calibração nº {c.cabecalho['numero']}", author="Sistema Schulz_Calibracao (MVP)")
    doc.build(corpo, onFirstPage=lambda cv, d: _cabecalho(cv, d, c), onLaterPages=lambda cv, d: _cabecalho(cv, d, c),
              canvasmaker=_CanvasNumerado)
    return destino
