"""Coletores de vagas.

Cada funcao recebe a Config e devolve uma lista de Vaga. Nenhuma delas faz login
nem envia dados pessoais: sao APIs publicas e feeds RSS abertos.

Falha de uma fonte nunca derruba a execucao: o orquestrador captura e segue.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import urllib.parse
from pathlib import Path

from .config import PASTA_DADOS, Config
from .model import Vaga
from .util import (
    HttpError,
    converter_data,
    http_get,
    http_json,
    ler_rss,
    limpar_html,
    normalizar,
    quote,
)

log = logging.getLogger("radar")

PASTA_CACHE = PASTA_DADOS / "cache"
CACHE_SEGUNDOS = 6 * 3600
USAR_CACHE = True

# Termos de busca compactos: o filtro fino e feito depois, na pontuacao.
TERMOS_EN = ["support", "service desk", "helpdesk", "network", "sysadmin",
             "infrastructure", "it technician"]
TERMOS_PT = ["suporte tecnico", "analista de suporte", "service desk",
             "analista de redes", "infraestrutura", "analista de ti",
             "tecnico de informatica"]


# ----------------------------------------------------------------- cache local

def _cache_path(chave: str) -> Path:
    PASTA_CACHE.mkdir(parents=True, exist_ok=True)
    return PASTA_CACHE / (hashlib.sha256(chave.encode("utf-8")).hexdigest()[:24] + ".cache")


def _cache_ler(chave: str) -> bytes | None:
    if not USAR_CACHE:
        return None
    caminho = _cache_path(chave)
    if not caminho.exists():
        return None
    if time.time() - caminho.stat().st_mtime > CACHE_SEGUNDOS:
        return None
    try:
        return caminho.read_bytes()
    except OSError:
        return None


def _cache_gravar(chave: str, dados: bytes) -> None:
    try:
        _cache_path(chave).write_bytes(dados)
    except OSError:
        pass


def _get(url: str, **kwargs) -> bytes:
    """http_get com cache de 6 horas, para nao martelar as fontes."""
    chave = url + json.dumps(kwargs.get("data", b"").decode("utf-8", "ignore")
                             if isinstance(kwargs.get("data"), bytes) else "")
    cacheado = _cache_ler(chave)
    if cacheado is not None:
        log.debug("cache: %s", url)
        return cacheado
    dados = http_get(url, **kwargs)
    _cache_gravar(chave, dados)
    return dados


def _get_json(url: str, **kwargs):
    return json.loads(_get(url, **kwargs).decode("utf-8", errors="replace"))


def _rss(url: str) -> list[dict[str, str]]:
    """Le um feed RSS, guardando no cache a lista de itens ja parseada."""
    cacheado = _cache_ler(url)
    if cacheado is not None:
        try:
            dados = json.loads(cacheado.decode("utf-8"))
            if isinstance(dados, list):
                return dados
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            pass
    itens = ler_rss(url)
    try:
        _cache_gravar(url, json.dumps(itens, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        pass
    return itens


# ------------------------------------------------------------------- Remotive

def remotive(cfg: Config) -> list[Vaga]:
    vagas: list[Vaga] = []
    vistos: set[str] = set()
    for termo in TERMOS_EN:
        url = f"https://remotive.com/api/remote-jobs?search={quote(termo)}&limit=60"
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("remotive '%s': %s", termo, exc)
            continue
        for j in dados.get("jobs", []) or []:
            ident = str(j.get("id") or j.get("url"))
            if ident in vistos:
                continue
            vistos.add(ident)
            vagas.append(Vaga(
                fonte="Remotive",
                titulo=j.get("title", ""),
                empresa=j.get("company_name", ""),
                url=j.get("url", ""),
                local=j.get("candidate_required_location", "") or "Remoto",
                descricao=j.get("description", ""),
                publicada_em=converter_data(j.get("publication_date")),
                tipo_contrato=(j.get("job_type") or "").replace("_", " "),
                salario=j.get("salary", "") or "",
                tags=j.get("tags", []) or [],
                logo=j.get("company_logo", "") or "",
            ))
        time.sleep(1)
    return vagas


# ------------------------------------------------------------------- Remote OK
# ToS do Remote OK pede atribuicao: o relatorio cita a fonte com link.

def remoteok(cfg: Config) -> list[Vaga]:
    try:
        dados = _get_json("https://remoteok.com/api")
    except HttpError as exc:
        log.warning("remoteok: %s", exc)
        return []
    vagas: list[Vaga] = []
    for j in dados:
        if not isinstance(j, dict) or not j.get("position"):
            continue  # primeiro item e o aviso legal
        local = j.get("location") or ", ".join(j.get("original", {}).get("location", []) if isinstance(j.get("original"), dict) else []) or "Remoto"
        salario = ""
        if j.get("salary_min") and j.get("salary_max"):
            salario = f"USD {j['salary_min']:,} - {j['salary_max']:,}/ano".replace(",", ".")
        vagas.append(Vaga(
            fonte="Remote OK",
            titulo=j.get("position", ""),
            empresa=j.get("company", ""),
            url=j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('slug','')}",
            local=local,
            descricao=j.get("description", ""),
            publicada_em=converter_data(j.get("date") or j.get("epoch")),
            salario=salario,
            tags=j.get("tags", []) or [],
            logo=j.get("company_logo", "") or "",
        ))
    return vagas


# ------------------------------------------------------------------ Arbeitnow

def arbeitnow(cfg: Config) -> list[Vaga]:
    vagas: list[Vaga] = []
    for pagina in (1, 2, 3):
        url = f"https://www.arbeitnow.com/api/job-board-api?page={pagina}"
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("arbeitnow pagina %s: %s", pagina, exc)
            break
        itens = dados.get("data", []) or []
        if not itens:
            break
        for j in itens:
            locais = j.get("location") or ""
            if j.get("remote"):
                locais = (locais + " (remoto)").strip()
            vagas.append(Vaga(
                fonte="Arbeitnow",
                titulo=j.get("title", ""),
                empresa=j.get("company_name", ""),
                url=j.get("url", ""),
                local=locais,
                descricao=j.get("description", ""),
                publicada_em=converter_data(j.get("created_at")),
                tipo_contrato=", ".join(j.get("job_types", []) or []),
                tags=j.get("tags", []) or [],
            ))
        time.sleep(1)
    return vagas


# --------------------------------------------------------------------- Jobicy

def jobicy(cfg: Config) -> list[Vaga]:
    vagas: list[Vaga] = []
    vistos: set[str] = set()
    for geo in ("portugal", "europe", "anywhere", "brazil", "latam"):
        url = f"https://jobicy.com/api/v2/remote-jobs?count=50&geo={geo}"
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("jobicy geo=%s: %s", geo, exc)
            continue
        for j in dados.get("jobs", []) or []:
            ident = str(j.get("id"))
            if ident in vistos:
                continue
            vistos.add(ident)
            vagas.append(Vaga(
                fonte="Jobicy",
                titulo=j.get("jobTitle", ""),
                empresa=j.get("companyName", ""),
                url=j.get("url", ""),
                local=j.get("jobGeo", "") or "Remoto",
                descricao=j.get("jobDescription") or j.get("jobExcerpt", ""),
                publicada_em=converter_data(j.get("pubDate")),
                tipo_contrato=", ".join(j.get("jobType", []) or []),
                salario=_jobicy_salario(j),
                tags=(j.get("jobIndustry", []) or []) + (j.get("jobLevel", []) if isinstance(j.get("jobLevel"), list) else [j.get("jobLevel")] if j.get("jobLevel") else []),
                logo=j.get("companyLogo", "") or "",
            ))
        time.sleep(1)
    return vagas


def _jobicy_salario(j: dict) -> str:
    mi, ma, cur = j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency") or ""
    periodo = j.get("salaryPeriod") or ""
    if mi and ma:
        return f"{cur} {mi} - {ma} {periodo}".strip()
    if mi:
        return f"{cur} desde {mi} {periodo}".strip()
    return ""


# ------------------------------------------------------------------ Himalayas

def himalayas(cfg: Config) -> list[Vaga]:
    vagas: list[Vaga] = []
    for offset in (0, 100):
        url = f"https://himalayas.app/jobs/api?limit=100&offset={offset}"
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("himalayas offset=%s: %s", offset, exc)
            break
        itens = dados.get("jobs", []) or []
        if not itens:
            break
        for j in itens:
            restricoes = j.get("locationRestrictions") or []
            local = ", ".join(restricoes) if restricoes else "Remoto (sem restricao)"
            salario = ""
            if j.get("minSalary") and j.get("maxSalary"):
                salario = (f"{j.get('currency','')} {j['minSalary']:,} - {j['maxSalary']:,} "
                           f"{j.get('salaryPeriod','')}").replace(",", ".").strip()
            vagas.append(Vaga(
                fonte="Himalayas",
                titulo=j.get("title", ""),
                empresa=j.get("companyName", ""),
                url=j.get("applicationLink") or j.get("url") or (
                    f"https://himalayas.app/companies/{j.get('companySlug','')}/jobs"),
                local=local,
                descricao=j.get("description") or j.get("excerpt", ""),
                publicada_em=converter_data(j.get("pubDate") or j.get("publishedDate")),
                tipo_contrato=j.get("employmentType", "") or "",
                salario=salario,
                tags=(j.get("categories", []) or []) + (j.get("seniority", []) or []),
                logo=j.get("companyLogo", "") or "",
            ))
        time.sleep(1)
    return vagas


# --------------------------------------------------------- Landing.jobs (PT)

def landingjobs(cfg: Config) -> list[Vaga]:
    vagas: list[Vaga] = []
    for offset in (0, 50, 100):
        url = f"https://landing.jobs/api/v1/jobs?limit=50&offset={offset}"
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("landing.jobs offset=%s: %s", offset, exc)
            break
        if not isinstance(dados, list) or not dados:
            break
        for j in dados:
            # locations vem como [{"city": "Lisbon", "country_code": "PT"}]
            partes: list[str] = []
            for c in (j.get("locations") or []):
                if isinstance(c, dict):
                    pedaco = " / ".join(x for x in (c.get("city"), c.get("country_code")) if x)
                    if pedaco:
                        partes.append(pedaco)
                elif c:
                    partes.append(str(c))
            local = ", ".join(partes)
            if j.get("remote"):
                local = (local + " (remoto)").strip() if local else "Remoto"
            if not local:
                local = "Portugal"

            descricao = "\n\n".join(filter(None, [
                limpar_html(j.get("role_description")),
                ("REQUISITOS:\n" + limpar_html(j.get("main_requirements"))
                 if j.get("main_requirements") else ""),
                ("DESEJAVEL:\n" + limpar_html(j.get("nice_to_have"))
                 if j.get("nice_to_have") else ""),
                ("BENEFICIOS:\n" + limpar_html(j.get("perks")) if j.get("perks") else ""),
            ]))
            salario = ""
            if j.get("gross_salary_low") and j.get("gross_salary_high"):
                salario = (f"{j.get('currency_code', 'EUR')} {j['gross_salary_low']} - "
                           f"{j['gross_salary_high']}/ano")

            vagas.append(Vaga(
                fonte="Landing.jobs (PT)",
                titulo=j.get("title") or "",
                # A API nao traz o nome da empresa, mas ele esta na URL: /at/<empresa>/
                empresa=_empresa_da_url_landing(j.get("url", "")),
                url=j.get("url") or f"https://landing.jobs/offers/{j.get('id', '')}",
                local=local,
                descricao=descricao,
                publicada_em=converter_data(j.get("published_at") or j.get("created_at")),
                tipo_contrato=j.get("type", "") or "",
                salario=salario,
                tags=j.get("tags", []) or [],
            ))
        time.sleep(1)
    return vagas


def _empresa_da_url_landing(url: str) -> str:
    partes = [p for p in url.split("/") if p]
    if "at" in partes:
        i = partes.index("at")
        if i + 1 < len(partes):
            return partes[i + 1].replace("-", " ").title()
    return ""


# ------------------------------------------------------- Net-Empregos (PT RSS)

def netempregos(cfg: Config) -> list[Vaga]:
    try:
        itens = _rss("https://www.net-empregos.com/rss.asp")
    except HttpError as exc:
        log.warning("net-empregos: %s", exc)
        return []
    vagas: list[Vaga] = []
    for it in itens:
        titulo = limpar_html(it.get("title", ""))
        descricao = limpar_html(it.get("description", ""))
        # O feed e geral (todas as areas): corta o obvio aqui para nao carregar 10 mil itens.
        alvo = normalizar(titulo + " " + descricao[:400])
        if not any(p in alvo for p in (
                "informatica", "ti ", " ti", "sistemas", "redes", "suporte",
                "helpdesk", "help desk", "service desk", "tecnico de", "it ",
                "software", "infraestrutura", "tecnologia", "programador",
                "administrador", "network", "support")):
            continue
        vagas.append(Vaga(
            fonte="Net-Empregos (PT)",
            titulo=titulo,
            empresa=it.get("author") or "",
            url=it.get("link", ""),
            local=_local_netempregos(titulo, descricao),
            descricao=descricao,
            publicada_em=converter_data(it.get("pubdate") or it.get("pubDate")),
        ))
    return vagas


def _local_netempregos(titulo: str, descricao: str) -> str:
    texto = normalizar(titulo + " " + descricao[:600])
    for cidade in ("lisboa", "porto", "braga", "coimbra", "aveiro", "faro",
                   "setubal", "leiria", "viseu", "guimaraes", "funchal",
                   "cascais", "oeiras", "sintra", "matosinhos", "maia"):
        if cidade in texto:
            return cidade.capitalize() + ", Portugal"
    if "remoto" in texto or "teletrabalho" in texto:
        return "Portugal (remoto)"
    return "Portugal"


# ------------------------------------------------------- feeds RSS de remotas

def weworkremotely(cfg: Config) -> list[Vaga]:
    feeds = [
        "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
        "https://weworkremotely.com/categories/remote-customer-support-jobs.rss",
    ]
    return _coletar_rss(feeds, "We Work Remotely", "Remoto")


def jobspresso(cfg: Config) -> list[Vaga]:
    return _coletar_rss(["https://jobspresso.co/?feed=job_feed"], "Jobspresso", "Remoto")


def programathor(cfg: Config) -> list[Vaga]:
    return _coletar_rss(["https://programathor.com.br/jobs.rss"],
                        "ProgramaThor (BR)", "Brasil")


def _coletar_rss(urls: list[str], nome_fonte: str, local_padrao: str) -> list[Vaga]:
    vagas: list[Vaga] = []
    for url in urls:
        try:
            itens = _rss(url)
        except HttpError as exc:
            log.warning("%s (%s): %s", nome_fonte, url, exc)
            continue
        for it in itens:
            titulo_bruto = limpar_html(it.get("title", ""))
            empresa = ""
            titulo = titulo_bruto
            # Padrao comum "Empresa: Cargo" ou "Cargo at Empresa".
            if ": " in titulo_bruto and len(titulo_bruto.split(": ")[0]) < 45:
                empresa, titulo = titulo_bruto.split(": ", 1)
            elif " at " in titulo_bruto:
                titulo, empresa = titulo_bruto.rsplit(" at ", 1)
            vagas.append(Vaga(
                fonte=nome_fonte,
                titulo=titulo.strip(),
                empresa=(empresa or it.get("author") or "").strip(),
                url=it.get("link", ""),
                local=limpar_html(it.get("region") or it.get("location") or "") or local_padrao,
                descricao=limpar_html(it.get("description") or it.get("content") or
                                      it.get("summary") or ""),
                publicada_em=converter_data(it.get("pubdate") or it.get("pubDate") or
                                            it.get("published") or it.get("updated")),
                tags=[c.strip() for c in (it.get("category") or "").split("|") if c.strip()],
            ))
        time.sleep(1)
    return vagas


# ------------------------------------- Adzuna (chave paga, desligada) - BRASIL

def adzuna(cfg: Config) -> list[Vaga]:
    conf = cfg.fonte("adzuna")
    app_id, app_key = conf.get("app_id", ""), conf.get("app_key", "")
    if not app_id or not app_key:
        log.warning("adzuna ativo mas sem app_id/app_key no config.json")
        return []
    vagas: list[Vaga] = []
    vistos: set[str] = set()
    termos = ["suporte", "service desk", "analista de ti", "redes", "infraestrutura"]
    for pais in conf.get("paises", ["br"]):
        for local in conf.get("locais", ["Belo Horizonte"]):
            for termo in termos:
                url = (f"https://api.adzuna.com/v1/api/jobs/{pais}/search/1"
                       f"?app_id={quote(app_id)}&app_key={quote(app_key)}"
                       f"&results_per_page=50&what={quote(termo)}&where={quote(local)}"
                       f"&distance=60&content-type=application/json")
                try:
                    dados = _get_json(url)
                except HttpError as exc:
                    log.warning("adzuna %s/%s/%s: %s", pais, local, termo, exc)
                    continue
                for j in dados.get("results", []) or []:
                    ident = str(j.get("id"))
                    if ident in vistos:
                        continue
                    vistos.add(ident)
                    salario = ""
                    if j.get("salary_min"):
                        salario = f"BRL {int(j['salary_min']):,}".replace(",", ".")
                        if j.get("salary_max") and j["salary_max"] != j["salary_min"]:
                            salario += f" - {int(j['salary_max']):,}".replace(",", ".")
                    vagas.append(Vaga(
                        fonte="Adzuna (BR)",
                        titulo=j.get("title", ""),
                        empresa=(j.get("company") or {}).get("display_name", ""),
                        url=j.get("redirect_url", ""),
                        local=(j.get("location") or {}).get("display_name", "") or local,
                        descricao=j.get("description", ""),
                        publicada_em=converter_data(j.get("created")),
                        tipo_contrato=j.get("contract_time", "") or "",
                        salario=salario,
                        tags=[(j.get("category") or {}).get("label", "")],
                    ))
                time.sleep(1)
    return vagas


# ------------------------------- ITJobs.pt (chave sob cadastro, desligada) - PT

def itjobspt(cfg: Config) -> list[Vaga]:
    chave = cfg.fonte("itjobspt").get("api_key", "")
    if not chave:
        log.warning("itjobspt ativo mas sem api_key no config.json")
        return []
    vagas: list[Vaga] = []
    vistos: set[str] = set()
    urls = [f"https://api.itjobs.pt/job/list.json?api_key={quote(chave)}&limit=100"]
    for termo in ("suporte", "sistemas", "redes", "helpdesk"):
        urls.append(f"https://api.itjobs.pt/job/search.json?api_key={quote(chave)}"
                    f"&q={quote(termo)}&limit=50")
    for url in urls:
        try:
            dados = _get_json(url)
        except HttpError as exc:
            log.warning("itjobs.pt: %s", exc)
            continue
        if isinstance(dados, dict) and dados.get("error"):
            log.warning("itjobs.pt recusou a chave: %s", dados["error"])
            return vagas
        for j in (dados.get("results") or []):
            ident = str(j.get("id"))
            if ident in vistos:
                continue
            vistos.add(ident)
            locais = j.get("locations") or []
            local = ", ".join(l.get("name", "") for l in locais if isinstance(l, dict)) or "Portugal"
            vagas.append(Vaga(
                fonte="ITJobs.pt",
                titulo=j.get("title", ""),
                empresa=(j.get("company") or {}).get("name", ""),
                url=j.get("url") or f"https://www.itjobs.pt/oferta/{j.get('id','')}",
                local=local,
                descricao=j.get("body", ""),
                publicada_em=converter_data(j.get("publishedAt") or j.get("updatedAt")),
                tipo_contrato=", ".join(t.get("name", "") for t in (j.get("contractType") or [])
                                        if isinstance(t, dict)),
                salario=str(j.get("wage") or ""),
            ))
        time.sleep(1)
    return vagas


# --------------------------- Jooble (chave sob cadastro, desligada) - BR e PT

def jooble(cfg: Config) -> list[Vaga]:
    conf = cfg.fonte("jooble")
    chave = conf.get("api_key", "")
    if not chave:
        log.warning("jooble ativo mas sem api_key no config.json")
        return []
    vagas: list[Vaga] = []
    consultas = [
        ("br", "analista de suporte de ti", "Belo Horizonte"),
        ("br", "service desk", "Contagem"),
        ("br", "analista de infraestrutura", "Betim"),
        ("br", "suporte tecnico remoto", ""),
        ("pt", "suporte informatica", "Lisboa"),
        ("pt", "helpdesk", "Porto"),
        ("pt", "analista de sistemas", ""),
    ]
    for pais, termo, local in consultas:
        if pais not in conf.get("paises", ["br", "pt"]):
            continue
        corpo = json.dumps({"keywords": termo, "location": local, "page": "1"}).encode("utf-8")
        url = f"https://{pais}.jooble.org/api/{chave}"
        try:
            dados = json.loads(_get(url, data=corpo,
                                    content_type="application/json").decode("utf-8", "replace"))
        except (HttpError, json.JSONDecodeError) as exc:
            log.warning("jooble %s '%s': %s", pais, termo, exc)
            continue
        for j in dados.get("jobs", []) or []:
            vagas.append(Vaga(
                fonte=f"Jooble ({pais.upper()})",
                titulo=j.get("title", ""),
                empresa=j.get("company", ""),
                url=j.get("link", ""),
                local=j.get("location", "") or local,
                descricao=j.get("snippet", ""),
                publicada_em=converter_data(j.get("updated")),
                tipo_contrato=j.get("type", "") or "",
                salario=j.get("salary", "") or "",
            ))
        time.sleep(1)
    return vagas


# ------------------------------------------- Gupy (sem chave) - BRASIL/REGIAO

# O portal da Gupy e uma pagina Next.js: a lista de vagas vem embutida no
# proprio HTML, dentro de __NEXT_DATA__, ja em JSON. Nao e API fechada nem
# login: e o mesmo conteudo que qualquer visitante ve. O robots.txt do portal
# traz "Disallow:" vazio, ou seja, libera o caminho inteiro.
_GUPY_BASE = "https://portal.gupy.io/job-search/"
_GUPY_NEXT = re.compile(rb'__NEXT_DATA__[^>]*>(\{.*?\})</script>', re.S)
_GUPY_MODALIDADE = {"on-site": "presencial", "hybrid": "hibrido",
                    "remote": "remoto"}
_GUPY_PAGINAS = 4          # 12 vagas por pagina; 4 cobre as buscas da regiao


def _gupy_valor(valor: str) -> str:
    """Espaco vira %20. O `quote` do projeto e quote_plus, e um '+' aqui
    ficaria '+' mesmo: os filtros vivem no caminho da URL, nao na query."""
    return urllib.parse.quote(str(valor), safe="")


def _gupy_pagina(termo: str, cidade: str, pagina: int) -> tuple[list[dict], dict]:
    """Uma pagina de resultados. Devolve (vagas, paginacao)."""
    filtros = f"term={_gupy_valor(termo)}"
    if cidade:
        filtros += f"&city={_gupy_valor(cidade)}"
    if pagina > 1:
        filtros += f"&page={pagina}"
    corpo = _get(_GUPY_BASE + filtros)
    achado = _GUPY_NEXT.search(corpo)
    if not achado:
        raise HttpError("gupy: a pagina veio sem __NEXT_DATA__")
    dados = json.loads(achado.group(1).decode("utf-8", errors="replace"))
    lista = dados["props"]["pageProps"].get("initialJobList") or {}
    return lista.get("data") or [], lista.get("pagination") or {}


def gupy(cfg: Config) -> list[Vaga]:
    conf = cfg.fonte("gupy")
    cidades = conf.get("cidades") or [""]
    termos = conf.get("termos") or TERMOS_PT
    # So interessam vagas DAS cidades pedidas: a busca por cidade ja filtra,
    # mas conferimos, porque um termo raro faz o portal alargar o resultado.
    aceitas = {normalizar(c) for c in cidades if c}

    vagas: list[Vaga] = []
    vistos: set[str] = set()
    for cidade in cidades:
        for termo in termos:
            pagina = 1
            while pagina <= _GUPY_PAGINAS:
                try:
                    encontradas, pag = _gupy_pagina(termo, cidade, pagina)
                except (HttpError, ValueError, KeyError) as exc:
                    log.warning("gupy %s/%s p%d: %s", cidade or "br", termo,
                                pagina, exc)
                    break
                for j in encontradas:
                    ident = str(j.get("id"))
                    if ident in vistos:
                        continue
                    local_vaga = normalizar(j.get("city", ""))
                    if aceitas and local_vaga not in aceitas:
                        continue
                    vistos.add(ident)
                    cidade_uf = ", ".join(
                        p for p in (j.get("city"), j.get("state")) if p)
                    vagas.append(Vaga(
                        fonte="Gupy (BR)",
                        titulo=j.get("name", ""),
                        empresa=j.get("careerPageName", ""),
                        url=j.get("jobUrl", ""),
                        local=cidade_uf,
                        descricao=j.get("description", ""),
                        publicada_em=converter_data(j.get("publishedDate")),
                        tipo_contrato=j.get("type", "") or "",
                        tags=[_GUPY_MODALIDADE.get(j.get("workplaceType", ""), "")],
                    ))
                vistas = pag.get("offset", 0) + pag.get("limit", 12)
                if not encontradas or vistas >= pag.get("total", 0):
                    break
                pagina += 1
                time.sleep(0.4)
            time.sleep(0.4)
    return vagas


# -------------------------------------------------------------------- registro

REGISTRO = {
    "remotive": remotive,
    "remoteok": remoteok,
    "arbeitnow": arbeitnow,
    "jobicy": jobicy,
    "himalayas": himalayas,
    "landingjobs": landingjobs,
    "netempregos": netempregos,
    "weworkremotely": weworkremotely,
    "jobspresso": jobspresso,
    "programathor": programathor,
    "gupy": gupy,
    "adzuna": adzuna,
    "itjobspt": itjobspt,
    "jooble": jooble,
}


def coletar_todas(cfg: Config) -> tuple[list[Vaga], dict[str, str]]:
    """Roda todas as fontes ativas. Devolve as vagas e um relatorio por fonte."""
    todas: list[Vaga] = []
    situacao: dict[str, str] = {}
    for nome, funcao in REGISTRO.items():
        if not cfg.fonte_ativa(nome):
            situacao[nome] = "desligada no config"
            continue
        inicio = time.time()
        try:
            encontradas = funcao(cfg)
        except Exception as exc:  # noqa: BLE001
            situacao[nome] = f"ERRO: {type(exc).__name__}: {exc}"
            log.warning("fonte %s falhou: %s", nome, exc)
            continue
        validas = [v for v in encontradas if v.titulo and v.url]
        todas.extend(validas)
        situacao[nome] = f"{len(validas)} vagas em {time.time() - inicio:.1f}s"
        log.info("fonte %-16s %s", nome, situacao[nome])
    return todas, situacao
