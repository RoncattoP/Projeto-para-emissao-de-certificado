"""Gerador de certificados de calibração (AV 04): ETL + banco SQLite + PDF.

Fluxo: planilha .xlsx -> leitura e saneamento (AV 01) -> cálculo e avaliação
-> gravação no SQLite -> consulta com JOIN -> certificado em PDF.

Uso:
    python 07_gerador_certificado.py                      abre a tela
    python 07_gerador_certificado.py planilha.xlsx        importa e emite pelo terminal
    python 07_gerador_certificado.py --listar             certificados já gravados
    python 07_gerador_certificado.py --historico          importações aceitas e recusadas
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

PASTA_BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
if str(PASTA_BASE) not in sys.path:
    sys.path.insert(0, str(PASTA_BASE))

from schulz.persistencia import (CertificadoDuplicado, ErroPersistencia, conectar, consultar_certificado,  # noqa: E402
                                 gravar_importacao, historico_importacoes, listar_certificados,
                                 ocorrencias_do_certificado, registrar_recusa)
from schulz.planilha_software import ler_planilha_software  # noqa: E402
from schulz.relatorio import resumo_texto  # noqa: E402

BANCO_PADRAO = PASTA_BASE / "schulz_calibracao.db"
SAIDA_PADRAO = PASTA_BASE / "certificados_emitidos"

EMITIDO, RECUSADO, DUPLICADO, ERRO = "EMITIDO", "RECUSADO", "DUPLICADO", "ERRO"


@dataclass
class Resultado:
    situacao: str
    mensagens: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    id_certificado: int | None = None
    pdf: Path | None = None
    resumo: str = ""
    saneamento: list[tuple] = field(default_factory=list)   # (regra, campo, original, tratado, detalhe), lido do banco

    @property
    def ok(self) -> bool:
        return self.situacao == EMITIDO


def texto_saneamento(linhas: list[tuple]) -> str:
    """Tabela 'antes e depois' do saneamento, como foi gravada na tabela ocorrencia_saneamento."""
    if not linhas:
        return "SANEAMENTO: nenhum ajuste foi necessário."

    def curto(v) -> str:
        t = "NULL" if v is None else repr(str(v))
        return t if len(t) <= 30 else t[:27] + "...'"

    saida = [f"SANEAMENTO APLICADO ({len(linhas)} ocorrências gravadas no SQLite, tabela ocorrencia_saneamento)",
             f"{'Regra':<6} {'Campo':<26} {'Original':<31} {'Tratado':<31} Descrição", "-" * 130]
    for regra, campo, original, tratado, detalhe in linhas:
        saida.append(f"{regra:<6} {campo[:26]:<26} {curto(original):<31} {curto(tratado):<31} {detalhe}")
    return "\n".join(saida)


def processar(planilha: str | Path, banco: str | Path = BANCO_PADRAO, saida: str | Path = SAIDA_PADRAO,
              emitir_pdf: bool = True) -> Resultado:
    """Importa a planilha, grava no banco e emite o PDF. Nunca levanta exceção de regra de negócio."""
    planilha = Path(planilha)
    if not planilha.is_file():
        return Resultado(ERRO, [f"Arquivo não encontrado: {planilha}"])
    try:
        imp = ler_planilha_software(planilha)
    except Exception as erro:  # arquivo ilegível de forma inesperada
        return Resultado(ERRO, [f"Falha ao ler a planilha: {erro}"])
    conexao = conectar(banco)
    try:
        if not imp.pode_emitir:
            registrar_recusa(conexao, imp)
            problemas = list(imp.bloqueios) + [f"{r.regra} ({r.campo}): {r.motivo}" for r in imp.rejeicoes]
            return Resultado(RECUSADO, problemas or ["Importação não pôde ser concluída."], list(imp.avisos))
        try:
            id_cert = gravar_importacao(conexao, imp)
        except CertificadoDuplicado as erro:
            return Resultado(DUPLICADO, [str(erro)], list(imp.avisos))
        except ErroPersistencia as erro:
            return Resultado(RECUSADO, [str(erro)], list(imp.avisos))
        consolidado = consultar_certificado(conexao, id_cert)
        res = Resultado(EMITIDO, [], list(imp.avisos), id_cert, None, resumo_texto(consolidado),
                        [tuple(l) for l in ocorrencias_do_certificado(conexao, id_cert)])
        if emitir_pdf:
            try:
                from schulz.certificado_pdf import gerar_certificado_pdf
            except ImportError:
                res.avisos.append("Biblioteca reportlab ausente: os dados foram gravados, mas o PDF não foi gerado.")
                return res
            nome = f"certificado_{consolidado.cabecalho['numero'].replace('/', '-')}.pdf"
            res.pdf = gerar_certificado_pdf(consolidado, Path(saida) / nome)
        return res
    finally:
        conexao.close()


def emitir_do_banco(id_certificado: int, banco: str | Path = BANCO_PADRAO, saida: str | Path = SAIDA_PADRAO) -> Path:
    """Reemite o PDF de um certificado já gravado, sem reler a planilha."""
    from schulz.certificado_pdf import gerar_certificado_pdf
    conexao = conectar(banco)
    try:
        c = consultar_certificado(conexao, id_certificado)
        nome = f"certificado_{c.cabecalho['numero'].replace('/', '-')}.pdf"
        return gerar_certificado_pdf(c, Path(saida) / nome)
    finally:
        conexao.close()


def _imprimir(res: Resultado) -> int:
    for aviso in res.avisos:
        print(f"[aviso] {aviso}")
    if res.ok:
        print(res.resumo)
        print("\n" + texto_saneamento(res.saneamento))
        print(f"\nCertificado gravado no banco (id {res.id_certificado}).")
        print(f"PDF: {res.pdf}" if res.pdf else "PDF não gerado.")
        return 0
    print(f"[{res.situacao}]")
    for m in res.mensagens:
        print(f" - {m}")
    return 1


def _cli(args: argparse.Namespace) -> int:
    if args.listar or args.historico:
        conexao = conectar(args.banco)
        try:
            if args.listar:
                for l in listar_certificados(conexao):
                    print(f"{l['id_certificado']:>4}  {l['numero']:<12} {l['resultado']}")
            else:
                for l in historico_importacoes(conexao):
                    print(f"{l['id_importacao']:>4}  {l['situacao']:<10} {l['arquivo']}  {l['detalhes'] or ''}")
        finally:
            conexao.close()
        return 0
    return _imprimir(processar(args.planilha, args.banco, args.saida, not args.sem_pdf))


def _tela(banco: Path, saida: Path) -> int:
    import os
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    janela = tk.Tk()
    janela.title("Schulz | Certificados de Calibração")
    janela.geometry("1100x650")
    caminho = tk.StringVar()
    estado = {"pdf": None}

    topo = ttk.Frame(janela, padding=10)
    topo.pack(fill="x")
    ttk.Label(topo, text="Planilha do Software:").pack(side="left")
    ttk.Entry(topo, textvariable=caminho, width=60).pack(side="left", padx=6, fill="x", expand=True)

    def escolher():
        arq = filedialog.askopenfilename(title="Escolha a planilha", filetypes=[("Planilhas Excel", "*.xlsx *.xlsm")])
        if arq:
            caminho.set(arq)

    ttk.Button(topo, text="Procurar...", command=escolher).pack(side="left")

    barra = ttk.Frame(janela, padding=(10, 0))
    barra.pack(fill="x")
    saida_txt = tk.Text(janela, wrap="none", font=("Consolas", 10), state="disabled")
    saida_txt.pack(fill="both", expand=True, padx=10, pady=10)

    def mostrar(texto: str):
        saida_txt.config(state="normal")
        saida_txt.delete("1.0", "end")
        saida_txt.insert("1.0", texto)
        saida_txt.config(state="disabled")

    def abrir_pdf():
        if estado["pdf"] and Path(estado["pdf"]).is_file():
            os.startfile(str(estado["pdf"]))  # noqa: S606 (Windows)

    botao_pdf = ttk.Button(barra, text="Abrir PDF", command=abrir_pdf, state="disabled")

    def emitir():
        if not caminho.get().strip():
            messagebox.showwarning("Planilha", "Escolha uma planilha primeiro.")
            return
        res = processar(caminho.get().strip(), banco, saida)
        estado["pdf"] = res.pdf
        botao_pdf.config(state="normal" if res.pdf else "disabled")
        partes = [f"SITUAÇÃO: {res.situacao}\n"]
        partes += [f"[aviso] {a}" for a in res.avisos]
        partes += [f" - {m}" for m in res.mensagens]
        if res.ok:
            partes.append("\n" + res.resumo)
            if res.pdf:
                partes.append(f"\nPDF salvo em: {res.pdf}")
            partes.append("\n" + texto_saneamento(res.saneamento))
        mostrar("\n".join(partes))

    def listar():
        conexao = conectar(banco)
        try:
            linhas = [f"{l['id_certificado']:>4}  {l['numero']:<12} {l['resultado']}" for l in listar_certificados(conexao)]
            hist = [f"{l['id_importacao']:>4}  {l['situacao']:<10} {l['arquivo']}" for l in historico_importacoes(conexao)]
        finally:
            conexao.close()
        mostrar("CERTIFICADOS GRAVADOS\n" + ("\n".join(linhas) or "(nenhum)") + "\n\nHISTÓRICO DE IMPORTAÇÕES\n" + ("\n".join(hist) or "(nenhuma)"))

    ttk.Button(barra, text="Importar e emitir certificado", command=emitir).pack(side="left")
    botao_pdf.pack(side="left", padx=6)
    ttk.Button(barra, text="Histórico", command=listar).pack(side="left")
    mostrar("Escolha a Planilha do Software e clique em \"Importar e emitir certificado\".")
    janela.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gerador de certificados de calibração")
    p.add_argument("planilha", nargs="?", help="planilha .xlsx a importar")
    p.add_argument("--banco", type=Path, default=BANCO_PADRAO)
    p.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    p.add_argument("--sem-pdf", action="store_true")
    p.add_argument("--listar", action="store_true")
    p.add_argument("--historico", action="store_true")
    p.add_argument("--tela", action="store_true")
    args = p.parse_args(argv)
    if args.tela or not (args.planilha or args.listar or args.historico):
        return _tela(args.banco, args.saida)
    return _cli(args)


if __name__ == "__main__":
    sys.exit(main())
