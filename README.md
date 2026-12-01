# Emissão Automatizada de Certificados de Calibração: Projeto Aplicado I, Schulz S.A.

Sistema em Python que substitui o controle manual de calibrações em planilhas do setor de Metrologia. O programa lê a Planilha do Software preenchida na calibração, higieniza os dados, calcula a incerteza de medição, avalia cada parâmetro (APROVADO / REPROVADO), grava tudo em um banco SQLite e emite o certificado de calibração em PDF.

**Grupo 25:** Cristiane Nicolei | Priscilla Roncatto  
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina  
**Empresa parceira:** Schulz S.A.

## Entregas

| Entrega | Tema | Arquivos |
|---|---|---|
| AV 01 | Diagnóstico, requisitos, regras de negócio e plano de higienização (RH01 a RH60) | `docs/AV01/` |
| AV 02 | Modelagem e banco de dados relacional SQLite | `01_estrutura.md`, `02_dicionario.md`, `03_banco.sql`, `executar_banco.py`, `gerar_dicionario_md.py` |
| AV 03 | MVP parte 1: classes POO, persistência e validação de tolerância | `04_classes.py`, `05_main.py`, `06_mvp_parte1.md`, `docs/AV03/` |
| AV 04 | MVP final: ETL, gerador de certificados e executável | `07_gerador_certificado.py`, `schulz/`, `tests/`, `build.ps1`, `08_mvp_final_manual.md`, `demo/`, `ferramentas/`, `docs/AV04/` |

## Estrutura da AV 04

| Arquivo | Função |
|---|---|
| `07_gerador_certificado.py` | Ponto de entrada: tela (tkinter) e linha de comando |
| `schulz/leitor_xlsx.py` | Leitura de arquivos .xlsx sem bibliotecas externas |
| `schulz/saneamento.py` | Regras de higienização RH01 a RH60 e controles CC01 a CC08 |
| `schulz/planilha_software.py` | Leitura da Planilha do Software e validações (RN01, RN03, RH23...) |
| `schulz/incerteza.py` | Orçamento de incerteza, graus de liberdade efetivos e fator k |
| `schulz/calibracao.py` | Média, desvio padrão, erro e regra APROVADO / REPROVADO |
| `schulz/persistencia.py` | Extensão do banco da AV 03, gravação em transação e consultas com JOIN |
| `schulz/relatorio.py` | Tabela de resultados exibida ao usuário |
| `schulz/certificado_pdf.py` | Certificado em PDF no layout do modelo da empresa |
| `tests/` | Testes automatizados (unittest), apenas com dados fictícios |
| `build.ps1` | Roda os testes e gera o `Schulz_Calibracao.exe` |
| `demo/` | Planilhas do Software 100% fictícias para testar o programa (APROVADO, REPROVADO, recusas) |
| `ferramentas/gerar_planilhas_demo.py` | Gera cenários de demonstração a partir da planilha real, trocando os dados pessoais por fictícios (uso interno) |
| `08_mvp_final_manual.md` | Documentação final e manual do usuário (versão em PDF em `docs/AV04/`) |

## Fluxo

```mermaid
flowchart LR
    A[Planilha .xlsx] --> B[Validação e saneamento]
    B -->|bloqueio| X[Recusada e registrada no histórico]
    B --> C[Cálculos e avaliação]
    C --> D[(SQLite)]
    D -->|JOIN| E[Certificado PDF + APROVADO/REPROVADO]
```

## Como usar

**Pelo executável (técnico de metrologia):** abrir `Schulz_Calibracao.exe`, clicar em **Procurar...**, escolher a planilha e clicar em **Importar e emitir certificado**. O banco `schulz_calibracao.db` e a pasta `certificados_emitidos` são criados ao lado do executável. O passo a passo ilustrado está no `08_mvp_final_manual.md`.

**Pelo Python:**

```bash
pip install reportlab
python 07_gerador_certificado.py                 # abre a tela
python 07_gerador_certificado.py planilha.xlsx   # importa e emite pelo terminal
python 07_gerador_certificado.py --historico     # importações aceitas e recusadas
```

**Demonstração da AV 03:** `python 05_main.py`.

## Testes

```bash
python -m unittest discover -s tests -t .
```

Os testes usam dados fictícios. Os testes com a planilha real da empresa só rodam quando a variável de ambiente `SCHULZ_PLANILHA_EXEMPLO` aponta para o arquivo; sem ela, são ignorados. Os testes do PDF exigem a biblioteca `reportlab`.

## Gerar o executável

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Requer o gerenciador [uv](https://docs.astral.sh/uv/). O script só gera o `dist\Schulz_Calibracao.exe` se todos os testes passarem.

## Regra de aprovação

Cada parâmetro é APROVADO quando a média das duas medições, somada e subtraída da incerteza expandida U, permanece entre os limites nominal + Tol− e nominal + Tol+. Características geométricas (posição, planicidade) têm apenas limite superior. O certificado é REPROVADO se qualquer parâmetro estiver fora.

## Dados e privacidade

- As planilhas e o modelo de certificado da Schulz S.A. **não** estão no repositório. Os testes e as demonstrações usam somente dados fictícios.
- Os arquivos gerados (`.db`, `.exe`, PDFs emitidos) não são versionados (ver `.gitignore`).
- O DELETE não foi implementado de forma intencional: o banco usa `ON DELETE RESTRICT` para preservar o histórico das calibrações.
