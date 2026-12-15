# Cria a tarefa diaria do Radar de Vagas no Agendador de Tarefas do Windows.
#
# Rode este script UMA VEZ, de dentro da pasta onde o projeto vai ficar em
# definitivo: a tarefa guarda o caminho atual. Se mover a pasta depois, rode de
# novo (o script substitui a tarefa existente).
#
#   .\instalar-agendamento.ps1                 -> todos os dias as 07:30
#   .\instalar-agendamento.ps1 -Hora "06:00"   -> outro horario
#   .\instalar-agendamento.ps1 -DuasVezes      -> manha e fim da tarde
#
# Nao precisa de permissao de administrador: a tarefa roda na sua conta.

param(
    [string]$Hora = "07:30",
    [switch]$DuasVezes,
    [string]$HoraTarde = "18:00",
    [string]$NomeTarefa = "Radar de Vagas"
)

$ErrorActionPreference = "Stop"
$ProjetoRaiz = $PSScriptRoot
$ScriptRodar = Join-Path $ProjetoRaiz "rodar.ps1"

if (-not (Test-Path $ScriptRodar)) {
    Write-Error "rodar.ps1 nao encontrado em $ProjetoRaiz"
    exit 1
}

Write-Host "Projeto  : $ProjetoRaiz"
Write-Host "Tarefa   : $NomeTarefa"

# Aviso sobre o limite de caminho do Windows (260 caracteres).
if ($ProjetoRaiz.Length -gt 150) {
    Write-Warning ("O caminho do projeto tem {0} caracteres. As pastas de " +
        "candidatura vao sair com nome curto. Mover o projeto para algo como " +
        "C:\radar-vagas deixa tudo mais legivel." -f $ProjetoRaiz.Length)
}

$acao = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$ScriptRodar`"" `
    -WorkingDirectory $ProjetoRaiz

$gatilhos = @(New-ScheduledTaskTrigger -Daily -At $Hora)
if ($DuasVezes) {
    $gatilhos += New-ScheduledTaskTrigger -Daily -At $HoraTarde
}

# StartWhenAvailable: se o PC estava desligado no horario, roda ao ligar.
# RunOnlyIfNetworkAvailable: sem internet nao adianta tentar.
$config = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable `
    -DontStopIfGoingOnBatteries `
    -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

try {
    Register-ScheduledTask `
        -TaskName $NomeTarefa `
        -Action $acao `
        -Trigger $gatilhos `
        -Settings $config `
        -Principal $principal `
        -Description "Busca diaria de vagas compativeis com o curriculo e gera o relatorio." `
        -Force | Out-Null
} catch {
    Write-Error "Nao foi possivel criar a tarefa: $_"
    exit 1
}

Write-Host ""
Write-Host "Tarefa criada." -ForegroundColor Green
Write-Host "Horario  : todos os dias as $Hora$(if ($DuasVezes) { " e as $HoraTarde" })"
Write-Host ""
Write-Host "Conferir  : Get-ScheduledTask -TaskName '$NomeTarefa'"
Write-Host "Rodar agora: Start-ScheduledTask -TaskName '$NomeTarefa'"
Write-Host "Remover   : .\remover-agendamento.ps1"
Write-Host ""
Write-Host "O relatorio de cada dia fica em: $ProjetoRaiz\relatorios\ultimo.html"
