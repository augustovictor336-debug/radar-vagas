"""Pontuacao de compatibilidade entre uma vaga e o perfil do curriculo.

Nota de 0 a 100, somando quatro blocos e aplicando bonus/penalidades:

  cargo        0-40   o titulo da vaga e um dos cargos-alvo?
  competencias 0-25   quantas competencias do curriculo aparecem no anuncio?
  localizacao  0-25   remoto / Portugal / regiao de BH / outro lugar?
  atualidade   0-10   quao recente e a publicacao?
  ajustes      +-     salario informado, exigencia de ingles fluente, senioridade

Vagas sao descartadas quando o titulo cai na lista de exclusao, quando nao ha
nenhuma relacao com TI, ou quando a nota fica abaixo de busca.nota_minima_relatorio.
"""

from __future__ import annotations

from .config import Config
from .model import Vaga
from .util import normalizar, tokenizar


def _termos(*valores: str) -> tuple[str, ...]:
    """Prepara termos para comparacao por palavra inteira, sem repetir."""
    saida: list[str] = []
    for v in valores:
        t = tokenizar(v).strip()
        if t and t not in saida:
            saida.append(t)
    return tuple(saida)


# Exigencias de idioma que pesam contra um ingles intermediario.
INGLES_ALTO = _termos(
    "fluent english", "fluent in english", "native english", "english fluency",
    "excellent english", "advanced english", "c1 english", "c2 english",
    "english c1", "english c2", "ingles fluente", "ingles avancado",
    "fluencia em ingles", "native speaker", "near-native", "proficient in english",
)
INGLES_PEDIDO = _termos("english", "ingles", "anglais")

# Muita vaga de suporte em Portugal e de call center multilingue: pede alemao,
# italiano ou holandes nativo. Nao e barreira sua, e so nao vale o tempo.
OUTRO_IDIOMA = _termos(
    "german-speaking", "italian-speaking", "french-speaking", "dutch-speaking",
    "spanish-speaking", "nordic-speaking", "swedish-speaking", "danish-speaking",
    "norwegian-speaking", "finnish-speaking", "polish-speaking", "german speaker",
    "italian speaker", "dutch speaker", "french speaker",
    "falante de alemao", "falante de italiano", "falante de holandes",
    "fluent in german", "fluent in italian", "fluent in dutch",
    "fluent in french", "native german", "native italian", "native dutch",
    "deutsch fliessend", "muttersprache",
)

SENIORIDADE_ALTA = _termos(
    "senior", "sr", "especialista", "specialist", "iii", "n3", "n4",
    "nivel 3", "nivel 4", "tier 3", "tier iii", "level 3", "pleno")
SENIORIDADE_BAIXA = _termos(
    "junior", "jr", "assistente", "auxiliar", "aprendiz", "entry-level",
    "entry level", "nivel 1", "tier 1", "tier i", "n1", "level 1")

PRESENCIAL = _termos("presencial", "on-site", "onsite", "no escritorio",
                     "in office", "in-office", "100% presencial")
HIBRIDO = _termos("hibrido", "hybrid", "semi-presencial", "modelo hibrido")
REMOTO = _termos("remote", "remoto", "remota", "home office", "teletrabalho",
                 "work from home", "anywhere", "worldwide", "fully remote",
                 "100% remoto", "trabalho remoto", "distributed")
# Modalidade que a propria fonte declara num campo seu (a Gupy manda
# workplaceType). Vale mais que palavra achada no corpo: a fonte sabe, o texto
# e so indicio. Fonte que so publica vaga remota rotula remoto, e acerta.
MODALIDADE_DA_FONTE = {
    "presencial": "presencial", "on-site": "presencial", "onsite": "presencial",
    "hibrido": "hibrido", "hybrid": "hibrido",
    "remoto": "remoto", "remote": "remoto",
}

# Aqui "remoto" descreve a TAREFA, nao o modelo de trabalho: manter VPN de
# acesso remoto e atender usuario a distancia sao coisas que se fazem indo ao
# escritorio. Sem esta lista, vaga presencial de infraestrutura que cita VPN
# virava remota - aconteceu com 4 das 79 remotas, 3 delas da regiao de BH.
REMOTO_FALSO = _termos(
    "acesso remoto", "acessos remotos", "acesso remoto a", "suporte remoto",
    "atendimento remoto", "assistencia remota", "monitoramento remoto",
    "conexao remota", "desktop remoto", "area de trabalho remota",
    "remote access", "remote desktop", "remote support", "vpn remota")

# Os dois modos juntos descrevem o atendimento prestado ("atendimento
# presencial e remoto"), e nao onde a pessoa trabalha: quem atende dos dois
# jeitos costuma estar no escritorio. Viram "presencial", nao sumem.
ATENDIMENTO_MISTO = _termos("presencial e remoto", "remoto e presencial",
                            "presencial ou remoto", "remoto ou presencial",
                            "presencial e a distancia")

ABERTO_AO_BRASIL = _termos("worldwide", "anywhere", "global", "brazil", "brasil",
                           "latam", "latin america", "south america", "americas",
                           "emea", "europe")
MARCA_BRASIL = _termos("brasil", "brazil", "mg", "minas gerais")


def _contem(texto_tk: str, termos) -> list[str]:
    """Termos encontrados em `texto_tk` como palavra inteira.

    Os dois lados passam por util.tokenizar, entao basta cercar o termo de
    espacos: " it analyst " nao casa dentro de "credit analyst" e " bh " nao
    casa dentro de "GmbH".
    """
    return [t for t in termos if t and f" {t} " in texto_tk]


def _sem_falso_remoto(texto_tk: str) -> str:
    """Neutraliza as expressoes em que 'remoto' nao e o modelo de trabalho.

    A ordem importa: o atendimento misto contem a palavra "remoto" e e tratado
    antes, senao a troca seguinte o deixaria pela metade.
    """
    for t in ATENDIMENTO_MISTO:
        texto_tk = texto_tk.replace(f" {t} ", " presencial ")
    for t in REMOTO_FALSO:
        texto_tk = texto_tk.replace(f" {t} ", " ")
    return texto_tk


def _modalidade_da_fonte(vaga: Vaga) -> str:
    """A modalidade declarada pela fonte nos campos dela, ou "" se nao declarou."""
    for etiqueta in vaga.tags:
        chave = normalizar(etiqueta).strip()
        if chave in MODALIDADE_DA_FONTE:
            return MODALIDADE_DA_FONTE[chave]
    return ""


# Exclusoes "brandas": termos que falam da FORMA do cargo (hierarquia, senioridade),
# nao de outra profissao. So estes podem ser perdoados quando o titulo tambem traz
# um cargo-alvo. Medido em 22/12/2026 sobre os anuncios do dia: perdoar QUALQUER
# exclusao deixava entrar 23 vagas, entre elas estagio, enfermagem e "Agente
# Comercial e Suporte" - justamente o que a lista existe para barrar. Com esta
# lista entram 8, todas de TI.
EXCLUSOES_BRANDAS = {
    "coordenador", "supervisor", "team lead", "tech lead", "manager", "gerente",
    "architect", "arquiteto de solucoes", "desenvolvedor", "programador",
}


def pontuar(vaga: Vaga, cfg: Config) -> Vaga:
    titulo = tokenizar(vaga.titulo)
    local_txt = tokenizar(vaga.local)
    corpo = tokenizar(vaga.texto_busca)

    motivos: list[str] = []
    alertas: list[str] = []

    # ---------------------------------------------------- descarte por titulo
    #
    # O titulo so derruba a vaga sozinho quando NAO traz tambem um cargo-alvo.
    # "Desenvolvedor Lider / Coordenador de Suporte N2/N3" tem dois termos
    # excluidos (desenvolvedor, coordenador) e dois cargos-alvo (suporte n2,
    # suporte): era descartada sem avaliacao, embora fosse justamente o tipo de
    # vaga procurado. Titulo ambiguo assim passa a ser pontuado, e quem decide
    # e a nota minima - nao uma palavra solta. "Frontend Developer", que nao
    # tem cargo-alvo nenhum, continua caindo fora na hora.
    excluir = cfg.lista_tokenizada("excluir_se_titulo_contem")
    alto = cfg.lista_tokenizada("cargos_alvo.peso_alto")
    medio = cfg.lista_tokenizada("cargos_alvo.peso_medio")
    acertos_alto = _contem(titulo, alto)
    acertos_medio = _contem(titulo, medio)
    atingidos = _contem(titulo, excluir)

    if atingidos:
        duros = [e for e in atingidos
                 if normalizar(e).strip() not in EXCLUSOES_BRANDAS]
        if duros or not (acertos_alto or acertos_medio):
            vaga.nota = 0
            vaga.categoria = "descartada"
            vaga.motivos = [
                f"título contém termo excluído: {(duros or atingidos)[0]}"]
            return vaga
        alertas.append(
            f"título mistura \"{atingidos[0]}\", que você excluiu, com "
            f"\"{(acertos_alto or acertos_medio)[0]}\": confira antes de enviar")

    # ------------------------------------------------------------ bloco cargo
    if acertos_alto:
        nota_cargo = 40
        motivos.append(f"cargo-alvo no título: {', '.join(acertos_alto[:3])}")
    elif acertos_medio:
        nota_cargo = 18
        motivos.append(f"título próximo do alvo: {', '.join(acertos_medio[:3])}")
    else:
        # Ultima chance: cargo-alvo aparece no corpo do anuncio.
        no_corpo = _contem(corpo, alto)
        if no_corpo:
            nota_cargo = 10
            motivos.append(f"cargo-alvo citado no anúncio: {no_corpo[0]}")
        else:
            nota_cargo = 0

    # ----------------------------------------------------- bloco competencias
    comp_alto = cfg.lista_tokenizada("competencias.peso_alto")
    comp_medio = cfg.lista_tokenizada("competencias.peso_medio")
    hits_alto = _contem(corpo, comp_alto)
    hits_medio = _contem(corpo, comp_medio)

    nota_comp = min(17, len(hits_alto) * 4) + min(6, len(hits_medio) * 1.0)
    nota_comp = int(round(nota_comp))
    if hits_alto:
        motivos.append("competências fortes: " + ", ".join(sorted(hits_alto)[:6]))
    elif hits_medio:
        motivos.append("competências gerais: " + ", ".join(sorted(hits_medio)[:6]))

    # Sem cargo-alvo e quase sem competencia = nao e vaga da area dele.
    if nota_cargo == 0 and len(hits_alto) < 2:
        vaga.nota = 0
        vaga.categoria = "descartada"
        vaga.motivos = ["sem relação com o perfil de TI/infraestrutura"]
        return vaga

    # ------------------------------------------------------ bloco localizacao
    nota_local, regiao, modalidade, motivo_local, alerta_local = _avaliar_local(
        vaga, cfg, local_txt, corpo)
    vaga.regiao = regiao
    vaga.modalidade = modalidade
    if motivo_local:
        motivos.append(motivo_local)
    if alerta_local:
        alertas.append(alerta_local)

    # ------------------------------------------------------- bloco atualidade
    dias = vaga.dias
    if dias is None:
        nota_data = 4
    elif dias <= 3:
        nota_data = 10
    elif dias <= 7:
        nota_data = 8
    elif dias <= 14:
        nota_data = 5
    elif dias <= 21:
        nota_data = 2
    else:
        nota_data = 0
    if dias is not None and dias <= 3:
        motivos.append(f"publicada {vaga.data_texto}")

    # ------------------------------------------------------------- ajustes
    ajuste = 0
    if vaga.salario:
        ajuste += 3
        motivos.append(f"salário informado: {vaga.salario}")

    exige_ingles_alto = _contem(corpo, INGLES_ALTO)
    if exige_ingles_alto:
        ajuste -= 9
        alertas.append(f"pede inglês alto ({exige_ingles_alto[0]}) - "
                       f"o seu nível é {cfg.perfil.get('nivel_ingles', 'intermediário')}")
    elif vaga.idioma == "en" and _contem(corpo, INGLES_PEDIDO):
        ajuste -= 3
        alertas.append("anúncio em inglês: a entrevista provavelmente será em inglês")

    outro = _contem(titulo, OUTRO_IDIOMA) or _contem(corpo, OUTRO_IDIOMA)
    if outro:
        ajuste -= 12
        alertas.append(f"exige outro idioma ({outro[0]}): provavelmente "
                       "call center multilíngue")

    if _contem(titulo, SENIORIDADE_BAIXA) and not _contem(titulo, SENIORIDADE_ALTA):
        ajuste -= 4
        alertas.append("nível júnior/assistente para quem tem 10 anos de experiência")
    elif _contem(titulo, SENIORIDADE_ALTA):
        ajuste += 4
        motivos.append("senioridade compatível com a sua experiência")

    if " glpi " in corpo:
        ajuste += 8
        motivos.append("cita GLPI - você implantou um sistema de chamados em GLPI")
    if " pfsense " in corpo:
        ajuste += 6
        motivos.append("cita pfSense - você administra pfSense hoje")
    if _contem(corpo, ("mikrotik", "ubiquiti", "unifi")):
        ajuste += 5
        motivos.append("cita MikroTik/Ubiquiti - equipamentos que você opera")
    if _contem(corpo, ("setor publico", "public sector", "prefeitura",
                       "administracao publica", "government")):
        ajuste += 3
        motivos.append("setor público - você tem experiência em órgão público")

    # --------------------------------------------------------------- total
    total = nota_cargo + nota_comp + nota_local + nota_data + ajuste
    vaga.nota = max(0, min(100, int(round(total))))
    vaga.motivos = motivos
    vaga.alertas = alertas

    limite_ja = int(cfg.get_path("busca.nota_candidatar_ja", 70))
    limite_avaliar = int(cfg.get_path("busca.nota_avaliar", 55))

    # Travao de qualidade: sem cargo-alvo no titulo, a vaga nunca sobe para
    # "candidatar ja" nem "avaliar", por bem pontuada que esteja no resto. Era
    # assim que vaga de vendas e de desenvolvedor senior entrava na lista: o
    # anuncio citava ticket, firewall e remoto, e os pontos de local e
    # atualidade faziam o resto.
    if nota_cargo == 0:
        vaga.nota = min(vaga.nota, limite_avaliar - 1)
        vaga.categoria = "monitorar"
        alertas.append("o título não é um dos seus cargos-alvo: confira se vale")
        return vaga

    if vaga.nota >= limite_ja:
        vaga.categoria = "candidatar_ja"
    elif vaga.nota >= limite_avaliar:
        vaga.categoria = "avaliar"
    else:
        vaga.categoria = "monitorar"
    return vaga


def _avaliar_local(vaga: Vaga, cfg: Config, local_txt: str, corpo: str):
    """Devolve (nota 0-25, regiao, modalidade, motivo, alerta).

    `local_txt` e `corpo` chegam tokenizados. O recorte do corpo e feito com
    `_pedaco`, que recoloca o espaco das pontas: sem isso um termo colado no
    corte deixaria de casar.
    """
    regiao_local = cfg.lista_tokenizada("localizacao.bonus_regiao_local")
    regiao_pt = cfg.lista_tokenizada("localizacao.bonus_portugal")
    remoto_ok = cfg.lista_tokenizada("localizacao.remoto_ok")
    restricoes = cfg.lista_tokenizada("localizacao.penalizar_restricao")

    inicio = _pedaco(corpo, 1500)
    campo = local_txt + inicio.lstrip()

    # O texto so e consultado depois de tirar as expressoes em que "remoto" e a
    # tarefa; e a fonte, quando declara a modalidade, decide sozinha.
    campo_limpo = _sem_falso_remoto(campo)
    declarada = _modalidade_da_fonte(vaga)

    if declarada:
        modalidade = declarada
    elif _contem(campo_limpo, PRESENCIAL) and not _contem(campo_limpo, REMOTO):
        modalidade = "presencial"
    elif _contem(campo_limpo, HIBRIDO):
        modalidade = "hibrido"
    elif _contem(_sem_falso_remoto(local_txt), REMOTO) or _contem(
            _sem_falso_remoto(inicio), REMOTO):
        modalidade = "remoto"
    else:
        modalidade = "indefinido"

    achou_local = _contem(local_txt, regiao_local) or _contem(inicio, regiao_local)
    achou_pt = _contem(local_txt, regiao_pt) or _contem(inicio, regiao_pt)
    achou_remoto = _contem(local_txt, remoto_ok)
    achou_restricao = _contem(campo, restricoes)
    achou_aberto = _contem(local_txt, ABERTO_AO_BRASIL)

    # Regiao de BH, onde ele mora: o melhor cenario, presencial ou nao.
    # Confere primeiro se o anuncio nao e de outro pais, para que uma mencao
    # solta a "MG" no corpo de uma vaga alema nao vire vaga de Belo Horizonte.
    if achou_local and not achou_restricao:
        return (25, "local", modalidade,
                f"região de BH/Betim/Contagem ({achou_local[0]})", "")

    # Portugal: ele aceita mudanca de pais.
    if achou_pt:
        nota = 23 if modalidade == "remoto" else 21
        alerta = ("" if modalidade == "remoto"
                  else "presencial em Portugal: exige mudança de país")
        return (nota, "portugal", modalidade, f"Portugal ({achou_pt[0]})", alerta)

    # Remoto aberto a Brasil/LatAm/mundo, dito no proprio campo de local.
    if achou_aberto:
        return (22, "remoto", "remoto",
                f"remoto aberto ao seu país ({achou_aberto[0]})", "")

    if achou_restricao:
        return (2, "outros", modalidade, "",
                f"restrito a outro país ({achou_restricao[0]}) - "
                "confirme se aceitam candidato no Brasil")

    if achou_remoto or modalidade == "remoto":
        return (16, "remoto", "remoto", "vaga remota (confirmar países aceitos)",
                "o anúncio não diz quais países aceita")

    if _contem(campo, MARCA_BRASIL):
        return (12, "brasil", modalidade, "vaga no Brasil fora da região de BH",
                "fora da região de BH: confirme se é remoto")

    return (6, "outros", modalidade, "", "local não identificado no anúncio")


def _pedaco(texto_tk: str, limite: int) -> str:
    """Recorte de texto tokenizado que continua cercado de espaco nas pontas."""
    return texto_tk[:limite] + " " if len(texto_tk) > limite else texto_tk


def _prazos_por_fonte(cfg: Config) -> list[tuple[str, int]]:
    """Fontes com prazo de publicacao proprio, de `fontes.<nome>.dias_maximos`.

    Serve para mercados de oferta escassa: na regiao de BH aparecem poucas vagas
    por dia, e um anuncio de 40 dias ainda vale a conferida, enquanto o mesmo
    anuncio numa fonte de vagas remotas seria so ruido.
    """
    fontes = cfg.get_path("fontes", {}) or {}
    prazos = []
    for nome, conf in fontes.items():
        if isinstance(conf, dict) and conf.get("dias_maximos"):
            prazos.append((normalizar(nome), int(conf["dias_maximos"])))
    return prazos


def pontuar_todas(vagas: list[Vaga], cfg: Config) -> list[Vaga]:
    """Pontua, descarta o que nao serve e junta a mesma vaga vinda de duas fontes."""
    minima = int(cfg.get_path("busca.nota_minima_relatorio", 45))
    dias_max = int(cfg.get_path("busca.dias_maximos_publicacao", 21))
    # O nome que a vaga carrega e o de exibicao ("Gupy (BR)"); a chave do
    # config e "gupy". Casa pelo comeco, que e onde o nome da fonte fica.
    prazos = _prazos_por_fonte(cfg)

    aprovadas: list[Vaga] = []
    for vaga in vagas:
        limite = dias_max
        fonte = normalizar(vaga.fonte)
        for chave, dias in prazos:
            if fonte.startswith(chave):
                limite = dias
                break
        if vaga.dias is not None and vaga.dias > limite:
            continue
        pontuar(vaga, cfg)
        if vaga.categoria == "descartada" or vaga.nota < minima:
            continue
        aprovadas.append(vaga)

    # A mesma vaga aparece em duas ou tres fontes (We Work Remotely e Remotive
    # republicam o mesmo anuncio, por exemplo). Fica a de nota mais alta, e a
    # fonte da outra entra como observacao, para nao gerar dois pacotes iguais.
    melhores: dict[str, Vaga] = {}
    for vaga in sorted(aprovadas, key=lambda v: -v.nota):
        existente = melhores.get(vaga.chave)
        if existente is None:
            melhores[vaga.chave] = vaga
        elif vaga.fonte not in existente.fonte:
            existente.fonte = f"{existente.fonte} + {vaga.fonte}"

    final = list(melhores.values())
    final.sort(key=lambda v: (-v.nota, v.dias if v.dias is not None else 99))
    return final
