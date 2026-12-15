# Remove a tarefa diaria do Radar de Vagas do Agendador de Tarefas.
# Apaga apenas o agendamento: o projeto, o historico e os relatorios ficam.

param([string]$NomeTarefa = "Radar de Vagas")

$tarefa = Get-ScheduledTask -TaskName $NomeTarefa -ErrorAction SilentlyContinue
if (-not $tarefa) {
    Write-Host "Nenhuma tarefa chamada '$NomeTarefa' foi encontrada."
    exit 0
}

Unregister-ScheduledTask -TaskName $NomeTarefa -Confirm:$false
Write-Host "Tarefa '$NomeTarefa' removida. O radar nao roda mais sozinho." -ForegroundColor Green
Write-Host "Para rodar na mao quando quiser: .\rodar.ps1"
