# Radar de Vagas

Busca diária e automática de vagas compatíveis com o currículo de **Victor Augusto
Paiva de Oliveira** — Analista de TI (infraestrutura de redes, suporte técnico e GLPI).

Roda sozinho todos os dias, lê cerca de 2.000 anúncios em 10 fontes, pontua cada um
contra o seu perfil, descarta o que não serve, monta um relatório em HTML e deixa um
**pacote de candidatura pronto** (carta de apresentação escrita para aquela vaga +
respostas de formulário) para as melhores.

Prioridades configuradas: **vagas remotas**, **Portugal** e a **região de Betim,
Contagem e Belo Horizonte**.

---

## Começando

Só precisa de Python 3.9 ou mais novo. **Nenhuma biblioteca externa** — o projeto usa
apenas a biblioteca padrão, de propósito, para não quebrar numa execução agendada.

```powershell
# 1. rodar uma vez para ver funcionando
.\rodar.ps1 --abrir

# 2. agendar para todos os dias às 07:30
.\instalar-agendamento.ps1
```

Pronto. O relatório de cada dia abre em `relatorios\ultimo.html`.

### A região de BH

As fontes internacionais cobrem bem **vagas remotas** e **Portugal**, e quase não
trazem vaga presencial de Minas. Quem fecha esse buraco é a **Gupy**, ligada e sem
chave nenhuma — veja *Como a Gupy é lida*. Na primeira medição, em dezembro de
2026, ela trouxe 28 vagas da região, das quais 15 passaram o corte do painel e 7
entraram em "candidatar já".

As três fontes opcionais do `config.json` (`adzuna`, `itjobspt`, `jooble`) exigem
cadastro e **nenhuma foi verificada quanto a preço**. A Adzuna chegou a ser testada:
entrega só 25 chamadas sem cartão de crédito, o que não serve para uma execução
diária. Não assuma que as outras duas são gratuitas sem conferir primeiro.

---

## Comandos

| Comando | O que faz |
|---|---|
| `.\rodar.ps1` | executa a busca e gera o relatório |
| `.\rodar.ps1 --abrir` | idem, e abre o relatório no navegador |
| `.\rodar.ps1 --sem-cache` | ignora o cache de 6 h e consulta as fontes de novo |
| `.\rodar.ps1 --sem-pacotes` | não gera as pastas de candidatura |
| `.\rodar.ps1 servir` | abre o painel local, com o botão **Rodar a busca** funcionando |
| `.\abrir-painel.ps1` | idem, mas reaproveita o painel que já estiver no ar ([por quê](#o-atalho-da-area-de-trabalho)) |
| `.\rodar.ps1 repintar --abrir` | remonta o painel pelo banco, sem rede e sem e-mail |
| `.\rodar.ps1 status` | histórico e situação de cada candidatura |
| `.\rodar.ps1 abrir` | abre o último relatório |
| `.\rodar.ps1 fontes` | testa só a conexão com as fontes |
| `.\rodar.ps1 candidatei "URL"` | marca a vaga como enviada |
| `.\rodar.ps1 descartar "URL"` | marca a vaga como descartada |
| `.\rodar.ps1 adicionar "URL" --titulo "..."` | inclui à mão uma vaga que as fontes não trazem ([como](#incluindo-à-mão-uma-vaga-desses-portais)) |
| `.\rodar.ps1 publicar` | manda o painel para o GitHub Pages ([o que isso expõe](#o-painel-publicado-na-web)) |
| `.\rodar.ps1 configurar-email` | grava o remetente e a senha de app |
| `.\rodar.ps1 testar-email` | manda uma mensagem de teste |

Também funciona com `python radar.py ...` direto.

`repintar` é o atalho mais útil do dia a dia: refaz o painel a partir do banco,
sem consultar fonte nenhuma e sem enviar e-mail. Serve para ver o efeito de uma
mudança no `config.json` ou em `radar\web\site.css` na hora, e para recuperar o
relatório se o arquivo HTML for apagado.

---

## Relatório por e-mail

Ligado no `config.json` (`notificacao_email.ativo: true`), com destino
`notificacao_email.para`. Falta só a credencial do remetente, que **não fica no
`config.json`**.

O remetente precisa ser uma conta **Gmail** com verificação em duas etapas ligada —
é o que permite gerar uma **senha de app**. Conta pessoal da Microsoft (Hotmail,
Outlook.com) não serve como remetente: a Microsoft desligou o envio por SMTP com
senha nessas contas. Como destino, qualquer endereço serve.

1. Gere a senha de app em https://myaccount.google.com/apppasswords
   (são 16 letras, mostradas em quatro grupos de quatro)
2. Rode uma vez, e digite quando ele pedir:

   ```powershell
   .\rodar.ps1 configurar-email
   ```

   A senha não aparece na tela enquanto você digita, não vai para o histórico do
   PowerShell e não passa por mim. Os espaços que o Google mostra são ignorados.

3. Confirme:

   ```powershell
   .\rodar.ps1 testar-email
   ```

A credencial é gravada em `dados\email.json`, e o comando reduz a permissão do
arquivo ao seu usuário do Windows (tira a herança com `icacls`). Se preferir não
gravar nada em disco, defina as variáveis de ambiente `RADAR_EMAIL_USUARIO` e
`RADAR_EMAIL_SENHA`: elas têm prioridade sobre o arquivo — mas aí a tarefa agendada
só envia se as variáveis existirem para o usuário que a executa.

Para parar de receber, mude `notificacao_email.ativo` para `false`. Para trocar a
senha, rode `configurar-email` de novo. Para apagar a credencial, apague
`dados\email.json`.

Se o envio falhar, o robô **não interrompe a busca**: o relatório é gerado normalmente
e o motivo fica no log de `logs\`, já traduzido (senha recusada, falta de senha de
app, porta bloqueada, destinatário rejeitado).

---

## O painel

`relatorios\ultimo.html` é o produto principal: um painel completo em **um único
arquivo**, que abre com dois cliques, sem servidor e sem internet. O CSS e o
JavaScript de `radar\web\` são embutidos no HTML na hora de gerar.

| Aba | O que mostra |
|---|---|
| **Painel** | o número do dia com a variação em relação à rodada anterior, nove indicadores e três gráficos: histórico das execuções, distribuição das notas e composição por região |
| **Vagas** | as vagas em três faixas de nota, com filtro por região, situação, nota, salário e modalidade (cada um com a contagem) e busca por texto — tecla `/` pula direto para ela |
| **Candidaturas** | o seu funil em quatro colunas, lido do banco: pacote pronto, enviada, no radar, descartada |
| **Buscas** | os links pré-filtrados dos portais que não aceitam robô |
| **Fontes** | o que cada fonte respondeu nesta execução e o acumulado por fonte |

Tema claro e escuro (segue o sistema, e o botão no topo fica guardado no
navegador), teclado em tudo, e `Ctrl+P` imprime a aba aberta numa versão limpa,
sem a barra e sem os filtros.

### Os filtros da aba Vagas

| Filtro | Para quê |
|---|---|
| **Região** | só a região de BH, só Portugal, só remotas… |
| **Cidade** | Belo Horizonte, Betim e Contagem, uma a uma |
| **Situação** | *Ainda não tratadas* tira da frente o que você já enviou ou descartou; *Com pacote pronto* mostra só o que dá para enviar hoje |
| **Nota** | 55+, 70+, 85+ |
| **Salário** | *Informado* (a vaga diz algo sobre dinheiro), as faixas ≥ 40, ≥ 80 e ≥ 120 mil por ano, e um campo para digitar o mínimo que você quiser |
| **Modalidade** | remoto, híbrido, presencial, e *não informada* quando o anúncio não diz ([como é decidido](#de-onde-vem-a-modalidade)) |
| **Só as novas** | o que apareceu nesta execução e não estava no relatório anterior |
| **Busca** | cargo, empresa ou fonte — a tecla `/` pula direto para o campo |

**Cada filtro é um menu que diz o que está valendo.** O botão mostra a
pergunta e a resposta — *Região: Remoto* —, então o recorte atual se lê sem
abrir nada, e a explicação de como o campo é apurado aparece escrita dentro do
menu, na hora de escolher. Antes eram 28 chips soltos ocupando um terço da
tela, seis deles *Todas*: como *Todas* é o estado normal, os botões mais
destacados da tela eram justamente os que não filtravam nada.

**A faixa *Filtrando por* repete por extenso tudo o que está ligado**, e cada
etiqueta sai com um clique no ×, sem precisar achar de novo o filtro que a
ligou. *Limpar tudo* devolve a lista inteira. A faixa só existe quando há
algum filtro.

Eles se combinam e o contador mostra *"14 de 73 vagas"*. Vaga já enviada ou
descartada ganha um selo e fica mais discreta na lista.

**Os números acompanham a sua escolha.** Cada chip diz quantas vagas
restariam *se você clicasse nele agora*, já com os outros filtros valendo —
escolher *Portugal* faz o `70+` deixar de dizer 16 e passar a dizer 5, que é
quanto existe dentro de Portugal. A conta ignora a dimensão do próprio chip,
senão toda opção não escolhida daria zero: por isso as outras regiões
continuam mostrando o total delas, e dá para trocar de região com um clique.

**Opção que daria zero fica desabilitada**, nunca escondida de repente — e a
opção que estiver escolhida nunca é desabilitada, senão não haveria como
voltar atrás. Chip que já nasce zerado na geração do relatório não aparece
(com uma exceção, o grupo Salário, explicada abaixo).

#### Região e cidade

São **dois filtros independentes**, e isso é de propósito. *Região de BH* é a
grande BH inteira, como o `config.json` a define em
`localizacao.bonus_regiao_local` — Betim, Contagem, BH, Nova Lima, Sabará,
Ribeirão das Neves e as outras. *Cidade* separa as três que interessam de
perto. Uma vaga de Betim está nas duas, e os dois filtros podem valer juntos;
uma vaga de Nova Lima está na região e em cidade nenhuma.

A cidade sai do texto de localização do anúncio e, quando ele não traz
localização, do título (`Analista de TI - Betim`). O campo de localização
manda mais que o título: um anúncio com local `Betim, MG` e título *"vaga na
região de Belo Horizonte"* conta como Betim. `BH` vale como Belo Horizonte,
mas só como palavra inteira — `Bhutan` não entra.

Os quatro chips (a região e as três cidades) **ficam na tela mesmo zerados**,
desabilitados, pela mesma razão do grupo Salário: um campo que some pareceria
nunca ter existido, e nem todo dia tem vaga em cada uma das três. Quem os
alimenta é a Gupy — veja *A região de BH*.

#### De onde vem a modalidade

Duas regras, nesta ordem, e a ordem é o conserto de um erro real:

1. **A fonte manda.** Quando o portal declara o modelo de trabalho num campo
   próprio — a Gupy manda `workplaceType` em cada anúncio —, é esse valor que
   vale. Nenhuma palavra do corpo do texto o derruba.
2. **Sem declaração, o texto decide**, mas antes passa por uma limpeza:
   *acesso remoto*, *suporte remoto*, *atendimento remoto*, *desktop remoto*,
   *remote access* e afins **não contam**. Ali "remoto" é a tarefa, não o lugar
   de onde se trabalha — manter VPN e atender usuário à distância são coisas que
   se fazem indo ao escritório. *"Atendimento presencial e remoto"* conta como
   presencial, porque descreve o atendimento prestado.

Sem isso, uma única palavra solta anulava o que a fonte tinha afirmado. Eram
**4 vagas entre as 79 remotas**, três delas da região de BH: a Stefanini vinha
com a etiqueta `presencial` da Gupy e virava *Remoto* porque o anúncio dizia
"atendimento técnico presencial e remoto"; a da Modelaço em Betim virava
*Remoto* por causa de "criar e manter VPNs para acesso remoto". Em um painel
cuja prioridade é vaga remota, o falso positivo cai justo no filtro que mais
importa — e você iria a uma entrevista achando que não precisaria dirigir até
Betim todo dia.

Quando o anúncio não diz nada, a modalidade fica **não informada**, e não
chutada: é o caso da Modelaço, que fala de racks e fibra óptica mas em nenhum
momento escreve "presencial".

Região e modalidade são regravadas a cada vez que a vaga é vista de novo, junto
com a nota e a categoria — as quatro saem da mesma pontuação. Antes só nota e
categoria eram atualizadas, e um rótulo errado ficava gravado para sempre.

#### O campo de digitar o salário

Ao lado das faixas há um campo livre. `80k`, `80 mil`, `80.000` e `80000` dão
no mesmo, e ao lado aparece o que foi lido — *"≥ 80.000/ano"* — para não
restar dúvida. Sem o sufixo `k`/`mil`, o número vale como foi escrito: digitar
`50` filtra por 50 por ano, não por 50 mil. Não adivinhamos.

O campo e as faixas são **a mesma escolha em dois jeitos de dizer**: clicar em
*≥ 80 mil/ano* escreve `80.000` no campo, e digitar um valor solta os chips
(ou acende o que for igual). *limpar filtros* zera os dois.

#### Como o filtro de salário lê o valor

O salário chega como **texto livre**, diferente em cada fonte: `$25k - $35k`,
`USD 80.000 - 97.000/ano`, `EUR 50000 - 67000/ano`, `$50-$75 /hour`,
`R$ 4.500/mes`. O relatório tira desse texto o **piso da faixa** e leva para
**base anual** (hora × 2.080, dia × 260, semana × 52, mês × 12). Passe o mouse
no chip de salário do cartão para ver o número que entrou na conta.

Três limites, ditos de frente:

- **Nada é convertido entre moedas.** Converter exigiria a cotação do dia, que
  envelheceria dentro do arquivo e mentiria em silêncio. A comparação é sempre
  na moeda da própria vaga, então `≥ 80 mil/ano` mistura USD, EUR e BRL. O chip
  do cartão mostra a moeda.
- **Valor que o leitor não entende** (`a combinar`, `$50` sem período) entra só
  em *Informado*, nunca nas faixas.
- **Poucas fontes publicam salário.** Das dez ativas, só Remotive, Remote OK,
  Jobicy, Himalayas e Landing.jobs trazem o campo, e elas são as de menor
  volume no seu perfil — na rodada de 08/12/2026, nenhuma das 74 vagas
  aprovadas tinha salário. Por isso este é o único grupo de filtro que
  **continua na tela mesmo zerado**, com os chips desabilitados: some o chip
  morto, mas não some o campo, senão pareceria que ele não existe.

### O botão "Rodar a busca"

Ele tem **dois comportamentos, e cada um diz a verdade sobre o que pode fazer**:

- **Painel aberto com dois cliques** (`file://`): o botão vira *Copiar comando
  de busca*. Uma página aberta como arquivo não pode iniciar um programa — isso
  é o navegador protegendo você, não um defeito. Fingir que rodou seria mentira
  na interface, então ele copia `python radar.py` para você colar.
- **Painel servido por `python radar.py servir`**: o botão roda a busca de
  verdade. Aparece uma caixa com o log ao vivo (quantas vagas cada fonte
  devolveu), e no fim o painel recarrega sozinho com o resultado. Dá para
  fechar a caixa: a busca continua.

```powershell
cd C:\radar-vagas; .\rodar.ps1 servir
```

Abre `http://127.0.0.1:8777` no seu navegador. Encerra com `Ctrl+C`.

**Como esse servidor se protege.** Ele executa um programa a pedido de uma
página, então vale saber o que o impede de virar porta de entrada:

- escuta **só em 127.0.0.1** — nada fora desta máquina alcança;
- sorteia um **token** a cada inicialização e injeta só na página que serve;
- exige esse token num **cabeçalho próprio**. Qualquer site aberto no seu
  navegador consegue mandar um POST para `127.0.0.1`, mas não consegue pôr um
  cabeçalho próprio sem antes pedir permissão CORS — que este servidor nega;
- recusa requisição vinda de outra origem;
- só serve arquivo de dentro de `relatorios\` e `candidaturas\`, com o caminho
  resolvido e conferido — não dá para subir de diretório;
- o único comando que executa é `radar.py`, **sem nenhum argumento vindo da
  requisição**: não existe caminho entre o que chega pela rede e a linha de
  comando.

Para rodar uma busca inteira sem disparar e-mail (útil para testar):

```powershell
$env:RADAR_SEM_EMAIL = "1"; .\rodar.ps1
```

**Cinco decisões de engenharia**, caso você vá mexer:

- **O banco não guarda a descrição da vaga, e isso tem consequência.** É uma
  escolha de espaço, documentada no `store.py`: a descrição não é usada depois
  da pontuação. Só que o idioma da carta vinha de `detectar_idioma(título +
  descrição)` — e um título solto como `Analista Suporte Junior` não tem as
  palavras-marca (" que ", " para "), então o placar zerava e a função caía no
  padrão, que era inglês. Resultado: toda vaga relida do banco virava inglesa.
  No repintar, as 11 vagas de BH e 25 de Portugal ganhavam a etiqueta *"anúncio
  em inglês"*; e gerar um pacote a partir do banco produzia **carta em inglês
  para vaga brasileira**. Duas travas resolvem: a coluna `idioma`, que o banco
  já gravava na coleta e agora é lida de volta (`Vaga.idioma_salvo`), e um
  padrão por região quando nem isso existe — vaga de BH, do Brasil ou de
  Portugal é em português. `detectar_idioma` ganhou o parâmetro `padrao`:
  quando o texto decide, ele vence; quando não há texto, quem chama sabe mais.

- **`[hidden]` vale como afirmação, não como sugestão.** O `display: none` que
  o atributo `hidden` carrega mora na folha de estilo do *navegador*, e
  qualquer regra nossa de `display` ganha dele. `.vaga` e `.lista-vagas` usam
  `display: grid` — o resultado era o filtro esconder a vaga na contagem e não
  na tela: o contador dizia *"2 de 73"* com as 73 ainda à vista. Hoje há um
  `[hidden] { display: none !important }` junto do reset, que vale para
  qualquer elemento novo. Para desfazê-lo em algum caso, use um seletor mais
  específico com `!important`, como faz a regra de impressão sem JavaScript.

- **O e-mail tem um HTML próprio** (`relatorios\ultimo-email.html`). Cliente de
  e-mail descarta JavaScript e quase todo CSS moderno — mandar o painel como
  mensagem entregaria uma página quebrada. A versão de e-mail é tabela com
  estilo em linha, que é o que Outlook e Gmail renderizam.
- **Os gráficos são HTML e CSS**, com SVG apenas para as linhas. SVG com
  `viewBox` fixo encolhe o texto junto com o desenho quando o cartão estreita;
  assim os rótulos ficam em pixels reais e legíveis no celular.
- **Os gráficos são gerados no Python** e chegam prontos no HTML. Com o
  JavaScript desligado o relatório continua inteiro: as abas viram seções
  empilhadas, com todos os números e gráficos.

Todo gráfico traz uma tabela equivalente (*"ver os números em tabela"*): a cor
nunca é o único jeito de ler um valor.

---

### O atalho da área de trabalho

`abrir-painel.ps1` existe para ser chamado por um atalho, e resolve dois
aborrecimentos de quem só quer ver as vagas.

O primeiro é a pasta. `python radar.py` só funciona de dentro de
`C:\radar-vagas`; de qualquer outro lugar o Python responde
`can't open file ... No such file or directory`. O script descobre o próprio
caminho, então o atalho funciona de onde for chamado.

O segundo é mais traiçoeiro. O `servir` procura a primeira porta livre a
partir da 8777, de modo que mandá-lo rodar com um painel já no ar **não dá
erro**: dá um segundo painel, na 8778, enquanto o primeiro continua lá. O
script testa a porta antes — havendo painel, ele só abre o navegador.

Para criar o atalho:

```powershell
$w = New-Object -ComObject WScript.Shell
$a = $w.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Painel de Vagas.lnk'))
$a.TargetPath = 'powershell.exe'
$a.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "C:\radar-vagas\abrir-painel.ps1"'
$a.WorkingDirectory = 'C:\radar-vagas'
$a.WindowStyle = 7
$a.Save()
```

`-Testar` diz o que ele faria sem abrir nada.

---

## O painel publicado na web

O painel pode ir para o GitHub Pages, virando um endereço que abre em qualquer
aparelho — celular no ônibus, computador do trabalho — sem precisar do servidor
local. Como o painel é autossuficiente (CSS e JavaScript embutidos no próprio
HTML), basta uma cópia dele como `docs\index.html`: não há build, não há
dependência.

**Leia isto antes de ligar.** Num repositório público, o painel publicado é a sua
busca por emprego à vista de qualquer pessoa: as vagas que você está avaliando,
as notas, quais você já enviou e o seu nome. Pages privado só existe no plano
Enterprise do GitHub, então aqui não há meio-termo. Se você trabalha hoje em
algum lugar, pense nisso antes.

Três medidas acompanham a publicação, e nenhuma delas é opcional no código:

- **Só um arquivo sobe.** O `git add` recebe `docs/index.html` pelo caminho
  exato, nunca `-A`. É deliberado: este repositório convive com dados que não
  podem subir — `config.json` com telefone e e-mail, `candidaturas\` com as
  respostas de formulário, o banco inteiro — e um `add -A` rodando sozinho todo
  dia transformaria qualquer descuido no `.gitignore` em vazamento público.
- **As pastas `candidaturas\` ficam fora.** Cada uma tem nome completo, e-mail,
  os dois telefones e o bairro. Por isso os botões **Pacote** do painel
  publicado não abrem nada: eles apontam para pastas que não existem lá.
- **A página pede para não ser indexada**, com
  `<meta name="robots" content="noindex, nofollow">`. Fica na própria página, e
  não num `robots.txt`, por um motivo concreto: em site de projeto do GitHub
  Pages vale o `robots.txt` do domínio `github.io`, e um arquivo desses aqui
  seria ignorado. Quem tem o endereço continua abrindo; só não aparece em busca.

Para ligar, ponha `"ativo": true` em `publicacao` no `config.json`. A partir daí
cada execução diária atualiza a página sozinha, depois do e-mail e por último de
propósito: publicar é o passo que depende de rede e de credencial, e nenhuma
falha dele pode custar o relatório do dia. Internet fora, token expirado,
`git push` recusado — tudo vira aviso no log, e o commit fica guardado para a
execução seguinte levar. O `config.exemplo.json` vem com `false`, para quem
clonar o projeto não publicar os próprios dados sem perceber.

Para publicar na mão, sem ligar o automático: `.\rodar.ps1 publicar`.

---

## O que o robô produz

```
relatorios\ultimo.html          o painel (abra este)
relatorios\ultimo-email.html    a versão enxuta que vai no corpo do e-mail
relatorios\radar-AAAA-MM-DD.html  um por dia, fica no histórico
candidaturas\AAAA-MM-DD\...     uma pasta por vaga:
    carta.txt                     carta escrita para aquela vaga, no idioma dela
    respostas.md                  respostas prontas para os campos do formulário
    vaga.md                       o anúncio inteiro salvo (o portal tira do ar depois)
    abrir-vaga.url                atalho clicável para a página da candidatura
candidaturas\registro-de-candidaturas.csv   planilha para acompanhar tudo
dados\vagas.sqlite3             histórico: evita repetir vaga já mostrada
logs\radar-AAAA-MM.log          log de cada execução
```

O pacote só é montado com o anúncio em mãos: vaga sem descrição é **recusada**,
com aviso no log, porque a carta perderia os argumentos e o `vaga.md` sairia
vazio. Nenhuma fonte ativa devolve descrição vazia (0 de 339 na conferência de
dezembro de 2026), então isso não tira pacote nenhum do seu caminho — a trava
existe para quem monte pacote a partir do banco, que não guarda a descrição.

A carta não é um modelo genérico: o robô lê o anúncio e escolhe os ganchos que se
aplicam. Se a vaga cita GLPI, a carta abre com o CIA que você implantou em Contagem.
Se cita pfSense, abre com o firewall da SMS. Se o anúncio está em inglês, a carta sai
em inglês — com um aviso no rodapé para você apagar antes de enviar.

### Vaga revista muda de nome

Quando uma fonte revê uma vaga que já está no banco, o robô atualiza nota,
categoria, região, modalidade, **título e empresa**. Os dois últimos entraram
depois: a vaga renomeada no portal ficava com o nome da primeira vez que foi
vista, para sempre. Uma vaga da FCamara passou 13 dias no painel como *"Analista
de Suporte Junior"* depois de o anúncio virar *"Analista de Suporte
Ferroviário"*.

Junto vai a `chave` de deduplicação, que é feita de título + empresa. Deixá-la
para trás tem consequência concreta: a mesma vaga, vinda de outra fonte ou
incluída à mão com o nome novo, não casaria com a linha antiga e entraria como
**vaga nova**. Foi exatamente assim que uma duplicata apareceu — a vaga estava
no painel havia 13 dias com nota 100, e a cópia entrou com nota 70.

Medido sobre os 1.818 anúncios de 29/12/2026: das 66 vagas de hoje que já
estavam no banco, 1 tinha título diferente e nenhuma tinha empresa, cidade ou
salário diferentes.

---

## Como a nota é calculada

Nota de 0 a 100, somando quatro blocos:

| Bloco | Peso | O que mede |
|---|---|---|
| Cargo | 0–40 | o título é um dos seus cargos-alvo? |
| Competências | 0–23 | quantas competências do seu currículo aparecem no anúncio |
| Localização | 0–25 | região de BH (25) > Portugal (21–23) > remoto aberto ao Brasil (22) > remoto sem país declarado (16) > outro país (2) |
| Atualidade | 0–10 | publicada hoje vale 10; com mais de 21 dias, 0 |

Depois vêm os ajustes: **+8** se cita GLPI, **+6** pfSense, **+5** MikroTik/Ubiquiti,
**+4** senioridade compatível, **+3** salário informado, **+3** setor público.
E para baixo: **−9** se exige inglês fluente, **−12** se exige alemão/italiano/holandês
(call center multilíngue), **−4** se é vaga júnior.

Três faixas, configuráveis em `config.json`:

- **70+ → candidatar já.** Pacote de candidatura gerado.
- **55 a 69 → vale avaliar.** Leia os pontos de atenção primeiro.
- **45 a 54 → monitorar.** Aparece recolhido no fim do relatório.

Há um travão de qualidade importante: **vaga sem cargo-alvo no título nunca sobe de
"monitorar"**, por bem pontuada que esteja no resto. Sem isso, vaga de vendas e de
desenvolvedor sênior entrava na lista — o anúncio citava "ticket", "firewall" e
"remoto", e os pontos de localização e atualidade faziam o resto.

### Ajustando o que entra

Tudo mora em `config.json`:

- `cargos_alvo.peso_alto` — os títulos que você quer
- `excluir_se_titulo_contem` — o que descartar na hora (hoje inclui vendas, dev,
  gerência, estágio e call center multilíngue)
- `competencias.peso_alto` — GLPI, pfSense, MikroTik, service desk, M365…
- `localizacao.*` — as três regiões de interesse e os países a penalizar
- `busca.nota_candidatar_ja` / `nota_avaliar` — as faixas
- `busca.max_pacotes_candidatura` — quantos pacotes por dia (padrão 12)

A comparação é sempre por **palavra inteira**. Isso não é detalhe: sem isso, "it analyst"
casava dentro de "cred**it analyst**" e uma vaga de analista de crédito entrava como
vaga de TI; e "bh" casava dentro de "Gm**bH**", fazendo vaga alemã aparecer como vaga
de Belo Horizonte. Os dois aconteceram durante o desenvolvimento.

Como a comparação é por palavra inteira, **termo truncado não casa com nada**: `enfermeir`
nunca pegou "Enfermeiro", nem `medic` pegou "Medico". A lista traz agora as palavras por
extenso; os truncados continuam lá, inertes.

### Título que mistura exclusão com cargo-alvo

Um título pode cair nas duas listas ao mesmo tempo. *"Desenvolvedor Líder / Coordenador
de Suporte N2/N3"* tem dois termos excluídos (`desenvolvedor`, `coordenador`) e dois
cargos-alvo (`suporte n2`, `suporte`) — e era descartada sem avaliação, embora fosse
justamente o tipo de vaga procurado.

Hoje a exclusão só derruba sozinha quando fala de **outra profissão ou outro nível**
(estágio, enfermagem, vendas, frontend). Quando todos os termos atingidos são de
**hierarquia** — a lista `EXCLUSOES_BRANDAS` em `radar/score.py`: coordenador,
supervisor, manager, gerente, team/tech lead, architect, desenvolvedor, programador — e
o título também traz um cargo-alvo, a vaga é pontuada e quem decide é a nota mínima. Ela
chega com o aviso *"título mistura X, que você excluiu, com Y"*.

A regra foi medida antes de entrar, sobre os 1.892 anúncios de 22/12/2026: 919 títulos
batiam em algum termo excluído, 911 seguem barrados na hora, 8 passaram a ser avaliados
e 4 chegam ao relatório. Perdoar *qualquer* exclusão, como foi tentado primeiro, deixava
entrar 23 — entre elas "ESTAGIARIO - CENTRO DE SUSTENTACAO E SUPORTE TECNICO" com nota 66
e "Enfermeiro(a) Supervisor - Terapias de Suporte Avançado". Por isso a lista é curta.

---

## As fontes

Funcionam sem chave nenhuma:

| Fonte | Cobertura |
|---|---|
| Remotive | remotas globais, forte em TI e suporte |
| Remote OK | remotas globais |
| Arbeitnow | Europa, inclui Portugal |
| Jobicy | remotas por região (Portugal, Europa, Brasil, LatAm) |
| Himalayas | remotas globais, com faixa salarial |
| Landing.jobs | **Portugal**: tech em Lisboa, Porto e remoto |
| Net-Empregos | **Portugal**: feed geral |
| We Work Remotely | remotas de DevOps/SysAdmin e suporte |
| Jobspresso | remotas diversas |
| ProgramaThor | **Brasil**: tecnologia |
| Gupy | **região de BH**: Betim, Contagem, BH, presencial e híbrido |

Opcionais, desligadas, cada uma exigindo cadastro e nenhuma com preço verificado:
**Adzuna**, **ITJobs.pt** (Portugal) e **Jooble** (Brasil e Portugal).

### Como a Gupy é lida, e o que foi verificado

A Gupy é o sistema de recrutamento de boa parte das empresas brasileiras, e é ela
que cobre o buraco da região de BH. O portal `portal.gupy.io` é uma página Next.js:
a lista de vagas vem **dentro do próprio HTML**, em JSON, no bloco `__NEXT_DATA__`.
Não há API fechada, chave, cadastro nem login — é o mesmo conteúdo que qualquer
visitante vê.

Filtros aceitos no caminho da URL: `term`, `city`, `state`, `workplaceType` e
`page`. São 12 vagas por página e a resposta informa o total, então o coletor
pagina até acabar (limite de 4 páginas por busca).

O que foi conferido antes de ligar, em dezembro de 2026:

- **`robots.txt` do portal**: `User-agent: *` com `Disallow:` **vazio** — libera o
  caminho inteiro, sem `crawl-delay`.
- **Os termos de uso não puderam ser lidos.** A página
  `login.gupy.io/candidates/gupy-terms` carrega só um esqueleto JavaScript e
  `gupy.io/termos-de-uso-candidato` responde 404. Os avisos de privacidade, esses
  legíveis, não trazem nenhuma cláusula sobre robôs, coleta ou acesso automatizado.
  Ou seja: **o robots.txt permite, e os termos não foram verificados** — não se deve
  afirmar que eles autorizam.

#### Por que a Gupy tem prazo de validade próprio

O filtro geral `busca.dias_maximos_publicacao` descarta anúncio com mais de 21
dias, porque anúncio velho quase sempre já foi preenchido. Para a região isso
cortava bem: na medição de dezembro de 2026, de 15 vagas aprovadas, **7 caíam só
por idade** — inclusive uma de nota 72, presencial em BH, que passou do prazo por
dois dias.

Os dois mercados não se comportam igual. Vaga remota é abundante, e anúncio velho
ali é ruído. Vaga presencial em BH é escassa: se aparecem poucas por dia, um
anúncio de 40 dias ainda vale a conferida. Por isso `fontes.gupy.dias_maximos`
vale **60 dias** e substitui o limite geral **só para esta fonte**. Qualquer fonte
pode ter o seu: basta `"dias_maximos": N` no bloco dela.

Por isso o coletor é deliberadamente leve: cache de 6 horas, pausa entre as
chamadas, `User-Agent` que se identifica, cerca de 46 requisições por execução e
só as cidades do `config.json`. Nenhum dado pessoal é enviado, e o link que o
painel mostra é o da própria vaga, onde você se candidata pelo site da empresa.

### E o LinkedIn, o Indeed e a Catho?

Esses portais não abrem API pública e proíbem consulta automática nos termos de uso.
Raspar o LinkedIn, em particular, é caminho conhecido para ter a conta restringida.

A saída, que é legítima e funciona bem: o relatório traz **~40 buscas prontas** com
cargo, região, modalidade e data já filtrados. Um clique abre a lista do LinkedIn
só com vagas de analista de suporte remotas no Brasil publicadas nas últimas 24 h,
por exemplo. Inclui também os portais de concurso das prefeituras de Contagem e
Betim, onde a sua experiência em órgão público pesa.

No caso do Indeed a proibição é verificável, e foi verificada: o `robots.txt` de
`br.indeed.com` traz `Disallow: /viewjob` e `Disallow: /rc`, que são exatamente as
páginas de anúncio. É o mesmo teste que liberou a Gupy, com resposta oposta.

#### Incluindo à mão uma vaga desses portais

Para a vaga que você achou por lá, existe o comando `adicionar`: você entra com o
texto do anúncio e o sistema faz o resto — nota, carta, respostas de formulário,
lugar no funil e no painel.

```
python radar.py adicionar "https://br.indeed.com/viewjob?jk=ABC123" ^
    --titulo "Analista de Suporte" --empresa "Nome da Empresa" ^
    --local "Belo Horizonte/MG" --texto anuncio.txt
```

Só a URL e o `--titulo` são obrigatórios. Opcionais: `--empresa`, `--local`,
`--salario`, `--fonte` (vai para o rótulo do cartão; o padrão é `Manual`),
`--data AAAA-MM-DD` (quando o anúncio foi publicado; o padrão é hoje),
`--sem-pacote` e `--enviada`. Sem `--texto`, ele espera você colar o anúncio no
terminal e fechar com **Ctrl+Z** e Enter.

**Para uma vaga em que você já se candidatou**, as duas últimas opções juntas
dispensam o anúncio e fazem o registro em um comando só:

```
python radar.py adicionar "https://br.indeed.com/viewjob?jk=ABC" ^
    --titulo "Analista de Suporte" --empresa "Nome" --local "Betim/MG" ^
    --fonte Indeed --sem-pacote --enviada
```

Sem pacote não há carta para escrever, e por isso o texto do anúncio deixa de
ser obrigatório — a nota sai só do título e da cidade. É a saída para portal que
proíbe leitura automática: a candidatura fica registrada e contada no funil,
sem `vaga.md`. Com `--texto`, a regra de sempre volta a valer.

Três decisões no comportamento dele:

- **A nota não filtra.** Vaga que você digitou à mão já foi escolhida por você, e
  por isso nem a nota mínima nem o prazo de publicação a descartam — nem o
  `nota_avaliar` impede o pacote. A nota é calculada e aparece no cartão, como
  informação.
- **Ela entra na rodada que o painel está mostrando**, não numa rodada própria.
  O painel seleciona as vagas pelo maior `vista_ultimo`; gravar com a hora de
  agora faria o painel exibir só ela e esconder as outras.
- **E fica no painel até você descartá-la.** Era o furo dessa rodada
  emprestada: na busca seguinte as outras vagas ganham carimbo novo, nenhuma
  fonte revê a vaga que veio do seu olho — o portal proíbe leitura automática —
  e só ela ficava para trás, sumindo da lista. O banco marca a vaga incluída à
  mão (`incluida_a_mao`) e o painel a traz junto com a rodada do dia, sem mentir
  sobre quando foi vista. Candidatura enviada não a remove: ela aparece com o
  selo, como qualquer outra. Descartar é o que a tira.
- **Sem o texto do anúncio ele recusa**, como o gerador de pacotes: é esse texto
  que dá os argumentos da carta e preenche o `vaga.md`.

Depois de incluir, rode `python radar.py repintar` para o painel acompanhar.

---

## Sobre candidatura automática

**Este sistema não envia candidatura sozinho, e isso é deliberado.** O que ele faz é
automatizar tudo até o clique final: achar, filtrar, ranquear, escrever a carta e
preencher as respostas. O envio fica com você.

Três razões, em ordem de importância:

1. **Risco para a sua conta.** Os termos de uso do LinkedIn proíbem acesso
   automatizado. Contas que disparam candidaturas por robô são restringidas ou
   banidas — e aí você perde a rede de contatos, que vale mais que qualquer vaga.

2. **Senha.** Um robô que se candidata por você precisa da sua senha guardada em
   algum lugar do disco. Não é um risco que vale a pena correr por conveniência.

3. **Taxa de resposta.** Candidatura em massa sem ajuste é o jeito mais eficiente de
   ser ignorado. Recrutador percebe carta genérica. As duas linhas que você gasta
   adaptando a frase marcada `[AJUSTE]` fazem mais diferença que vinte candidaturas
   automáticas.

O ganho de tempo real está aqui: o trabalho chato — garimpar portais, ler anúncio
ruim, escrever carta do zero, repetir seus dados em formulário — já está feito quando
você abre o relatório.

---

## Privacidade

Tudo roda na sua máquina. Os seus dados do `config.json` são usados só para pontuar
vagas e preencher as cartas, que ficam em arquivos locais. As requisições às fontes
não levam nome, e-mail, telefone nem nada seu — vão com um User-Agent genérico.

Duas coisas saem do computador, e só elas. A primeira é o relatório por e-mail,
e só para o endereço em `notificacao_email.para`. A segunda existe apenas se você
ligar: a publicação do painel na web, que é uma decisão de peso e está explicada
em [O painel publicado na web](#o-painel-publicado-na-web) — vem desligada no
`config.exemplo.json`. A credencial do remetente fica em
`dados\email.json`, fora do `config.json`, com permissão reduzida ao seu usuário — e
é sempre uma **senha de app**, que dá acesso apenas ao envio, nunca a senha principal
da conta. Revogar uma senha de app é um clique em
https://myaccount.google.com/apppasswords e não afeta mais nada na conta.

---

## Problemas comuns

**"Python nao encontrado"** — instale em python.org marcando *Add Python to PATH*.

**Uma fonte aparece com ERRO no relatório** — normal e passageiro. A fonte volta na
execução seguinte; as outras nove continuam funcionando.

**O relatório veio vazio ou muito curto** — rode `.\rodar.ps1 fontes` para ver se é
problema de conexão. Se as fontes estão bem, baixe `busca.nota_minima_relatorio` no
`config.json` ou acrescente cargos em `cargos_alvo`.

**Nenhuma vaga da região de BH** — confira se `fontes.gupy.ativo` está em `true` e
rode `python radar.py fontes`: a linha `gupy` deve dizer OK com algumas dezenas de
anúncios. Se disser OK e mesmo assim não aparecer vaga, o corte de nota é que está
alto para o que a região ofereceu naquele dia.

**Nome de pasta cortado em `candidaturas\`** — o caminho do projeto está fundo demais
e o Windows corta em 260 caracteres. Mova o projeto para algo como `C:\radar-vagas`
e rode `.\instalar-agendamento.ps1` de novo.

**A tarefa agendada não roda** — confira com
`Get-ScheduledTask -TaskName "Radar de Vagas"`. Se você moveu a pasta, rode
`.\instalar-agendamento.ps1` outra vez: a tarefa guarda o caminho de quando foi criada.
