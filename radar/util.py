"""Utilidades: HTTP, leitura de RSS, limpeza de HTML e normalizacao de texto."""

from __future__ import annotations

import gzip
import html
import json
import logging
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

log = logging.getLogger("radar")

# User-Agent generico de proposito: nao carrega nenhum dado pessoal.
USER_AGENT = "RadarDeVagas/1.0 (+script pessoal de busca de emprego)"

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_MULTINL_RE = re.compile(r"\n{3,}")


class HttpError(Exception):
    """Falha de rede ou HTTP que a fonte deve tratar sem derrubar a execucao."""


def http_get(
    url: str,
    *,
    timeout: int = 45,
    tentativas: int = 3,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    content_type: str | None = None,
) -> bytes:
    """GET (ou POST se `data`) com retry e backoff. Devolve os bytes do corpo."""
    base_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/rss+xml, application/xml, text/xml, */*",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    }
    if content_type:
        base_headers["Content-Type"] = content_type
    if headers:
        base_headers.update(headers)

    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        req = urllib.request.Request(url, headers=base_headers, data=data)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                corpo = resp.read()
                codificacao = (resp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in codificacao:
                    corpo = gzip.decompress(corpo)
                elif "deflate" in codificacao:
                    try:
                        corpo = zlib.decompress(corpo)
                    except zlib.error:
                        corpo = zlib.decompress(corpo, -zlib.MAX_WBITS)
                return corpo
        except urllib.error.HTTPError as exc:
            ultimo_erro = exc
            # 4xx (fora de 429) nao melhora com retry.
            if exc.code != 429 and 400 <= exc.code < 500:
                raise HttpError(f"HTTP {exc.code} {exc.reason} em {url}") from exc
        except Exception as exc:  # noqa: BLE001
            ultimo_erro = exc
        if tentativa < tentativas:
            time.sleep(2 * tentativa)
    raise HttpError(f"falhou depois de {tentativas} tentativas em {url}: {ultimo_erro}")


def http_json(url: str, **kwargs) -> object:
    corpo = http_get(url, **kwargs)
    return json.loads(corpo.decode("utf-8", errors="replace"))


def decodificar(corpo: bytes) -> str:
    """Decodifica bytes respeitando a declaracao de charset do XML/HTML."""
    cabeca = corpo[:400].decode("ascii", errors="ignore").lower()
    for candidato in ("utf-8", "iso-8859-1", "windows-1252"):
        if candidato in cabeca:
            try:
                return corpo.decode(candidato)
            except (UnicodeDecodeError, LookupError):
                break
    for candidato in ("utf-8", "windows-1252", "iso-8859-1"):
        try:
            return corpo.decode(candidato)
        except UnicodeDecodeError:
            continue
    return corpo.decode("utf-8", errors="replace")


def ler_rss(url: str, **kwargs) -> list[dict[str, str]]:
    """Le um feed RSS/Atom e devolve itens com titulo, link, descricao e data."""
    corpo = http_get(url, **kwargs)
    texto = decodificar(corpo)
    # Alguns feeds vem com lixo antes do prologo XML.
    inicio = texto.find("<?xml")
    if inicio == -1:
        inicio = texto.find("<rss")
    if inicio == -1:
        inicio = texto.find("<feed")
    if inicio > 0:
        texto = texto[inicio:]
    if inicio == -1:
        raise HttpError(f"resposta de {url} nao parece ser XML")

    try:
        raiz = ElementTree.fromstring(texto)
    except ElementTree.ParseError as exc:
        # Remove caracteres de controle invalidos e tenta de novo.
        limpo = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", texto)
        try:
            raiz = ElementTree.fromstring(limpo)
        except ElementTree.ParseError:
            raise HttpError(f"XML invalido em {url}: {exc}") from exc

    def tag_local(elem) -> str:
        return elem.tag.rsplit("}", 1)[-1].lower()

    itens: list[dict[str, str]] = []
    for elem in raiz.iter():
        if tag_local(elem) not in ("item", "entry"):
            continue
        registro: dict[str, str] = {}
        for filho in elem:
            nome = tag_local(filho)
            if nome == "link":
                valor = (filho.get("href") or filho.text or "").strip()
            else:
                valor = (filho.text or "").strip()
            if not valor:
                continue
            if nome in registro:
                registro[nome] = registro[nome] + " | " + valor
            else:
                registro[nome] = valor
        if registro.get("title") or registro.get("link"):
            itens.append(registro)
    return itens


def limpar_html(bruto: str | None) -> str:
    """Converte HTML em texto legivel preservando quebras de linha e listas."""
    if not bruto:
        return ""
    texto = bruto
    texto = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", texto)
    texto = re.sub(r"(?i)<br\s*/?>", "\n", texto)
    texto = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|ul|ol|table|section)>", "\n", texto)
    texto = re.sub(r"(?i)<li[^>]*>", "\n- ", texto)
    texto = _TAG_RE.sub(" ", texto)
    texto = html.unescape(texto)
    texto = texto.replace(" ", " ").replace("�", "")
    texto = _WS_RE.sub(" ", texto)
    texto = "\n".join(linha.strip() for linha in texto.split("\n"))
    texto = _MULTINL_RE.sub("\n\n", texto)
    return texto.strip()


def normalizar(texto: str | None) -> str:
    """Minusculas sem acento, para comparacao de palavras-chave."""
    if not texto:
        return ""
    semacento = unicodedata.normalize("NFKD", texto)
    semacento = "".join(c for c in semacento if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", semacento.lower()).strip()


def tokenizar(texto: str | None) -> str:
    """Normaliza e troca qualquer pontuacao por espaco, com espaco nas pontas.

    Serve para comparar por palavra inteira usando busca de substring simples,
    que e rapida: procurar " it analyst " nao casa dentro de "credit analyst",
    e procurar " bh " nao casa dentro de "GmbH". Antes disso, uma vaga de
    analista de credito entrava como vaga de TI e uma vaga alema entrava como
    vaga de Belo Horizonte.

    O termo procurado tem de passar pela mesma funcao, para que "TCP/IP" e
    "tcp ip" virem a mesma coisa nos dois lados da comparacao.
    """
    return " " + re.sub(r"[^a-z0-9]+", " ", normalizar(texto)).strip() + " "


def chave_dedupe(titulo: str, empresa: str) -> str:
    """Chave estavel para detectar a mesma vaga republicada em fontes diferentes."""
    t = normalizar(titulo)
    t = re.sub(r"\b(remote|remoto|remota|home office|hibrido|hybrid|full[- ]time|"
               r"part[- ]time|m/f/d|m/w/d|h/f|pt|br|eu|us)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    e = re.sub(r"[^a-z0-9 ]", " ", normalizar(empresa))
    e = re.sub(r"\b(ltda|sa|s a|inc|llc|gmbh|bv|lda|unipessoal|group|holding|"
               r"tecnologia|technologies|technology|solutions|services|consulting)\b", " ", e)
    e = re.sub(r"\s+", " ", e).strip()
    return f"{t}::{e}"


_FORMATOS_DATA = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
    "%a, %d %b %Y %H:%M:%S %z",
    "%a, %d %b %Y %H:%M:%S %Z",
    "%a, %d %b %Y %H:%M:%S",
    "%d/%m/%Y",
    "%d-%m-%Y",
)


def converter_data(valor) -> datetime | None:
    """Tenta converter varios formatos de data em datetime com fuso UTC."""
    if valor in (None, "", 0):
        return None
    if isinstance(valor, (int, float)):
        try:
            return datetime.fromtimestamp(float(valor), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    texto = str(valor).strip()
    if not texto:
        return None
    if texto.isdigit() and len(texto) >= 9:
        try:
            return datetime.fromtimestamp(int(texto), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    texto = re.sub(r"\s+\(.*\)$", "", texto)
    texto = texto.replace("GMT", "+0000").replace("UTC", "+0000")
    for fmt in _FORMATOS_DATA:
        try:
            dt = datetime.strptime(texto, fmt)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    try:
        dt = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def agora_utc() -> datetime:
    return datetime.now(timezone.utc)


def dias_desde(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    delta = agora_utc() - dt
    return max(0, delta.days)


def recente(dt: datetime | None, dias: int) -> bool:
    """True se a data e desconhecida (nao descartamos) ou esta dentro da janela."""
    if dt is None:
        return True
    return dt >= agora_utc() - timedelta(days=dias)


def detectar_idioma(texto: str, padrao: str = "en") -> str:
    """Heuristica simples pt/en/es suficiente para escolher o idioma da carta.

    `padrao` e a resposta quando o texto nao permite decidir - um titulo solto,
    por exemplo, raramente contem as palavras-marca. Quem chama sabe mais que
    esta funcao nessa hora: uma vaga de BH sem descricao e em portugues, nao em
    ingles, e chutar "en" faria sair carta no idioma errado.
    """
    t = normalizar(texto)[:4000]
    if not t:
        return padrao
    marcadores = {
        "pt": (" que ", " para ", " com ", " nao ", " voce ", " sera ", " vaga ",
               " empresa ", " experiencia ", " conhecimento ", " atuacao ",
               " requisitos ", " beneficios ", " salario ", " equipe ", " das ",
               " nos ", " sao ", " tambem ", " atividades "),
        "es": (" que ", " para ", " con ", " los ", " las ", " una ", " del ",
               " trabajo ", " empresa ", " experiencia ", " conocimientos ",
               " requisitos ", " beneficios ", " equipo ", " nuestra "),
        "en": (" the ", " and ", " with ", " you ", " will ", " for ", " our ",
               " team ", " experience ", " requirements ", " benefits ",
               " skills ", " role ", " about ", " we are "),
    }
    pontos = {
        idioma: sum(t.count(m) for m in lista)
        for idioma, lista in marcadores.items()
    }
    # Palavras exclusivas desempatam pt vs es.
    pontos["pt"] += 3 * sum(t.count(m) for m in (" nao ", " voce ", " acao ", " sao ", "cao "))
    pontos["es"] += 3 * sum(t.count(m) for m in (" pero ", " desde ", " segun ", " ademas "))
    melhor = max(pontos, key=lambda k: pontos[k])
    return melhor if pontos[melhor] > 0 else padrao


def truncar(texto: str, limite: int) -> str:
    texto = (texto or "").strip()
    if len(texto) <= limite:
        return texto
    return texto[: limite - 1].rstrip() + "…"


def nome_arquivo_seguro(texto: str, limite: int = 70) -> str:
    base = normalizar(texto)
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return (base[:limite] or "vaga").strip("-")


def quote(valor: str) -> str:
    return urllib.parse.quote_plus(valor)
