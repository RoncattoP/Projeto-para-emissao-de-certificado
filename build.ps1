# Gera o executável Schulz_Calibracao.exe (Windows) com PyInstaller.
# Uso, na pasta do projeto:   powershell -ExecutionPolicy Bypass -File .\build.ps1
# Requisito: uv instalado (https://docs.astral.sh/uv/). Ele baixa Python, PyInstaller e reportlab sozinho.
$ErrorActionPreference = "Continue"   # uv e PyInstaller escrevem progresso em stderr; o sucesso é checado por $LASTEXITCODE
Set-Location -LiteralPath $PSScriptRoot

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
if (-not (Test-Path $uv)) { throw "uv não encontrado. Instale em https://docs.astral.sh/uv/" }

# 1) Testes: o executável só é gerado se tudo passar.
& $uv run --no-project --with reportlab python -B -m unittest discover -s tests -t .
if ($LASTEXITCODE -ne 0) { throw "Testes falharam. Executável não gerado." }

# 2) Empacotamento (um único arquivo, sem janela de console).
$log = Join-Path $PSScriptRoot "build_log.txt"
& $uv run --no-project --with reportlab --with pyinstaller pyinstaller `
    --noconfirm --clean --onefile --windowed `
    --name Schulz_Calibracao `
    --paths . `
    --hidden-import schulz.certificado_pdf `
    --distpath dist --workpath build --specpath build `
    07_gerador_certificado.py 2>&1 | Tee-Object -FilePath $log
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou. Veja build_log.txt" }

$exe = Join-Path $PSScriptRoot "dist\Schulz_Calibracao.exe"
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash
"Executável: $exe"
"SHA-256:    $hash"
"Tamanho:    {0:N1} MB" -f ((Get-Item $exe).Length / 1MB)
