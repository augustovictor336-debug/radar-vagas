# Abre o painel do Radar de Vagas.
#
# E este o script que o atalho da area de trabalho chama. Ele resolve dois
# aborrecimentos de quem so quer ver as vagas:
#
# 1. Nao depende da pasta de onde foi chamado. O caminho sai do proprio
#    script ($PSScriptRoot), entao o atalho funciona de qualquer lugar.
# 2. Nao sobe um servidor em cima do outro. O radar.py procura a primeira
#    porta livre a partir da 8777, de modo que mandar "servir" com um painel
#    ja no ar nao da erro: da um SEGUNDO painel, na 8778, enquanto o primeiro
#    continua la. Por isso aqui a porta e testada antes - havendo painel, so
#    o navegador e aberto.
#
# Uso:
#   .\abrir-painel.ps1              abre o painel (sobe o servidor se preciso)
#   .\abrir-painel.ps1 -Testar      diz o que faria, sem abrir nada
#   .\abrir-painel.ps1 -Porta 8788  usa outra porta

param(
    [int]$Porta = 8777,
    [switch]$Testar
)

$ErrorActionPreference = "Stop"
$ProjetoRaiz = $PSScriptRoot
$Endereco = "http://127.0.0.1:$Porta/"

# Uma tentativa de conexao curta: so interessa saber se alguem atende.
function Test-PortaOcupada([int]$numero) {
    $cliente = New-Object System.Net.Sockets.TcpClient
    try {
        $atendeu = $cliente.ConnectAsync("127.0.0.1", $numero).Wait(500)
        return $atendeu
    } catch {
        return $false
    } finally {
        $cliente.Dispose()
    }
}

if (Test-PortaOcupada $Porta) {
    if ($Testar) {
        Write-Host "painel ja no ar em $Endereco - abriria o navegador"
        exit 0
    }
    Start-Process $Endereco
    exit 0
}

if ($Testar) {
    Write-Host "nada na porta $Porta - subiria o servidor pelo rodar.ps1"
    exit 0
}

# Sem painel no ar: sobe um. O radar.py abre o navegador sozinho na aba
# Vagas. Esta janela fica aberta enquanto o painel serve - fechar a janela
# e o jeito de desligar.
$Rodar = Join-Path $ProjetoRaiz "rodar.ps1"
if (-not (Test-Path $Rodar)) {
    Write-Error "rodar.ps1 nao encontrado em $ProjetoRaiz"
    exit 1
}
& $Rodar servir
exit $LASTEXITCODE
