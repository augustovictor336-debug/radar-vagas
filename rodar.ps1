# Executa o Radar de Vagas uma vez.
# E este o script que o Agendador de Tarefas do Windows chama todos os dias.
# Funciona de qualquer pasta: o caminho e resolvido a partir do proprio script.

$ErrorActionPreference = "Stop"
$ProjetoRaiz = $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

Set-Location $ProjetoRaiz

# Procura o Python: primeiro no PATH, depois nos caminhos de instalacao comuns.
$python = $null
foreach ($candidato in @("python", "python3", "py")) {
    $cmd = Get-Command $candidato -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source; break }
}
if (-not $python) {
    foreach ($caminho in @(
        "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "C:\Python314\python.exe",
        "C:\Python313\python.exe",
        "C:\Python312\python.exe")) {
        if (Test-Path $caminho) { $python = $caminho; break }
    }
}
if (-not $python) {
    Write-Error "Python nao encontrado. Instale em https://python.org e marque 'Add to PATH'."
    exit 1
}

& $python "$ProjetoRaiz\radar.py" @args
exit $LASTEXITCODE
