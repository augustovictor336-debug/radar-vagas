"""Buscas prontas nos portais que nao abrem API publica.

LinkedIn, Indeed, Gupy, Catho, Vagas.com e companhia nao deixam robo consultar
o acervo. O que da para fazer, e e perfeitamente legitimo, e montar a URL de
busca com os filtros certos. O relatorio traz esses links: um clique e a lista
ja abre filtrada por cargo, regiao, modalidade e vagas das ultimas 24 horas.
"""

from __future__ import annotations

from .config import Config
from .util import quote

# Cargos usados nas buscas prontas (curtos, do jeito que o portal entende).
CARGOS_BR = [
    "analista de suporte", "analista de infraestrutura", "service desk",
    "analista de redes", "analista de ti", "suporte tecnico",
]
CARGOS_PT_PORTUGAL = [
    "suporte informatica", "helpdesk", "administrador de sistemas",
    "analista de sistemas", "tecnico informatica",
]
CARGOS_EN = [
    "IT support", "service desk", "system administrator",
    "network administrator", "IT technician",
]


def _grupo(titulo: str, nota: str, links: list[tuple[str, str]]) -> dict:
    return {"titulo": titulo, "nota": nota, "links": links}


def montar(cfg: Config) -> list[dict]:
    grupos: list[dict] = []

    # ------------------------------------------------------------- LinkedIn
    li: list[tuple[str, str]] = []
    for cargo in CARGOS_BR:
        li.append((
            f"{cargo} - remoto no Brasil (24h)",
            f"https://www.linkedin.com/jobs/search/?keywords={quote(cargo)}"
            f"&location={quote('Brasil')}&f_WT=2&f_TPR=r86400&sortBy=DD",
        ))
    for cargo in CARGOS_BR[:4]:
        li.append((
            f"{cargo} - Belo Horizonte e regiao (7 dias)",
            f"https://www.linkedin.com/jobs/search/?keywords={quote(cargo)}"
            f"&location={quote('Belo Horizonte, Minas Gerais, Brasil')}"
            f"&distance=40&f_TPR=r604800&sortBy=DD",
        ))
    for cargo in CARGOS_PT_PORTUGAL[:4]:
        li.append((
            f"{cargo} - Portugal (7 dias)",
            f"https://www.linkedin.com/jobs/search/?keywords={quote(cargo)}"
            f"&location={quote('Portugal')}&f_TPR=r604800&sortBy=DD",
        ))
    for cargo in CARGOS_EN[:3]:
        li.append((
            f"{cargo} - remoto em Portugal / Europa (7 dias)",
            f"https://www.linkedin.com/jobs/search/?keywords={quote(cargo)}"
            f"&location={quote('Portugal')}&f_WT=2&f_TPR=r604800&sortBy=DD",
        ))
    li.append((
        "GLPI - qualquer lugar (30 dias)",
        "https://www.linkedin.com/jobs/search/?keywords=GLPI&f_TPR=r2592000&sortBy=DD",
    ))
    li.append((
        "pfSense - qualquer lugar (30 dias)",
        "https://www.linkedin.com/jobs/search/?keywords=pfSense&f_TPR=r2592000&sortBy=DD",
    ))
    grupos.append(_grupo(
        "LinkedIn",
        "Abre a busca ja filtrada. Para candidatar, use o botao do proprio LinkedIn "
        "(Candidatura simplificada). Guarde o seu perfil atualizado: boa parte das "
        "vagas de Candidatura simplificada envia o seu perfil, nao o PDF.",
        li))

    # --------------------------------------------------------------- Indeed
    indeed: list[tuple[str, str]] = []
    for cargo in CARGOS_BR[:5]:
        indeed.append((
            f"{cargo} - Belo Horizonte/MG (3 dias)",
            f"https://br.indeed.com/jobs?q={quote(cargo)}"
            f"&l={quote('Belo Horizonte, MG')}&radius=50&fromage=3&sort=date",
        ))
    indeed.append((
        "suporte de TI - remoto no Brasil (3 dias)",
        f"https://br.indeed.com/jobs?q={quote('suporte de TI remoto')}"
        f"&l={quote('Brasil')}&fromage=3&sort=date",
    ))
    for cargo in CARGOS_PT_PORTUGAL[:4]:
        indeed.append((
            f"{cargo} - Portugal (3 dias)",
            f"https://pt.indeed.com/jobs?q={quote(cargo)}"
            f"&l={quote('Portugal')}&fromage=3&sort=date",
        ))
    grupos.append(_grupo("Indeed", "Bloqueia consulta automatica, mas a busca "
                                    "manual funciona normalmente.", indeed))

    # ----------------------------------------------------- portais do Brasil
    br: list[tuple[str, str]] = []
    for cargo in CARGOS_BR[:4]:
        br.append((f"Gupy - {cargo}",
                   f"https://portal.gupy.io/job-search/term={quote(cargo)}"))
    br += [
        ("Vagas.com - analista de suporte em BH",
         "https://www.vagas.com.br/vagas-de-analista-de-suporte-em-belo-horizonte"),
        ("Vagas.com - infraestrutura de TI em BH",
         "https://www.vagas.com.br/vagas-de-infraestrutura-de-ti-em-belo-horizonte"),
        ("Catho - analista de suporte, Belo Horizonte/MG",
         "https://www.catho.com.br/vagas/analista-de-suporte/belo-horizonte-mg/"),
        ("Catho - analista de infraestrutura, Belo Horizonte/MG",
         "https://www.catho.com.br/vagas/analista-de-infraestrutura/belo-horizonte-mg/"),
        ("InfoJobs - suporte de TI em Minas Gerais",
         f"https://www.infojobs.com.br/empregos.aspx?palabra={quote('suporte de TI')}"
         f"&provincia={quote('Minas Gerais')}"),
        ("Trampos - vagas de TI remotas", "https://trampos.co/oportunidades?remote=true"),
        ("Remotar - vagas 100% remotas no Brasil", "https://remotar.com.br/vagas"),
        ("Prefeitura de Contagem - concursos e processos seletivos",
         "https://portal.contagem.mg.gov.br/portal/concursos"),
        ("Prefeitura de Betim - processos seletivos",
         "https://www.betim.mg.gov.br/concursos-e-processos-seletivos"),
    ]
    grupos.append(_grupo("Brasil - regiao de BH, Betim e Contagem",
                         "Inclui os portais de concurso das prefeituras da sua "
                         "regiao, onde a sua experiencia em orgao publico pesa.", br))

    # -------------------------------------------------------- portais de Portugal
    pt: list[tuple[str, str]] = [
        ("ITJobs.pt - suporte", f"https://www.itjobs.pt/emprego?q={quote('suporte')}"),
        ("ITJobs.pt - sistemas e redes",
         f"https://www.itjobs.pt/emprego?q={quote('sistemas redes')}"),
        ("Net-Empregos - informatica",
         f"https://www.net-empregos.com/pesquisa-empregos.asp?chaves={quote('informatica suporte')}"),
        ("Landing.jobs - IT support",
         f"https://landing.jobs/jobs?search={quote('support')}"),
        ("Expresso Emprego - informatica",
         f"https://expressoemprego.pt/pesquisa-ofertas?q={quote('informatica')}"),
        ("Sapo Emprego - suporte informatico",
         f"https://emprego.sapo.pt/ofertas-emprego?q={quote('suporte informatico')}"),
        ("Indeed Portugal - remoto",
         f"https://pt.indeed.com/jobs?q={quote('suporte informatica')}&l=Remoto&fromage=7"),
        ("EURES (portal oficial de empregos da UE)",
         "https://europa.eu/eures/portal/jv-se/search?lang=pt&page=1&resultsPerPage=25"
         "&locationCodes=pt&keywordsEverywhere=IT%20support"),
    ]
    grupos.append(_grupo(
        "Portugal",
        "Sobre trabalhar em Portugal como brasileiro: a via mais usada e o visto "
        "de procura de trabalho ou o visto D3 (trabalho qualificado) com contrato "
        "assinado. Vale perguntar na primeira conversa se a empresa patrocina.",
        pt))

    # ----------------------------------------------------- remotas internacionais
    remotas: list[tuple[str, str]] = [
        ("Remotive - TI e suporte",
         "https://remotive.com/remote-jobs/customer-support"),
        ("We Work Remotely - DevOps e SysAdmin",
         "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs"),
        ("Himalayas - IT support",
         f"https://himalayas.app/jobs?search={quote('IT support')}"),
        ("Jobicy - vagas remotas para a Europa",
         "https://jobicy.com/jobs?geo=europe"),
        ("Remote OK - suporte e sysadmin",
         "https://remoteok.com/remote-sysadmin-jobs"),
        ("Working Nomads - sysadmin",
         "https://www.workingnomads.com/jobs?category=sysadmin"),
    ]
    grupos.append(_grupo("Remotas internacionais",
                         "Pagam em moeda forte, mas quase sempre exigem ingles "
                         "de conversacao. Vale investir no idioma em paralelo.",
                         remotas))

    return grupos
