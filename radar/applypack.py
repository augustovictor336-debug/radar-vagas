"""Pacote de candidatura: tudo pronto para enviar, menos o clique final.

Para cada vaga bem pontuada o robo cria uma pasta com:
  carta.txt            carta de apresentacao escrita para aquela vaga, no idioma dela
  respostas.md         respostas prontas para os campos que os formularios sempre pedem
  vaga.md              o anuncio inteiro salvo (portal tira a vaga do ar depois)
  abrir-vaga.url       atalho clicavel para a pagina da candidatura

A submissao em si fica com voce: e o momento em que vale ler o anuncio e ajustar
uma linha da carta. Em troca, o trabalho chato de escrever tudo ja esta feito.
"""

from __future__ import annotations

import csv
import logging
from datetime import datetime
from pathlib import Path

from .config import PASTA_CANDIDATURAS, Config
from .model import EMPRESA_DESCONHECIDA, Vaga
from .util import nome_arquivo_seguro, normalizar

log = logging.getLogger("radar")

REGISTRO_CSV = PASTA_CANDIDATURAS / "registro-de-candidaturas.csv"

# Ganchos: (termo no anuncio, frase em portugues, frase em ingles)
# O texto em portugues vai acentuado de proposito: sai numa carta que o
# empregador le. Comentarios e nomes de variavel ficam sem acento; o que o
# usuario envia, nao.
GANCHOS = [
    ("glpi",
     "Desenvolvi e implantei o CIA, sistema de chamados em GLPI que hoje atende "
     "toda a rede municipal de saúde de Contagem, e sigo responsável pela sua "
     "evolução e monitoramento.",
     "I built and deployed CIA, a GLPI-based ITSM platform now serving the entire "
     "municipal health network of Contagem, and I remain responsible for its "
     "evolution and monitoring."),
    ("pfsense",
     "Administro o firewall pfSense da rede interna da Secretaria Municipal de "
     "Saúde, incluindo regras, VPN e monitoramento contínuo.",
     "I administer the pfSense firewall on the internal network of the Municipal "
     "Health Department, including rules, VPN and continuous monitoring."),
    ("mikrotik",
     "Opero diariamente equipamentos MikroTik e Ubiquiti na rede interna, da "
     "configuração ao diagnóstico de falhas.",
     "I work daily with MikroTik and Ubiquiti network gear, from configuration to "
     "fault diagnosis."),
    ("ubiquiti",
     "Opero diariamente equipamentos Ubiquiti e MikroTik na rede interna, da "
     "configuração ao diagnóstico de falhas.",
     "I work daily with Ubiquiti and MikroTik network gear, from configuration to "
     "fault diagnosis."),
    ("itil",
     "Atuo com gestão de serviços de TI na prática: fluxo de chamados, SLA, "
     "categorização e escalonamento entre níveis.",
     "I work with IT service management in practice: ticket flow, SLAs, "
     "categorisation and escalation across support tiers."),
    ("itsm",
     "Minha experiência é justamente em ITSM: construí e mantenho a plataforma "
     "de chamados usada por uma rede de saúde inteira.",
     "ITSM is exactly where my experience sits: I built and maintain the ticketing "
     "platform used across an entire health network."),
    ("microsoft 365",
     "Sou certificado Microsoft 365 Modern Desktop Administrator Associate (MDAA) "
     "e dou suporte a ambientes Microsoft 365 no dia a dia.",
     "I am Microsoft 365 Certified: Modern Desktop Administrator Associate (MDAA) "
     "and support Microsoft 365 environments daily."),
    ("office 365",
     "Sou certificado Microsoft 365 Modern Desktop Administrator Associate (MDAA) "
     "e dou suporte a ambientes Microsoft 365 no dia a dia.",
     "I am Microsoft 365 Certified: Modern Desktop Administrator Associate (MDAA) "
     "and support Microsoft 365 environments daily."),
    ("active directory",
     "Trabalho com administração de ambiente Windows, incluindo Active Directory, "
     "políticas e gestão de estações.",
     "I administer Windows environments, including Active Directory, policies and "
     "endpoint management."),
    ("remote",
     "Já atuei em regime 100% remoto atendendo os sistemas e usuários da "
     "mineradora Anglo American, com rotina de trabalho à distância consolidada.",
     "I have already worked fully remotely supporting the systems and users of the "
     "mining company Anglo American, so remote routine is nothing new to me."),
    ("vip",
     "Fui Analista de Suporte Sênior N4 no atendimento VIP aos desembargadores do "
     "Tribunal de Justiça de Minas Gerais, onde discrição e tempo de resposta "
     "eram o próprio serviço.",
     "I was a Senior N4 Support Analyst providing VIP support to the judges of the "
     "Minas Gerais Court of Justice, where discretion and response time were the "
     "service itself."),
    ("service desk",
     "Tenho prática em service desk do nível 1 ao 4, como atendente e como "
     "referência técnica para os casos escalados.",
     "I have hands-on service desk experience from tier 1 to tier 4, both handling "
     "tickets and acting as the technical reference for escalations."),
    ("setor publico",
     "Conheço a realidade do setor público: processos, restrições de orçamento e "
     "a necessidade de manter serviço essencial no ar.",
     "I know the public sector's reality: its processes, budget constraints and the "
     "need to keep essential services running."),
]


def _ganchos_da_vaga(vaga: Vaga, idioma: str,
                     maximo: int = 3) -> tuple[list[str], set[str]]:
    """Frases do curriculo que casam com o anuncio, e os termos que as dispararam.

    Devolver os termos importa: sem isso a carta dizia tres vezes que ele ja
    trabalhou remoto - no gancho, no paragrafo de carreira e na despedida.
    """
    corpo = normalizar(vaga.texto_busca)
    escolhidos: list[str] = []
    usados: set[str] = set()
    vistos: set[str] = set()
    for termo, frase_pt, frase_en in GANCHOS:
        if len(escolhidos) >= maximo:
            break
        if termo not in corpo:
            continue
        frase = frase_pt if idioma == "pt" else frase_en
        if frase in vistos:
            continue
        vistos.add(frase)
        escolhidos.append(frase)
        usados.add(termo)
    if not escolhidos:
        escolhidos.append(GANCHOS[0][1] if idioma == "pt" else GANCHOS[0][2])
        usados.add("glpi")
    return escolhidos, usados


def _preenchido(valor) -> str:
    """Devolve o valor so se estiver realmente preenchido no config.json."""
    texto = str(valor or "").strip()
    if not texto or texto.upper().startswith("PREENCHER"):
        return ""
    return texto


def _assinatura(p: dict, com_bairro: bool) -> str:
    """Rodape da carta, sem linha vazia para campo nao preenchido."""
    linhas = [_preenchido(p.get("nome"))]
    contato = " | ".join(filter(None, [_preenchido(p.get("email")),
                                       _preenchido(p.get("telefone"))]))
    if contato:
        linhas.append(contato)
    for campo in ("linkedin", "github"):
        valor = _preenchido(p.get(campo))
        if valor:
            linhas.append(valor)
    local = ", ".join(filter(None, [
        _preenchido(p.get("bairro")) if com_bairro else "",
        "/".join(filter(None, [_preenchido(p.get("cidade")),
                               _preenchido(p.get("estado"))])),
    ]))
    pais = _preenchido(p.get("pais"))
    if local or pais:
        linhas.append(" - ".join(filter(None, [local, pais])))
    return "\n".join(filter(None, linhas))


def montar_carta(vaga: Vaga, cfg: Config) -> str:
    p = cfg.perfil
    idioma = "pt" if vaga.idioma in ("pt", "es") else "en"
    ganchos, termos_usados = _ganchos_da_vaga(vaga, idioma)
    corpo_ganchos = "\n\n".join(ganchos)
    anos = p.get("anos_experiencia", 10)
    # O gancho de trabalho remoto ja contou essa historia: nao repetir.
    remoto_ja_dito = "remote" in termos_usados
    anglo = "" if remoto_ja_dito else " (em regime remoto)"
    anglo_en = "" if remoto_ja_dito else " (fully remote)"
    # Net-Empregos e outras fontes nem sempre publicam o nome da empresa.
    tem_empresa = vaga.empresa != EMPRESA_DESCONHECIDA
    saudacao_pt = (f"Prezada equipe de recrutamento da {vaga.empresa},"
                   if tem_empresa else "Prezada equipe de recrutamento,")
    saudacao_en = (f"Dear {vaga.empresa} hiring team," if tem_empresa
                   else "Dear hiring team,")

    if idioma == "pt":
        mobilidade = ""
        if vaga.regiao == "portugal":
            mobilidade = ("\n\nTenho disponibilidade para mudança para Portugal e "
                          "interesse real em construir carreira por lá.")
        elif vaga.regiao == "local":
            cidade = _preenchido(p.get("cidade"))
            bairro = _preenchido(p.get("bairro"))
            onde = ", ".join(filter(None, [bairro, cidade]))
            mobilidade = (f"\n\nMoro em {onde}/{_preenchido(p.get('estado'))}, "
                          f"com CNH {p.get('cnh', 'B')} e disponibilidade para "
                          "atuação presencial na região.")
        elif vaga.regiao in ("remoto", "brasil") and not remoto_ja_dito:
            mobilidade = ("\n\nJá trabalhei em regime 100% remoto para uma operação "
                          "internacional e tenho estrutura montada para isso.")
        return f"""Assunto: Candidatura - {vaga.titulo}

{saudacao_pt}

Escrevo para me candidatar à vaga de {vaga.titulo}. Sou Analista de TI com cerca
de {anos} anos de experiência em suporte técnico, redes e infraestrutura, formado
em Ciência da Computação e pós-graduado em Tecnologia da Informação.

{corpo_ganchos}

Ao longo da carreira atendi ambientes exigentes: o Tribunal de Justiça de Minas
Gerais, a mineradora Anglo American{anglo}, a Rede Globo e a Defensoria Pública
de Minas Gerais. Sou certificado Microsoft 365 MDAA, HDI-DAST e Scrum SFPC.{mobilidade}

Fico à disposição para uma conversa e agradeço a atenção.

Atenciosamente,
{_assinatura(p, com_bairro=True)}
"""

    mobilidade = ""
    if vaga.regiao == "portugal":
        mobilidade = ("\n\nI am available to relocate to Portugal and genuinely "
                      "interested in building a career there.")
    elif vaga.regiao in ("remoto", "brasil"):
        mobilidade = ("\n\nI am based in Brazil (UTC-3), which overlaps most of the "
                      "European and American working day."
                      if remoto_ja_dito else
                      "\n\nI am based in Brazil (UTC-3) and have already worked "
                      "fully remotely for an international operation.")
    return f"""Subject: Application - {vaga.titulo}

{saudacao_en}

I am writing to apply for the {vaga.titulo} position. I am an IT Analyst with
around {anos} years of experience in technical support, networking and
infrastructure, holding a BSc in Computer Science and a postgraduate degree in
Information Technology.

{corpo_ganchos}

Over my career I have supported demanding environments: the Minas Gerais Court of
Justice, the mining company Anglo American{anglo_en}, Rede Globo and the Minas
Gerais Public Defender's Office. I hold the Microsoft 365 MDAA, HDI-DAST and
Scrum SFPC certifications.{mobilidade}

I would welcome the chance to talk and thank you for your time.

Kind regards,
{_assinatura(p, com_bairro=False)}

---
AVISO (apague esta parte antes de enviar): o anúncio está em inglês e o seu nível
registrado no config.json é {p.get('nivel_ingles', 'intermediário')}. Releia a
carta e considere se a entrevista em inglês é viável agora.
"""


def montar_respostas(vaga: Vaga, cfg: Config) -> str:
    p = cfg.perfil
    local_vaga = f" ({vaga.local})" if vaga.local else ""
    return f"""# Respostas rápidas - {vaga.titulo} ({vaga.empresa})

Copie e cole nos campos do formulário.

| Campo | Resposta |
|---|---|
| Nome completo | {_preenchido(p.get('nome'))} |
| E-mail | {_preenchido(p.get('email'))} |
| Telefone | {_preenchido(p.get('telefone'))} |
| Telefone alternativo | {_preenchido(p.get('telefone_alt'))} |
| Cidade / Estado | {_preenchido(p.get('cidade'))} / {_preenchido(p.get('estado'))} |
| Bairro | {_preenchido(p.get('bairro'))} |
| País | {_preenchido(p.get('pais'))} |
| LinkedIn | {_preenchido(p.get('linkedin')) or '(preencha em config.json)'} |
| Cargo atual | Analista de Sistemas - Prefeitura de Contagem (SMS) |
| Anos de experiência | {p.get('anos_experiencia', '')} anos (desde 2013) |
| Formação | {_preenchido(p.get('formacao'))} |
| Certificações | {'; '.join(p.get('certificacoes', []))} |
| Nível de inglês | {_preenchido(p.get('nivel_ingles'))} |
| CNH | {_preenchido(p.get('cnh'))} |
| Pretensão salarial | {_preenchido(p.get('pretensao_salarial_brl'))} |
| Disponibilidade de início | {_preenchido(p.get('disponibilidade'))} |
| Aceita presencial na região | {'Sim' if p.get('aceita_presencial_local') else 'Não'} |
| Aceita modelo híbrido | {'Sim' if p.get('aceita_hibrido') else 'Não'} |
| Aceita mudança de país | {'Sim' if p.get('aceita_mudanca_pais') else 'Não'} |
| Currículo (PDF) | {_preenchido(p.get('curriculo_pdf'))} |

## Perguntas que mais aparecem

**Por que está se candidatando a esta vaga?**
Procuro uma posição em que a minha experiência em suporte, redes e gestão de
chamados tenha impacto direto. O que me chamou a atenção nesta vaga foi
{vaga.titulo.lower()} na {vaga.empresa}{local_vaga}.
[AJUSTE: cite aqui algo específico do anúncio. Vale muito a pena, e é a única
parte que o robô não consegue escrever por você.]

**Qual a sua maior entrega técnica?**
Desenvolvi e implantei o CIA, o sistema de chamados em GLPI da Secretaria
Municipal de Saúde de Contagem, usado na gestão dos chamados de toda a rede
municipal de saúde. Cuidei da configuração, da evolução e do monitoramento.

**Experiência com trabalho remoto?**
Sim. Atendi os sistemas e usuários da mineradora Anglo American em regime 100%
remoto entre 08/2024 e 06/2025.

**Pontos fortes**
Diagnóstico de problemas de infraestrutura, atendimento de nível avançado (N4),
atendimento a público exigente (desembargadores do TJMG) e facilidade para
aprender tecnologia nova.

## Antes de enviar

- [ ] Reler o anúncio salvo em vaga.md
- [ ] Ajustar a frase marcada [AJUSTE] acima
- [ ] Conferir a carta em carta.txt (e apagar o aviso do rodapé, se houver)
- [ ] Confirmar que o PDF do currículo está no caminho da tabela
- [ ] Anexar o PDF e colar a carta
- [ ] Marcar como enviada:  python radar.py candidatei "{vaga.url}"
"""


def montar_vaga_md(vaga: Vaga) -> str:
    motivos = "\n".join(f"- {m}" for m in vaga.motivos) or "- (sem detalhes)"
    alertas = "\n".join(f"- {a}" for a in vaga.alertas) or "- nenhum"
    return f"""# {vaga.titulo}

**Empresa:** {vaga.empresa}
**Local:** {vaga.local or 'não informado'}
**Modalidade:** {vaga.modalidade}
**Região:** {vaga.regiao}
**Contrato:** {vaga.tipo_contrato or 'não informado'}
**Salário:** {vaga.salario or 'não informado'}
**Publicada:** {vaga.data_texto}
**Fonte:** {vaga.fonte}
**Nota de compatibilidade:** {vaga.nota}/100 ({vaga.categoria})
**Link:** {vaga.url}

## Por que combina com você
{motivos}

## Pontos de atenção
{alertas}

## Anúncio completo

{vaga.descricao or '(a fonte não forneceu a descrição: abra o link)'}
"""


# --------------------------------------------------------- escrita no Windows
# O Windows corta caminho em 260 caracteres. Como a pasta do projeto pode estar
# fundo na arvore de diretorios, o nome da pasta de cada vaga e calculado para
# caber no que resta, e a escrita ainda tem o prefixo \\?\ como ultimo recurso.
# Atencao: arquivo acima de 260 caracteres e gravado, mas o Explorer e o
# PowerShell nao conseguem abrir nem apagar. Por isso o aviso em _checar_folga.

LIMITE_WINDOWS = 260
MAIOR_NOME_ARQUIVO = len("respostas.md")
MARGEM = 8


def _caminho_longo(caminho: Path) -> str:
    texto = str(caminho)
    if texto.startswith("\\\\?\\"):
        return texto
    return "\\\\?\\" + str(caminho.resolve())


def _criar_pasta(caminho: Path) -> None:
    import os
    try:
        caminho.mkdir(parents=True, exist_ok=True)
    except OSError:
        os.makedirs(_caminho_longo(caminho), exist_ok=True)


def _escrever(caminho: Path, texto: str) -> None:
    try:
        caminho.write_text(texto, encoding="utf-8")
    except OSError:
        with open(_caminho_longo(caminho), "w", encoding="utf-8") as fh:
            fh.write(texto)


def _nome_pasta(vaga: Vaga, pasta_dia: Path) -> str:
    """Nome curto e unico, dimensionado pelo espaco que sobra no caminho.

    Quando a fonte nao publica a empresa, o rotulo de ausencia fica de fora:
    senao "empresa nao informada no anuncio" comia 33 dos poucos caracteres
    disponiveis e sobrava quase nada do cargo, que e o que interessa ler.
    """
    usado = len(str(pasta_dia.resolve())) + 1 + MAIOR_NOME_ARQUIVO + 1 + MARGEM
    espaco = max(10, min(52, LIMITE_WINDOWS - usado - 4))
    empresa = "" if vaga.empresa == EMPRESA_DESCONHECIDA else vaga.empresa
    slug = nome_arquivo_seguro(f"{empresa} {vaga.titulo}".strip(), espaco)
    return f"{vaga.nota:03d}-{slug}"


def _checar_folga(pasta_dia: Path) -> None:
    """Avisa se a pasta do projeto esta fundo demais para pastas de nome legivel."""
    usado = len(str(pasta_dia.resolve())) + 1 + MAIOR_NOME_ARQUIVO + 1 + MARGEM
    if LIMITE_WINDOWS - usado - 4 < 24:
        log.warning(
            "a pasta do projeto esta a %d caracteres de profundidade, perto do "
            "limite de %d do Windows. Os pacotes vao ser gravados com nome curto. "
            "Mover o projeto para um caminho mais curto (por exemplo "
            "C:\\radar-vagas) resolve e deixa as pastas legiveis.",
            len(str(pasta_dia.resolve())), LIMITE_WINDOWS)


def gerar_pacotes(vagas: list[Vaga], cfg: Config, banco,
                  limite_nota: int | None = None) -> list[tuple[Vaga, Path]]:
    """Cria a pasta de candidatura das melhores vagas ainda sem pacote.

    `limite_nota` sobrepoe `busca.nota_avaliar`. O comando `adicionar` passa 0:
    vaga que a pessoa digitou a mao ja foi escolhida por ela, e a nota ali e
    informacao, nao filtro.
    """
    from .store import STATUS_PACOTE

    maximo = int(cfg.get_path("busca.max_pacotes_candidatura", 12))
    if limite_nota is None:
        limite_nota = int(cfg.get_path("busca.nota_avaliar", 55))
    pasta_dia = PASTA_CANDIDATURAS / datetime.now().strftime("%Y-%m-%d")
    _checar_folga(pasta_dia)
    criados: list[tuple[Vaga, Path]] = []

    for vaga in vagas:
        if len(criados) >= maximo:
            break
        if vaga.nota < limite_nota:
            continue
        if banco.pacote_ja_gerado(vaga):
            continue
        # Sem o texto do anuncio a carta perde os argumentos e o vaga.md sai
        # vazio: melhor nao gerar do que gerar um pacote que nao se deve enviar.
        # Nenhuma fonte ativa devolve descricao vazia; isto pega o caso de quem
        # monta pacote a partir do banco, que nao guarda a descricao.
        if not vaga.descricao.strip():
            log.warning(
                "pacote nao gerado para %r: anuncio sem descricao. Se veio do "
                "banco, colete da fonte antes de gerar.", vaga.titulo[:60])
            continue

        nome = _nome_pasta(vaga, pasta_dia)
        destino = pasta_dia / nome
        try:
            _criar_pasta(destino)
            _escrever(destino / "carta.txt", montar_carta(vaga, cfg))
            _escrever(destino / "respostas.md", montar_respostas(vaga, cfg))
            _escrever(destino / "vaga.md", montar_vaga_md(vaga))
            _escrever(destino / "abrir-vaga.url",
                      f"[InternetShortcut]\nURL={vaga.url}\n")
        except OSError as exc:
            log.warning("nao foi possivel gravar o pacote de '%s': %s", vaga.titulo, exc)
            continue

        banco.definir_status(vaga, STATUS_PACOTE, pasta=str(destino))
        criados.append((vaga, destino))

    if criados:
        _registrar_csv(criados)
    return criados


COLUNAS_CSV = ["data_pacote", "nota", "titulo", "empresa", "local", "regiao",
               "modalidade", "fonte", "url", "pasta", "status",
               "data_candidatura", "retorno"]


def _registrar_csv(criados: list[tuple[Vaga, Path]]) -> None:
    """Planilha unica para acompanhar o andamento de cada candidatura.

    Reescreve o arquivo em vez de so acrescentar: descarta linha cuja pasta
    nao existe mais e linha repetida da mesma vaga. O que voce digitou nas
    colunas status, data_candidatura e retorno e preservado - o que sai sao
    apenas as linhas orfas.
    """
    REGISTRO_CSV.parent.mkdir(parents=True, exist_ok=True)
    i_url, i_pasta = COLUNAS_CSV.index("url"), COLUNAS_CSV.index("pasta")
    urls_novas = {v.url for v, _ in criados}

    antigas: list[list[str]] = []
    if REGISTRO_CSV.exists():
        try:
            with REGISTRO_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
                todas = list(csv.reader(fh, delimiter=";"))
            for linha in todas[1:]:
                if len(linha) <= max(i_url, i_pasta):
                    continue
                if linha[i_url] in urls_novas:
                    continue  # vai ser reescrita com a pasta nova
                if linha[i_pasta] and not Path(linha[i_pasta]).is_dir():
                    continue  # pasta apagada: linha orfa
                antigas.append(linha)
        except (OSError, csv.Error) as exc:
            log.warning("nao foi possivel ler o registro CSV (sera refeito): %s", exc)
            antigas = []

    hoje = datetime.now().strftime("%Y-%m-%d")
    novas = [[hoje, vaga.nota, vaga.titulo, vaga.empresa, vaga.local, vaga.regiao,
              vaga.modalidade, vaga.fonte, vaga.url, str(pasta),
              "pacote gerado", "", ""] for vaga, pasta in criados]

    try:
        with REGISTRO_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
            escritor = csv.writer(fh, delimiter=";")
            escritor.writerow(COLUNAS_CSV)
            escritor.writerows(antigas)
            escritor.writerows(novas)
    except OSError as exc:
        log.warning("nao foi possivel atualizar o registro CSV: %s", exc)
