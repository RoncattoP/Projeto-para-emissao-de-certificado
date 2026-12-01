"""Cria planilhas .xlsx pequenas, com dados fictícios, para testar o leitor."""
from __future__ import annotations

import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

PADRAO = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
ESTRITO = {"m": "http://purl.oclc.org/ooxml/spreadsheetml/main",
           "r": "http://purl.oclc.org/ooxml/officeDocument/relationships"}


def serial_excel(d: date) -> int:
    return (d - date(1899, 12, 30)).days


def criar_xlsx(caminho: Path, estrito: bool = False, com_macros: bool = False) -> Path:
    ns = ESTRITO if estrito else PADRAO
    strings = ["Olá", "Texto compartilhado"]
    celulas = [
        '<c r="A1" t="s"><v>0</v></c>',
        '<c r="A2"><v>12.5</v></c>',
        '<c r="A3"><v>7</v></c>',
        f'<c r="A4" s="1"><v>{serial_excel(date(2026, 8, 26))}</v></c>',
        '<c r="A5" t="e"><f>#REF!</f><v>#REF!</v></c>',
        '<c r="A6"><f>A2*2</f><v>25</v></c>',
        '<c r="A7" t="inlineStr"><is><t>em linha</t></is></c>',
        '<c r="A8" t="b"><v>1</v></c>',
        '<c r="A9" t="str"><f>"x"&amp;"y"</f><v>xy</v></c>',
        '<c r="B1" t="s"><v>1</v></c>',
    ]
    if estrito:
        celulas.append('<c r="A10" t="d"><v>2026-08-26T16:47:10.00000000465661175</v></c>')
        celulas.append('<c r="A11" t="d"><v>04:17:00.000000000000375</v></c>')
    sheet = (f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns["m"]}"><sheetData>'
             + _linhas_por_ref(celulas) + '</sheetData></worksheet>')
    workbook = (f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns["m"]}" xmlns:r="{ns["r"]}"><sheets>'
                '<sheet name="Dados" sheetId="1" r:id="rId1"/>'
                '<sheet name="Oculta" sheetId="2" state="hidden" r:id="rId2"/></sheets></workbook>')
    tipo = "http://purl.oclc.org/ooxml/officeDocument/relationships/worksheet" if estrito else \
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{tipo}" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="rId2" Type="{tipo}" Target="worksheets/sheet2.xml"/></Relationships>')
    shared = (f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{ns["m"]}">'
              + "".join(f"<si><t>{escape(t)}</t></si>" for t in strings) + "</sst>")
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="{ns["m"]}"><cellXfs>'
              '<xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
    oculta = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns["m"]}"><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/worksheets/sheet2.xml", oculta)
        z.writestr("xl/sharedStrings.xml", shared)
        z.writestr("xl/styles.xml", styles)
        if com_macros:
            z.writestr("xl/vbaProject.bin", b"macro")
    return caminho


def _linhas_por_ref(celulas: list[str]) -> str:
    """Agrupa as células por número de linha, a partir do atributo r."""
    import re
    por_linha: dict[int, list[str]] = {}
    for c in celulas:
        ref = re.search(r'r="([A-Z]+)(\d+)"', c)
        por_linha.setdefault(int(ref.group(2)), []).append(c)
    return "".join(f'<row r="{n}">{"".join(cs)}</row>' for n, cs in sorted(por_linha.items()))
