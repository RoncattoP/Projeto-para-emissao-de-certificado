"""Gravação e consulta das calibrações no SQLite (extensão do banco da AV 3).

O esquema base (tecnico, equipamento e medicao) é o do 03_banco.sql, sem alterações.
A AV 4 acrescenta tabelas (padrao, certificado, importacao_log, ocorrencia_saneamento) e
colunas novas em tabelas existentes, só quando ainda não existem, então o banco antigo continua
funcionando. Toda gravação é uma única transação: ou entra tudo, ou nada.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .calibracao import APROVADO, REPROVADO
from .planilha_software import ImportacaoCalibracao
from .saneamento import NAO_CONSTA, chave_busca

# Idêntico ao 03_banco.sql (um teste confere a igualdade).
ESQUEMA_BASE = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tecnico (
    id_tecnico   INTEGER PRIMARY KEY AUTOINCREMENT,
    nome_tecnico TEXT NOT NULL,
    matricula    TEXT NOT NULL UNIQUE,
    email        TEXT NOT NULL,
    setor        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS equipamento (
    id_equipamento   INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo_tag       TEXT NOT NULL UNIQUE,
    nome_equipamento TEXT NOT NULL,
    fabricante       TEXT NOT NULL,
    modelo           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS medicao (
    id_medicao       INTEGER PRIMARY KEY AUTOINCREMENT,
    id_equipamento   INTEGER NOT NULL,
    id_tecnico       INTEGER NOT NULL,
    parametro_medido TEXT NOT NULL,
    valor_nominal    REAL NOT NULL,
    tolerancia_min   REAL NOT NULL,
    tolerancia_max   REAL NOT NULL,
    valor_obtido     REAL NOT NULL,
    status_resultado TEXT NOT NULL CHECK (status_resultado IN ('APROVADO', 'REPROVADO')),
    data_medicao     DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (id_equipamento) REFERENCES equipamento (id_equipamento)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (id_tecnico) REFERENCES tecnico (id_tecnico)
        ON DELETE RESTRICT ON UPDATE CASCADE
);
"""

ESQUEMA_AV4 = """
CREATE TABLE IF NOT EXISTS padrao (
    id_padrao           INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo              TEXT NOT NULL,
    descricao           TEXT NOT NULL,
    fabricante          TEXT,
    certificado         TEXT NOT NULL,
    data_calibracao     TEXT NOT NULL,
    proxima_calibracao  TEXT NOT NULL,
    UNIQUE (codigo, certificado)
);

CREATE TABLE IF NOT EXISTS certificado (
    id_certificado      INTEGER PRIMARY KEY AUTOINCREMENT,
    numero              TEXT NOT NULL UNIQUE,
    data_calibracao     TEXT NOT NULL,
    proxima_calibracao  TEXT,
    solicitante         TEXT NOT NULL,
    temperatura_c       REAL,
    id_equipamento      INTEGER NOT NULL,
    id_tecnico          INTEGER NOT NULL,
    id_padrao           INTEGER NOT NULL,
    procedimento        TEXT NOT NULL,
    signatario          TEXT NOT NULL,
    signatario_cargo    TEXT,
    observacoes         TEXT,
    incerteza_mm        REAL NOT NULL,
    fator_k             REAL NOT NULL,
    graus_liberdade     REAL NOT NULL,
    resultado           TEXT NOT NULL CHECK (resultado IN ('APROVADO', 'REPROVADO')),
    hash_origem         TEXT NOT NULL,
    arquivo_origem      TEXT,
    textos_json         TEXT,
    logo                BLOB,
    emitido_em          DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (id_equipamento) REFERENCES equipamento (id_equipamento) ON DELETE RESTRICT,
    FOREIGN KEY (id_tecnico)     REFERENCES tecnico (id_tecnico)         ON DELETE RESTRICT,
    FOREIGN KEY (id_padrao)      REFERENCES padrao (id_padrao)           ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS importacao_log (
    id_importacao  INTEGER PRIMARY KEY AUTOINCREMENT,
    arquivo        TEXT NOT NULL,
    sha256         TEXT,
    data_hora      DATETIME DEFAULT CURRENT_TIMESTAMP,
    situacao       TEXT NOT NULL CHECK (situacao IN ('ACEITA', 'REJEITADA', 'BLOQUEADA')),
    detalhes       TEXT,
    id_certificado INTEGER,
    FOREIGN KEY (id_certificado) REFERENCES certificado (id_certificado) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS ocorrencia_saneamento (
    id_ocorrencia INTEGER PRIMARY KEY AUTOINCREMENT,
    id_importacao INTEGER NOT NULL,
    regra         TEXT NOT NULL,
    campo         TEXT NOT NULL,
    original      TEXT,
    tratado       TEXT,
    detalhe       TEXT,
    FOREIGN KEY (id_importacao) REFERENCES importacao_log (id_importacao) ON DELETE CASCADE
);
"""

COLUNAS_NOVAS = {
    "tecnico": [("matricula_chave", "TEXT")],
    "equipamento": [("codigo_sistema", "TEXT"), ("numero_serie", "TEXT")],
    "medicao": [
        ("medida_1", "REAL"), ("medida_2", "REAL"), ("desvio_padrao", "REAL"), ("erro", "REAL"),
        ("id_certificado", "INTEGER REFERENCES certificado (id_certificado)"),
    ],
}


class ErroPersistencia(Exception):
    """Falha de regra de negócio ao gravar (duplicidade, conflito de cadastro, importação bloqueada)."""


class CertificadoDuplicado(ErroPersistencia):
    def __init__(self, numero: str, mesmo_arquivo: bool):
        self.numero = numero
        self.mesmo_arquivo = mesmo_arquivo
        origem = "o mesmo arquivo já foi importado" if mesmo_arquivo else "o número já existe para outro arquivo"
        super().__init__(f"RN01: o certificado {numero} já está no banco ({origem}).")


def conectar(caminho: str | Path) -> sqlite3.Connection:
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(str(caminho))
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    preparar(conexao)
    return conexao


def preparar(conexao: sqlite3.Connection) -> None:
    """Cria o que faltar, sem apagar nem alterar dados existentes."""
    conexao.executescript(ESQUEMA_BASE)
    conexao.executescript(ESQUEMA_AV4)
    for tabela, colunas in COLUNAS_NOVAS.items():
        existentes = {linha[1] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}
        for nome, tipo in colunas:
            if nome not in existentes:
                conexao.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")
    conexao.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_tecnico_matricula_chave ON tecnico (matricula_chave)")
    conexao.execute("CREATE INDEX IF NOT EXISTS ix_medicao_certificado ON medicao (id_certificado)")
    conexao.commit()


def _texto(valor) -> str | None:
    if valor is None:
        return None
    return valor.isoformat() if isinstance(valor, (date, datetime)) else str(valor)


def _gravar_log(conexao, imp: ImportacaoCalibracao, situacao: str, detalhes: str, id_certificado: int | None = None) -> int:
    cur = conexao.execute(
        "INSERT INTO importacao_log (arquivo, sha256, situacao, detalhes, id_certificado) VALUES (?, ?, ?, ?, ?)",
        (imp.arquivo, imp.sha256 or None, situacao, detalhes, id_certificado),
    )
    id_importacao = cur.lastrowid
    conexao.executemany(
        "INSERT INTO ocorrencia_saneamento (id_importacao, regra, campo, original, tratado, detalhe) VALUES (?, ?, ?, ?, ?, ?)",
        [(id_importacao, o.regra, o.campo, _texto(o.original), _texto(o.tratado), o.detalhe) for o in imp.ocorrencias],
    )
    return id_importacao


def registrar_recusa(conexao: sqlite3.Connection, imp: ImportacaoCalibracao) -> None:
    """CC08: guarda no histórico as importações bloqueadas ou rejeitadas."""
    problemas = list(imp.bloqueios) + [f"{r.regra} ({r.campo}): {r.motivo}" for r in imp.rejeicoes]
    situacao = "BLOQUEADA" if imp.bloqueios else "REJEITADA"
    with conexao:
        _gravar_log(conexao, imp, situacao, " | ".join(problemas) or "sem detalhes")


def _id_tecnico(conexao, imp: ImportacaoCalibracao) -> int:
    chave = imp.tecnico_matricula_chave
    linha = conexao.execute("SELECT id_tecnico, nome_tecnico FROM tecnico WHERE matricula_chave = ? OR matricula = ?",
                            (chave, imp.tecnico_matricula)).fetchone()
    if linha:
        if chave_busca(linha["nome_tecnico"]) != chave_busca(imp.tecnico_nome):
            raise ErroPersistencia(
                f"CC04: a matrícula {imp.tecnico_matricula} já está cadastrada para '{linha['nome_tecnico']}', "
                f"mas a planilha informa '{imp.tecnico_nome}'.")
        return linha["id_tecnico"]
    # A planilha não traz e-mail: usa o código controlado da AV 1 (RH10) até o cadastro ser completado.
    cur = conexao.execute(
        "INSERT INTO tecnico (nome_tecnico, matricula, email, setor, matricula_chave) VALUES (?, ?, ?, ?, ?)",
        (imp.tecnico_nome, imp.tecnico_matricula, NAO_CONSTA, imp.tecnico_setor or NAO_CONSTA, chave))
    return cur.lastrowid


def _id_equipamento(conexao, imp: ImportacaoCalibracao) -> int:
    linha = conexao.execute("SELECT id_equipamento FROM equipamento WHERE codigo_tag = ?", (imp.equipamento_tag,)).fetchone()
    if linha:
        conexao.execute(
            "UPDATE equipamento SET codigo_sistema = COALESCE(codigo_sistema, ?), numero_serie = COALESCE(numero_serie, ?) "
            "WHERE id_equipamento = ?", (imp.equipamento_codigo_sistema, imp.equipamento_serie, linha["id_equipamento"]))
        return linha["id_equipamento"]
    cur = conexao.execute(
        "INSERT INTO equipamento (codigo_tag, nome_equipamento, fabricante, modelo, codigo_sistema, numero_serie) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (imp.equipamento_tag, imp.equipamento_nome, imp.equipamento_fabricante or NAO_CONSTA,
         imp.equipamento_modelo or NAO_CONSTA, imp.equipamento_codigo_sistema, imp.equipamento_serie))
    return cur.lastrowid


def _id_padrao(conexao, imp: ImportacaoCalibracao) -> int:
    linha = conexao.execute("SELECT id_padrao FROM padrao WHERE codigo = ? AND certificado = ?",
                            (imp.padrao_codigo, imp.padrao_certificado)).fetchone()
    if linha:
        return linha["id_padrao"]
    cur = conexao.execute(
        "INSERT INTO padrao (codigo, descricao, fabricante, certificado, data_calibracao, proxima_calibracao) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (imp.padrao_codigo, imp.padrao_descricao, imp.padrao_fabricante, imp.padrao_certificado,
         imp.padrao_data_calibracao.isoformat(), imp.padrao_proxima_calibracao.isoformat()))
    return cur.lastrowid


def gravar_importacao(conexao: sqlite3.Connection, imp: ImportacaoCalibracao) -> int:
    """Grava a calibração (técnico, equipamento, padrão, certificado e medições) e devolve o id do certificado."""
    if not imp.pode_emitir:
        raise ErroPersistencia("A importação tem bloqueios ou rejeições e não pode ser gravada.")
    existente = conexao.execute("SELECT hash_origem FROM certificado WHERE numero = ?", (imp.numero_certificado,)).fetchone()
    if existente:
        raise CertificadoDuplicado(imp.numero_certificado, existente["hash_origem"] == imp.sha256)
    try:
        with conexao:
            id_tecnico = _id_tecnico(conexao, imp)
            id_equipamento = _id_equipamento(conexao, imp)
            id_padrao = _id_padrao(conexao, imp)
            procedimento = f"{imp.procedimento_nome} - {imp.procedimento_codigo} (revisão {imp.procedimento_revisao})"
            cur = conexao.execute(
                "INSERT INTO certificado (numero, data_calibracao, proxima_calibracao, solicitante, temperatura_c, "
                "id_equipamento, id_tecnico, id_padrao, procedimento, signatario, signatario_cargo, observacoes, "
                "incerteza_mm, fator_k, graus_liberdade, resultado, hash_origem, arquivo_origem, textos_json, logo) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (imp.numero_certificado, imp.data_calibracao.isoformat(), _texto(imp.proxima_calibracao), imp.solicitante,
                 imp.temperatura_c, id_equipamento, id_tecnico, id_padrao, procedimento, imp.signatario_nome,
                 imp.signatario_cargo, imp.observacoes, imp.incerteza_mm, imp.orcamento.k,
                 imp.orcamento.veff if imp.orcamento.veff != float("inf") else 1e9, imp.resultado, imp.sha256,
                 imp.arquivo, json.dumps(imp.textos, ensure_ascii=False), imp.logo))
            id_certificado = cur.lastrowid
            for a in imp.avaliacoes:
                p = a.parametro
                conexao.execute(
                    "INSERT INTO medicao (id_equipamento, id_tecnico, parametro_medido, valor_nominal, tolerancia_min, "
                    "tolerancia_max, valor_obtido, status_resultado, data_medicao, medida_1, medida_2, desvio_padrao, "
                    "erro, id_certificado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (id_equipamento, id_tecnico, p.nome, p.nominal, p.limite_inferior, p.limite_superior, p.media,
                     a.status, imp.data_calibracao.isoformat(), p.medida1, p.medida2, p.desvio_padrao, p.erro, id_certificado))
            _gravar_log(conexao, imp, "ACEITA", f"{len(imp.avaliacoes)} parâmetros; resultado {imp.resultado}", id_certificado)
    except sqlite3.IntegrityError as erro:
        raise ErroPersistencia(f"O banco recusou o registro: {erro}") from erro
    return id_certificado


# --- consultas relacionais (JOIN) -------------------------------------------------------------
def listar_certificados(conexao: sqlite3.Connection) -> list[sqlite3.Row]:
    return conexao.execute(
        "SELECT c.id_certificado, c.numero, c.data_calibracao, c.resultado, e.codigo_tag, e.nome_equipamento, "
        "t.nome_tecnico, c.solicitante "
        "FROM certificado c "
        "JOIN equipamento e ON e.id_equipamento = c.id_equipamento "
        "JOIN tecnico t ON t.id_tecnico = c.id_tecnico "
        "ORDER BY c.id_certificado DESC").fetchall()


@dataclass
class CertificadoConsolidado:
    cabecalho: sqlite3.Row
    medicoes: list[sqlite3.Row]
    textos: dict[str, str]

    @property
    def aprovados(self) -> int:
        return sum(1 for m in self.medicoes if m["status_resultado"] == APROVADO)

    @property
    def reprovados(self) -> int:
        return sum(1 for m in self.medicoes if m["status_resultado"] == REPROVADO)


def consultar_certificado(conexao: sqlite3.Connection, id_certificado: int) -> CertificadoConsolidado:
    """Junta certificado, equipamento, técnico, padrão e medições (motor de emissão)."""
    cab = conexao.execute(
        "SELECT c.*, e.codigo_tag, e.nome_equipamento, e.fabricante AS equipamento_fabricante, "
        "e.modelo AS equipamento_modelo, t.nome_tecnico, t.matricula, "
        "p.codigo AS padrao_codigo, p.descricao AS padrao_descricao, p.fabricante AS padrao_fabricante, "
        "p.certificado AS padrao_certificado, p.data_calibracao AS padrao_data_calibracao, "
        "p.proxima_calibracao AS padrao_proxima_calibracao "
        "FROM certificado c "
        "JOIN equipamento e ON e.id_equipamento = c.id_equipamento "
        "JOIN tecnico t ON t.id_tecnico = c.id_tecnico "
        "JOIN padrao p ON p.id_padrao = c.id_padrao "
        "WHERE c.id_certificado = ?", (id_certificado,)).fetchone()
    if cab is None:
        raise ErroPersistencia(f"Certificado {id_certificado} não encontrado.")
    medicoes = conexao.execute(
        "SELECT m.*, e.codigo_tag, t.nome_tecnico FROM medicao m "
        "JOIN equipamento e ON e.id_equipamento = m.id_equipamento "
        "JOIN tecnico t ON t.id_tecnico = m.id_tecnico "
        "WHERE m.id_certificado = ? ORDER BY m.id_medicao", (id_certificado,)).fetchall()
    textos = json.loads(cab["textos_json"]) if cab["textos_json"] else {}
    return CertificadoConsolidado(cab, medicoes, textos)


def historico_importacoes(conexao: sqlite3.Connection) -> list[sqlite3.Row]:
    return conexao.execute(
        "SELECT id_importacao, arquivo, data_hora, situacao, detalhes, id_certificado "
        "FROM importacao_log ORDER BY id_importacao DESC").fetchall()


def ocorrencias_do_certificado(conexao: sqlite3.Connection, id_certificado: int) -> list[sqlite3.Row]:
    """Log de saneamento (CC08) gravado na importação que gerou o certificado: valor original e tratado."""
    return conexao.execute(
        "SELECT o.regra, o.campo, o.original, o.tratado, o.detalhe "
        "FROM ocorrencia_saneamento o JOIN importacao_log l ON l.id_importacao = o.id_importacao "
        "WHERE l.id_certificado = ? ORDER BY o.id_ocorrencia", (id_certificado,)).fetchall()
