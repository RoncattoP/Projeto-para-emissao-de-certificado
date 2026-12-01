# Documentação Técnica Final e Manual do Usuário

**Unidade Curricular:** Projeto Aplicado I  
**Entrega:** AV 04: MVP final integrado (Documentação Técnica Final e Manual do Usuário)  
**Empresa Parceira:** Schulz S.A.  
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina  
**Grupo 25:** Cristiane Nicolei | Priscilla Roncatto  
**Repositório:** https://github.com/RoncattoP/Projeto-para-emissao-de-certificado  
**Data:** Novembro de 2026  

## 1. Visão geral

O MVP final integra, em um único programa, o processo de ETL definido na AV 01, o banco relacional da AV 03 e a emissão do certificado de calibração em PDF. A partir da Planilha do Software preenchida na calibração, o sistema lê e higieniza os dados, calcula a incerteza expandida, avalia cada parâmetro contra a tolerância, grava tudo no SQLite e emite o certificado no layout do modelo da empresa.

Arquivos principais:

| Arquivo | Função |
|---|---|
| 07_gerador_certificado.py | Ponto de entrada: tela (tkinter) e linha de comando |
| schulz/leitor_xlsx.py | Leitor de .xlsx sem dependências externas (formato Strict e Transitional) |
| schulz/saneamento.py | Regras de higienização RH01 a RH60 e controles CC |
| schulz/planilha_software.py | Leitura da Planilha do Software e montagem da importação |
| schulz/incerteza.py | Orçamento de incerteza, graus de liberdade efetivos e fator k |
| schulz/calibracao.py | Média, desvio padrão, erro e avaliação APROVADO/REPROVADO |
| schulz/persistencia.py | Extensão do banco, gravação em transação e consultas com JOIN |
| schulz/relatorio.py | Tabela de resultados e conclusão |
| schulz/certificado_pdf.py | Certificado em PDF (biblioteca reportlab) |
| build.ps1 | Script de geração do executável Schulz_Calibracao.exe |
| tests/ | Testes automatizados (unittest) |
| demo/ | Planilhas do Software 100% fictícias, usadas nos prints do manual e nos testes de execução |
| ferramentas/gerar_planilhas_demo.py | Gera cenários de demonstração a partir da planilha real (uso interno, não versionados) |

## 2. Arquitetura e fluxo ponta a ponta

A Figura 1 apresenta o fluxo completo, da planilha de entrada ao resultado exibido ao técnico.

![Figura 1: fluxo ponta a ponta do MVP, da planilha ao certificado](docs/AV04/imagens/figura_01.png)

*Figura 1: fluxo ponta a ponta do MVP, da planilha ao certificado*

Decisões de projeto:

- A Planilha do Software é a fonte primária. Os arquivos .xlsx da empresa usam o formato OOXML Strict, que bibliotecas comuns não abrem; por isso foi escrito um leitor próprio com a biblioteca padrão do Python (zipfile e ElementTree).
- O banco da AV 03 foi preservado. A extensão acrescenta colunas e tabelas de forma idempotente (ALTER TABLE ADD COLUMN e CREATE TABLE IF NOT EXISTS), sem apagar dados.
- Toda gravação ocorre em uma única transação: se qualquer etapa falhar, nada é gravado.
- O PDF é gerado exclusivamente a partir da consulta ao banco (JOIN entre certificado, equipamento, técnico, padrão e medições), o que garante que o documento emitido corresponde ao que está armazenado.

### 2.1 Regra de aprovação

Para cada parâmetro, a média das duas medições é comparada aos limites de tolerância. O parâmetro é APROVADO quando a média somada e subtraída da incerteza expandida (U) permanece dentro dos limites. Os limites são calculados como nominal + Tol+ e nominal + Tol−, sendo Tol− um valor menor ou igual a zero. Características geométricas (nominal 0 e Tol− 0), como posição e planicidade, possuem apenas limite superior. O certificado é REPROVADO se qualquer parâmetro estiver fora.

A incerteza é obtida pelo orçamento da planilha: ui = valor/divisor × ci; uc = raiz da soma dos quadrados de ui; graus de liberdade efetivos pela fórmula de Welch-Satterthwaite; fator k pela tabela t de Student; U = k × uc. O valor impresso é U em mm, arredondado a três casas.

## 3. Guia de construção (build)

Requisitos: Windows 10 ou 11 e o gerenciador uv (https://docs.astral.sh/uv/). O uv obtém Python, PyInstaller e reportlab automaticamente.

- Abrir o PowerShell na pasta do projeto.
- Executar:

```
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

O script executa os testes automatizados e só prossegue se todos passarem. Em seguida, empacota o programa em arquivo único (PyInstaller, modo janela) e exibe o caminho, o tamanho e o hash SHA-256 de `dist\Schulz_Calibracao.exe`. O registro completo fica em `build_log.txt`.

Evidência do build entregue (30/11/2026): 83 testes executados sem falhas, executável Schulz_Calibracao.exe com 23,0 MB. O hash SHA-256 está no arquivo SHA256_Schulz_Calibracao.txt, ao lado do executável no pacote da entrega, e o registro do PyInstaller em resultados_dos_testes\build_log.txt.

O executável não precisa de Python instalado. Ao ser executado, cria ao lado dele o banco schulz_calibracao.db e a pasta certificados_emitidos.

Observação: executáveis gerados por PyInstaller podem ser sinalizados por alguns antivírus (falso positivo). Nesse caso, confirmar o hash SHA-256 informado na entrega e liberar o arquivo.

## 4. Manual do usuário

Os prints desta seção foram feitos com as planilhas fictícias da pasta demo/ do repositório, para não expor dados nem o modelo de certificado da Schulz S.A. no repositório público. Com a Planilha do Software real, a tela e o certificado são os mesmos, com os dados da empresa.

### 4.1 Emitir um certificado pela tela

**Passo 1.** Dar duplo clique em Schulz_Calibracao.exe. A tela abre vazia, com a instrução de uso.

![Figura 2: tela inicial do programa](docs/AV04/imagens/figura_02.png)

*Figura 2: tela inicial do programa*

**Passo 2.** Clicar em Procurar... e escolher a Planilha do Software (.xlsx) preenchida na calibração. O caminho aparece no campo "Planilha do Software".

**Passo 3.** Clicar em Importar e emitir certificado. O programa lê a planilha, aplica o saneamento, calcula a incerteza, avalia cada parâmetro, grava tudo no SQLite e emite o PDF.

**Passo 4.** Ler a área de resultado. A primeira linha mostra a situação da importação:

- **SITUAÇÃO: EMITIDO:** dados gravados e PDF criado. A tabela mostra, por parâmetro, o valor nominal, o valor obtido (média das duas medições), o erro, os limites e o resultado. A linha RESULTADO GERAL informa se a calibração foi APROVADA ou REPROVADA.

![Figura 3: certificado emitido: todos os parâmetros dentro da tolerância, resultado APROVADO](docs/AV04/imagens/figura_03.png)

*Figura 3: certificado emitido: todos os parâmetros dentro da tolerância, resultado APROVADO*

![Figura 4: certificado emitido: duas posições acima do limite de 0,050 mm, resultado REPROVADO](docs/AV04/imagens/figura_04.png)

*Figura 4: certificado emitido: duas posições acima do limite de 0,050 mm, resultado REPROVADO*

- **SITUAÇÃO: RECUSADO:** nada foi gravado como certificado e a tentativa fica registrada no histórico. A lista abaixo da situação indica o motivo. Corrigir a planilha e repetir a importação.

![Figura 5: recusado: padrão de medição com calibração vencida na data da calibração (RN03)](docs/AV04/imagens/figura_05.png)

*Figura 5: recusado: padrão de medição com calibração vencida na data da calibração (RN03)*

![Figura 6: recusado: planilha sem signatário autorizado (RH23)](docs/AV04/imagens/figura_06.png)

*Figura 6: recusado: planilha sem signatário autorizado (RH23)*

![Figura 7: recusado: arquivo que não é uma planilha válida (CC01)](docs/AV04/imagens/figura_07.png)

*Figura 7: recusado: arquivo que não é uma planilha válida (CC01)*

- **SITUAÇÃO: DUPLICADO:** o certificado já está no banco (RN01). Nada foi gravado.

![Figura 8: duplicado: a mesma planilha importada pela segunda vez](docs/AV04/imagens/figura_08.png)

*Figura 8: duplicado: a mesma planilha importada pela segunda vez*

**Passo 5.** Clicar em Abrir PDF para ver o certificado. O arquivo fica em certificados_emitidos\certificado_NNNNN-AAAA.pdf, ao lado do executável (ver seção 4.3).

**Passo 6.** O botão Histórico lista os certificados gravados, com o resultado de cada um, e todas as importações: aceitas e bloqueadas.

![Figura 9: histórico de certificados e importações](docs/AV04/imagens/figura_09.png)

*Figura 9: histórico de certificados e importações*

### 4.1.1 Conferir o saneamento

Quando a planilha chega com dados inconsistentes (espaços extras, aspas, "N/A", "não consta", vírgula decimal, número digitado como texto), o programa corrige o que as regras da AV 01 permitem e emite o certificado normalmente. Cada correção é gravada na tabela ocorrencia_saneamento do SQLite e aparece no fim da área de resultado, com o valor original e o valor tratado. Para ver a tabela, rolar a área de resultado para baixo.

![Figura 10: saneamento: planilha com dados inconsistentes, emitida com 14 correções](docs/AV04/imagens/figura_10.png)

*Figura 10: saneamento: planilha com dados inconsistentes, emitida com 14 correções*

![Figura 11: tabela "antes e depois" do saneamento](docs/AV04/imagens/figura_11.png)

*Figura 11: tabela "antes e depois" do saneamento*

### 4.1.2 Executável em uma pasta nova

O executável pode ser copiado para qualquer pasta. Na primeira importação, ele cria o banco e a pasta dos PDFs ao lado dele. O print abaixo foi feito com o Schulz_Calibracao.exe copiado para uma pasta vazia (C:\Schulz_Demo\Schulz_Calibracao). Ele não depende de Python instalado: o interpretador e as bibliotecas estão dentro do próprio arquivo.

![Figura 12: executável rodando em uma pasta vazia](docs/AV04/imagens/figura_12.png)

*Figura 12: executável rodando em uma pasta vazia*

### 4.2 Uso pelo terminal (opcional)

```
python 07_gerador_certificado.py planilha.xlsx
python 07_gerador_certificado.py --listar
python 07_gerador_certificado.py --historico
```

Opções: `--banco` e `--saida` escolhem o arquivo do banco e a pasta dos PDFs; `--sem-pdf` apenas grava no banco.

### 4.3 Estrutura do certificado emitido

A página 1 reproduz o modelo da empresa: cabeçalho com logotipo, dados do solicitante, equipamento, procedimento, padrão utilizado, condições ambientais, tabela de resultados com a incerteza expandida, assinatura do signatário, notas (com o fator k e os graus de liberdade efetivos calculados) e rodapé com numeração de folhas. A página seguinte, "Anexo ao certificado", não faz parte do modelo da empresa: apresenta a regra de avaliação, o status de cada parâmetro e o resultado geral.

Exemplo emitido com a planilha fictícia FICT_03_reprovado.xlsx. A planilha fictícia não tem logotipo nem os textos da empresa, por isso o cabeçalho e o rodapé aparecem sem eles.

![Figura 13: página 1 do certificado: dados, resultados e incerteza](docs/AV04/imagens/figura_13.png)

*Figura 13: página 1 do certificado: dados, resultados e incerteza*

![Figura 14: página 2 do certificado: anexo com a avaliação APROVADO/REPROVADO por parâmetro](docs/AV04/imagens/figura_14.png)

*Figura 14: página 2 do certificado: anexo com a avaliação APROVADO/REPROVADO por parâmetro*

## 5. Plano de testes

O plano tem duas partes: testes automatizados (5.1), que conferem cada regra isoladamente, e testes de execução (5.2), que rodam o programa completo com planilhas e guardam os resultados emitidos.

### 5.1 Testes automatizados

Os testes são automatizados (`python -m unittest discover -s tests -t .`) e executados também a cada build. A suíte possui 83 testes. Os 10 testes que usam a planilha real dependem da variável de ambiente SCHULZ_PLANILHA_EXEMPLO e são ignorados quando ela não está definida; os demais usam apenas dados fictícios.

| Nº | Caso | Entrada | Resultado esperado | Situação |
|---|---|---|---|---|
| T01 | Importação válida | Planilha real completa | Importação sem bloqueios; dados do certificado lidos | Aprovado |
| T02 | Conferência dos cálculos | Planilha real | Média, desvio, erro, U = 0,002 mm, k = 2,23 e veff = 12 iguais aos valores da planilha (CC05) | Aprovado |
| T03 | Resultado geral | Planilha real | 8 parâmetros APROVADOS, 6 REPROVADOS (posição); geral REPROVADO | Aprovado |
| T04 | Padrão vencido (RN03) | Planilha com validade do padrão anterior à calibração | Importação BLOQUEADA, nada gravado | Aprovado (rejeitado corretamente) |
| T05 | Sem signatário válido (RH23) | Planilha sem bloco de signatário | Importação BLOQUEADA | Aprovado (rejeitado corretamente) |
| T06 | Arquivo corrompido (CC01) | Arquivo que não é .xlsx | RECUSADO, registrado no histórico como BLOQUEADA | Aprovado (rejeitado corretamente) |
| T07 | Arquivo inexistente | Caminho inválido | Erro informado, sem exceção | Aprovado |
| T08 | Estrutura fora do esperado | .xlsx sem as abas obrigatórias | BLOQUEADA com a lista de abas ausentes | Aprovado (rejeitado corretamente) |
| T09 | Duplicidade (RN01) | Mesma planilha importada duas vezes | Segunda importação DUPLICADA, banco inalterado | Aprovado (rejeitado corretamente) |
| T10 | Número de certificado repetido em outro arquivo | Certificado com mesmo número e hash diferente | Recusado, banco inalterado | Aprovado |
| T11 | Conflito de cadastro (CC04) | Mesma matrícula com outro nome | Recusado, nada gravado | Aprovado (rejeitado corretamente) |
| T12 | Reaproveitamento de cadastros | Dois certificados do mesmo técnico, equipamento e padrão | Um registro por entidade, dois certificados | Aprovado |
| T13 | Integridade referencial | Apagar técnico com certificado | Erro de chave estrangeira | Aprovado |
| T14 | Compatibilidade com a AV 03 | Banco criado só com 03_banco.sql | Dados preservados após a extensão | Aprovado |
| T15 | Esquema base | Comparação de ESQUEMA_BASE com 03_banco.sql | Idênticos | Aprovado |
| T16 | Saneamento | Nulos, espaços, aspas, marcadores provisórios, datas, números com unidade | Conforme RH01 a RH60 | Aprovado |
| T17 | Incerteza e arredondamento | Orçamento de teste e tabela de k | Valores conforme a planilha; arredondamento meio para cima | Aprovado |
| T18 | Geração do PDF | Certificado fictício | PDF válido com 2 páginas (certificado e anexo) | Aprovado |
| T19 | Logotipo | Imagem gravada no banco | Imagem inserida no PDF | Aprovado |
| T20 | Muitos parâmetros | 35 parâmetros | PDF com 3 páginas ou mais | Aprovado |
| T21 | Executável em outra pasta | Copiar o .exe para pasta vazia e importar a planilha | Cria banco e PDF ao lado do .exe; tela abre sem erro | Aprovado (print da seção 4.1.2) |

Resultado da última execução (30/11/2026): 83 testes, sem falhas e nenhum ignorado, com a planilha real e a biblioteca reportlab disponíveis. Sem a planilha real, 73 testes rodam e 10 são ignorados; sem a biblioteca reportlab, outros 4 testes (geração do PDF) também são ignorados. A saída completa está em resultados_dos_testes\testes_automatizados.txt, no pacote da entrega.

### 5.2 Testes de execução (resultados emitidos)

O programa foi executado com dois conjuntos de planilhas, cada um em um banco novo. Para cada cenário, a saída da tela foi salva em .txt, e os PDFs emitidos ficam na pasta certificados_emitidos. Tudo isso está na pasta resultados_dos_testes do pacote da entrega.

Conjunto 1: planilhas derivadas da Planilha do Software real (geradas por ferramentas/gerar_planilhas_demo.py, com nomes de pessoas trocados por fictícios; 14 parâmetros medidos):

| Nº | Planilha | Esperado | Obtido |
|---|---|---|---|
| E01 | DEMO_01_dados_inconsistentes | Saneamento aplicado (18 ocorrências) e certificado emitido | EMITIDO, REPROVADO (as 6 posições fora, como na planilha original) |
| E02 | DEMO_02_aprovado | Todos os parâmetros dentro da tolerância | EMITIDO, APROVADO |
| E03 | DEMO_03_reprovado | Medições originais: 6 posições fora | EMITIDO, REPROVADO |
| E04 | DEMO_04_padrao_vencido | Bloqueio RN03 | RECUSADO, registrado no histórico |
| E05 | Arquivo corrompido | Bloqueio CC01 | RECUSADO, registrado no histórico |
| E06 | DEMO_02_aprovado (2ª vez) | Bloqueio RN01 | DUPLICADO, banco inalterado |

Conjunto 2: planilhas 100% fictícias (pasta demo/ do repositório; 9 parâmetros medidos). São as planilhas usadas nos prints da seção 4:

| Nº | Planilha | Esperado | Obtido |
|---|---|---|---|
| F01 | FICT_01_dados_inconsistentes | Saneamento aplicado (14 ocorrências) e certificado emitido | EMITIDO, APROVADO |
| F02 | FICT_02_aprovado | Todos os parâmetros dentro da tolerância | EMITIDO, APROVADO |
| F03 | FICT_03_reprovado | POSICAO_FURO_A e POSICAO_FURO_B acima de 0,050 mm | EMITIDO, REPROVADO (2 de 9 fora) |
| F04 | FICT_04_padrao_vencido | Bloqueio RN03 | RECUSADO |
| F05 | FICT_05_sem_signatario | Bloqueio RH23 | RECUSADO |
| F06 | FICT_06_arquivo_corrompido | Bloqueio CC01 | RECUSADO |
| F07 | FICT_02_aprovado (2ª vez) | Bloqueio RN01 | DUPLICADO |

Todos os 13 cenários terminaram com o resultado esperado.

## 6. Limitações e premissas

- A regra de aprovação (média ± U dentro da tolerância) e o uso de apenas o limite superior nas características geométricas seguem a planilha; a validação com o docente e a empresa deve ser registrada.
- A coluna de limites da planilha original usa nominal − Tol− com Tol− negativo; o sistema usa nominal + Tol−, que é o sentido correto.
- O e-mail do técnico não consta na planilha e é gravado como NAO_CONSTA.
- O status APROVADO/REPROVADO aparece no anexo do PDF e na tela, porque o modelo de certificado da empresa não possui essa coluna.
- A conferência cruzada com o Registro MMC (relatório do equipamento de medição) não foi implementada nesta versão.

## 7. Conclusões

O MVP cumpre o ciclo completo solicitado: importa a planilha da calibração, higieniza e valida os dados, calcula a incerteza, avalia a conformidade, persiste em banco relacional e emite o certificado em PDF no layout da empresa, com interface simples e executável independente. Os cálculos foram reproduzidos exatamente a partir da planilha real, e os casos de rejeição (padrão vencido, ausência de signatário, arquivo inválido, duplicidade e conflito de cadastro) são bloqueados e registrados no histórico. Na versão final, os 83 testes automatizados passaram sem nenhum ignorado, os 13 cenários de execução terminaram com o resultado esperado e o executável funcionou em uma pasta vazia, sem dependências externas. Como evolução, ficam a conferência cruzada com o Registro MMC, a emissão em lote e a integração com os sistemas da empresa.
