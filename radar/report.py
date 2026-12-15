"""Painel do Radar de Vagas: um site autocontido, um e-mail e um Markdown.

Tres saidas, cada uma para um meio diferente:

  gerar_html        o painel completo (relatorios/ultimo.html). Abas, filtros,
                    graficos e quadro de candidaturas. Abre sem servidor e sem
                    internet: CSS e JS de radar/web/ sao embutidos no arquivo.
  gerar_email_html  versao enxuta para o corpo do e-mail. Cliente de e-mail
                    descarta JavaScript e quase todo CSS moderno, por isso o
                    painel nao serve como mensagem: aqui e tabela e estilo
                    em linha, que e o que Outlook e Gmail renderizam.
  gerar_markdown    texto puro, para o console e para o corpo alternativo.

Os graficos sao gerados aqui, no Python, e chegam prontos no HTML. O
JavaScript so acrescenta interacao - com ele desligado o relatorio continua
inteiro. Eles sao HTML e CSS, com SVG apenas para as linhas, para que os
rotulos fiquem em pixels reais e nao encolham quando o cartao estreita.

A paleta de series passou pelo validador do projeto (banda de luminosidade,
piso de croma, separacao para daltonismo e contraste). No modo claro quatro
das cinco cores ficam abaixo de 3:1 contra o branco, por isso todo grafico
traz rotulo visivel e uma tabela equivalente: a cor nunca e o unico canal.
"""

from __future__ import annotations

import html
import json
import math
import re
from datetime import datetime
from pathlib import Path

from .config import PASTA_RELATORIOS, Config
from .deeplinks import montar as montar_deeplinks
from .model import EMPRESA_DESCONHECIDA, Vaga
from .util import normalizar

PASTA_WEB = Path(__file__).resolve().parent / "web"

# A ordem e fixa: a cor acompanha a regiao, nunca a posicao no ranking.
# Aba que o painel mostra quando a URL vem sem ancora. O id e o do
# <section class="painel"> escrito aqui mesmo: "vagas", e nao "aba-vagas",
# que e o id do botao. Quem abre o navegador acrescenta "#vagas", senao o
# painel cai no resumo - que e o primeiro painel do documento.
ABA_INICIAL = "vagas"

ORDEM_REGIAO = ["local", "portugal", "remoto", "brasil", "outros"]
ROTULO_REGIAO = {
    "local": "Região de BH",
    "portugal": "Portugal",
    "remoto": "Remoto",
    "brasil": "Resto do Brasil",
    "outros": "Outro local",
}
COR_REGIAO = {
    "local": "var(--s1)", "portugal": "var(--s2)", "remoto": "var(--s3)",
    "brasil": "var(--s4)", "outros": "var(--s5)",
}
# Slot 4 (amarelo) pede tinta escura quando o rotulo fica dentro do bloco.
TINTA_ESCURA = {"brasil"}

# As tres cidades que interessam de perto, para filtrar uma a uma. A regiao
# "local" ja cobre toda a grande BH; isto separa as principais dentro dela.
# A ordem importa: a mais especifica primeiro, para um anuncio de Betim que
# cite "regiao de Belo Horizonte" cair em Betim.
CIDADES = (
    ("betim", "Betim", (r"\bbetim\b",)),
    ("contagem", "Contagem", (r"\bcontagem\b",)),
    ("belo-horizonte", "Belo Horizonte", (r"\bbelo horizonte\b", r"\bbh\b")),
)
# Na tela a ordem e outra: a de quem le, nao a de quem casa o texto.
ORDEM_CIDADES = ("belo-horizonte", "betim", "contagem")


def _cidade(vaga: Vaga) -> tuple[str, str]:
    """Chave e rotulo da cidade do anuncio, ou ('', '') se nao for uma delas.

    Olha primeiro o campo de localizacao, que e o que a fonte afirma, e so
    depois o titulo, onde a cidade costuma vir solta ("Analista - Betim").
    """
    for campo in (vaga.local, vaga.titulo):
        alvo = normalizar(campo)
        if not alvo:
            continue
        for chave, rotulo, padroes in CIDADES:
            if any(re.search(p, alvo) for p in padroes):
                return chave, rotulo
    return "", ""


ROTULO_MODALIDADE = {
    "remoto": "Remoto", "hibrido": "Híbrido", "presencial": "Presencial",
    "indefinido": "Modalidade não informada",
}
ORDEM_MODALIDADE = ["remoto", "hibrido", "presencial", "indefinido"]

PIPELINE = [
    ("pacote_gerado", "Pacote pronto", "var(--marca)",
     "Carta e respostas já geradas. Falta revisar e enviar."),
    ("candidatado", "Candidatura enviada", "var(--bom)",
     "Você marcou como enviada pelo comando candidatei."),
    ("nova", "No radar", "var(--tinta-3)",
     "Entrou no relatório e ainda não tem pacote."),
    ("descartada", "Descartada", "var(--linha-2)",
     "Marcadas por você com o comando descartar."),
]

COR_SERIE_HIST = [("aprovadas", "Compatíveis", "var(--s1)"),
                  ("novas", "Novas", "var(--s2)")]


# --------------------------------------------------------------- utilidades

def _ativo(nome: str) -> str:
    """Le um arquivo de radar/web/ para embutir no HTML."""
    caminho = PASTA_WEB / nome
    try:
        return caminho.read_text(encoding="utf-8")
    except OSError:
        return f"/* {nome} nao encontrado em {PASTA_WEB} */"


def _e(texto) -> str:
    return html.escape(str(texto if texto is not None else ""))


def _dica(rotulo: str, linhas: list[dict]) -> str:
    """Atributos de dica. O mesmo valor esta sempre na tabela equivalente."""
    return (f'data-rot="{_e(rotulo)}" '
            f'data-linhas="{_e(json.dumps(linhas, ensure_ascii=False))}"')


def _teto(valor: float) -> int:
    """Teto redondo para o eixo, para os rotulos sairem em numeros limpos."""
    if valor <= 0:
        return 1
    expoente = math.floor(math.log10(valor))
    base = 10 ** expoente
    for passo in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if valor <= passo * base:
            return max(1, int(round(passo * base)))
    return int(10 * base)


def _ticks(teto: int) -> list[int]:
    """Prefere 4 divisoes; cai para 2 se 4 nao der numeros inteiros."""
    for divisoes in (4, 2):
        if teto % divisoes == 0:
            passo = teto // divisoes
            return [passo * i for i in range(divisoes + 1)]
    return [0, teto]


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _tabela(cabecalho: list[str], linhas: list[list[str]], legenda: str) -> str:
    """Tabela equivalente de um grafico: todo valor alcancavel sem hover."""
    classe_n = ' class="n"'
    ths = "".join("<th" + (classe_n if i else "") + f">{_e(c)}</th>"
                  for i, c in enumerate(cabecalho))
    trs = ""
    for linha in linhas:
        tds = "".join("<td" + (classe_n if i else "") + f">{c}</td>"
                      for i, c in enumerate(linha))
        trs += f"<tr>{tds}</tr>"
    return (f'<details class="tabela-twin"><summary>{_e(legenda)}</summary>'
            f'<table class="dados"><thead><tr>{ths}</tr></thead>'
            f"<tbody>{trs}</tbody></table></details>")


# ------------------------------------------------------------------ graficos

def _grafico_historico(historico: list[dict]) -> str:
    """Linha: vagas compativeis e novas por execucao, num unico eixo.

    'Anuncios lidos' fica de fora de proposito: milhares contra dezenas no
    mesmo plano exigiria dois eixos, que inventam correlacao. Ele aparece como
    indicador com faisca propria.
    """
    titulo = ('<div class="grafico-cabeca"><h3>Histórico das execuções</h3>'
              "<p>Vagas compatíveis e novas em cada rodada do radar.</p></div>")

    if len(historico) < 2:
        return (f'<section class="grafico largo">{titulo}'
                '<div class="vazio">O histórico aparece a partir da segunda '
                "execução. A tarefa diária preenche este gráfico sozinha.</div>"
                "</section>")

    pontos = historico[-30:]
    n = len(pontos)
    maximo = max(max(p.get("aprovadas") or 0, p.get("novas") or 0) for p in pontos)
    teto = _teto(maximo)
    ticks = _ticks(teto)

    def pos_x(i: int) -> float:
        return 0.0 if n == 1 else i * 100.0 / (n - 1)

    def pos_y(valor: int) -> float:
        return (1 - (valor or 0) / teto) * 100.0

    def _quando(p: dict) -> datetime | None:
        """Horario local. O banco grava em UTC e a rodada atual chega local:
        astimezone() acerta os dois para o fuso da maquina."""
        try:
            return datetime.fromisoformat(p["quando"]).astimezone()
        except (ValueError, KeyError, TypeError):
            return None

    # Varias rodadas no mesmo dia (o que acontece sempre que se roda a mao)
    # deixariam o eixo com o mesmo "08/12" repetido: nesse caso, a hora.
    datas = {d.date() for d in (_quando(p) for p in pontos) if d}
    formato = "%d/%m" if len(datas) > 1 else "%H:%M"

    def rotulo_data(p: dict) -> str:
        d = _quando(p)
        return d.strftime(formato) if d else "?"

    def rotulo_completo(p: dict) -> str:
        d = _quando(p)
        return d.strftime("%d/%m às %H:%M") if d else "data desconhecida"

    # SVG so com as linhas, em espaco percentual: o traco nao distorce
    # (vector-effect) e nenhum texto mora dentro do desenho.
    caminhos = ""
    for campo, _nome, cor in COR_SERIE_HIST:
        d = " ".join(
            f"{'M' if i == 0 else 'L'}{pos_x(i):.3f},{pos_y(p.get(campo) or 0):.3f}"
            for i, p in enumerate(pontos))
        if campo == "aprovadas":
            caminhos += (f'<path class="serie-area" fill="{cor}" '
                         f'd="{d} L100,100 L0,100 Z"></path>')
        caminhos += f'<path class="serie-linha" stroke="{cor}" d="{d}"></path>'

    grades = "".join(
        f'<div class="grade-h{" base" if t == 0 else ""}" style="top:{pos_y(t):.3f}%">'
        f'<span class="grade-rot">{_fmt(t)}</span></div>'
        for t in ticks)

    marcas = ""
    for campo, nome, cor in COR_SERIE_HIST:
        for i, p in enumerate(pontos):
            marcas += (f'<span class="pt-serie" aria-hidden="true" '
                       f'style="left:{pos_x(i):.3f}%;top:{pos_y(p.get(campo) or 0):.3f}%;'
                       f'background:{cor}"></span>')

    # Rotulo direto na ponta - mas so se as duas series nao colidirem ali.
    ultimo = pontos[-1]
    y_apr, y_nov = pos_y(ultimo.get("aprovadas") or 0), pos_y(ultimo.get("novas") or 0)
    if abs(y_apr - y_nov) >= 11:
        for campo, _nome, cor in COR_SERIE_HIST:
            marcas += (f'<span class="rot-fim" style="left:100%;'
                       f'top:{pos_y(ultimo.get(campo) or 0):.3f}%">'
                       f"{_fmt(ultimo.get(campo) or 0)}</span>")

    largura_fatia = 100.0 / max(1, n - 1) if n > 1 else 100.0
    fatias = ""
    for i, p in enumerate(pontos):
        linhas = [{"n": nome, "v": _fmt(p.get(campo) or 0), "c": cor}
                  for campo, nome, cor in COR_SERIE_HIST]
        linhas.append({"n": "Anúncios lidos", "v": _fmt(p.get("coletadas") or 0),
                       "c": "var(--tinta-3)"})
        # As fatias das pontas valem meia largura e ficam ancoradas para
        # dentro: uma fatia centrada na borda empurraria a pagina para o lado.
        if i == 0:
            estilo = f"left:0;width:{largura_fatia / 2:.3f}%;transform:none"
        elif i == n - 1:
            estilo = (f"left:100%;width:{largura_fatia / 2:.3f}%;"
                      "transform:translateX(-100%)")
        else:
            estilo = f"left:{pos_x(i):.3f}%;width:{largura_fatia:.3f}%"
        fatias += (f'<button type="button" class="fatia" tabindex="0" '
                   f'style="{estilo}" {_dica(rotulo_completo(p), linhas)} '
                   f'aria-label="{_e(rotulo_completo(p))}: '
                   f'{p.get("aprovadas") or 0} compatíveis, '
                   f'{p.get("novas") or 0} novas"></button>')

    # No maximo 7 rotulos no eixo x, para nao colidirem.
    passo_rot = max(1, math.ceil(n / 7))
    indices = sorted(set(list(range(0, n, passo_rot)) + [n - 1]))
    rotulos = ""
    for i in indices:
        if i == 0:
            estilo = "left:0"
        elif i == n - 1:
            estilo = "left:100%;transform:translateX(-100%)"
        else:
            estilo = f"left:{pos_x(i):.3f}%;transform:translateX(-50%)"
        rotulos += f'<span style="{estilo}">{rotulo_data(pontos[i])}</span>'

    legenda = "".join(
        f'<span class="legenda-item"><span class="legenda-chave linha" '
        f'style="background:{cor}"></span>{_e(nome)}</span>'
        for _campo, nome, cor in COR_SERIE_HIST)

    tabela = _tabela(
        ["Execução", "Compatíveis", "Novas", "Anúncios lidos"],
        [[rotulo_completo(p), _fmt(p.get("aprovadas") or 0), _fmt(p.get("novas") or 0),
          _fmt(p.get("coletadas") or 0)] for p in reversed(pontos)],
        "Ver os números em tabela")

    return f"""<section class="grafico largo">{titulo}
  <div class="grafico-corpo">
    <div class="plot-wrap">
      <div class="plot">
        <svg class="plot-svg" viewBox="0 0 100 100" preserveAspectRatio="none"
             aria-hidden="true" focusable="false">{caminhos}</svg>
        {grades}{marcas}{fatias}
      </div>
      <div class="rot-x">{rotulos}</div>
    </div>
  </div>
  <div class="legenda">{legenda}</div>
  {tabela}
</section>"""


def _grafico_notas(vagas: list[Vaga]) -> str:
    """Colunas: quantas vagas em cada faixa de nota. Uma serie, uma cor."""
    faixas = [(40, 49), (50, 59), (60, 69), (70, 79), (80, 89), (90, 100)]
    contagem = []
    for piso, topo in faixas:
        contagem.append(sum(1 for v in vagas if piso <= v.nota <= topo))

    titulo = ('<div class="grafico-cabeca"><h3>Distribuição das notas</h3>'
              "<p>Quantas vagas em cada faixa de compatibilidade.</p></div>")
    if not any(contagem):
        return (f'<section class="grafico">{titulo}'
                '<div class="vazio">Nenhuma vaga pontuada nesta execução.</div>'
                "</section>")

    maximo = max(contagem)
    teto = _teto(maximo)
    maior = contagem.index(maximo)

    colunas = ""
    for i, ((piso, topo), n) in enumerate(zip(faixas, contagem)):
        altura = (n / teto) * 100 if teto else 0
        rot = f"{piso}–{topo}"
        # Rotulo direto so na coluna mais alta: numero em toda barra nao se le.
        valor = f'<span class="col-valor">{n}</span>' if i == maior and n else ""
        colunas += (
            f'<button type="button" class="col-slot{" zero" if not n else ""}" '
            f'tabindex="0" {_dica("Nota " + rot, [{"n": "Vagas", "v": str(n), "c": "var(--s1)"}])} '
            f'aria-label="Nota {rot}: {n} vaga{"s" if n != 1 else ""}">'
            f'{valor}<span class="col-barra" style="height:{altura:.2f}%"></span>'
            f"</button>")

    rotulos = "".join(f"<span>{p}–{t}</span>" for p, t in faixas)
    grades = "".join(
        f'<div class="grade-h{" base" if t == 0 else ""}" '
        f'style="top:{(1 - t / teto) * 100:.3f}%">'
        f'<span class="grade-rot">{t}</span></div>'
        for t in _ticks(teto))

    tabela = _tabela(
        ["Faixa de nota", "Vagas"],
        [[f"{p}–{t}", str(n)] for (p, t), n in zip(faixas, contagem)],
        "Ver os números em tabela")

    return f"""<section class="grafico">{titulo}
  <div class="grafico-corpo">
    <div class="plot-wrap">
      <div class="plot" style="height:156px">{grades}
        <div class="colunas" style="position:absolute;inset:0">{colunas}</div>
      </div>
      <div class="rot-col">{rotulos}</div>
    </div>
  </div>
  {tabela}
</section>"""


def _composicao_regiao(vagas: list[Vaga]) -> str:
    """Barra segmentada: um todo (as vagas de hoje) repartido por regiao."""
    titulo = ('<div class="grafico-cabeca"><h3>Composição por região</h3>'
              "<p>De onde vêm as vagas desta execução.</p></div>")
    total = len(vagas)
    if not total:
        return (f'<section class="grafico">{titulo}'
                '<div class="vazio">Sem vagas para repartir.</div></section>')

    contagem = {r: sum(1 for v in vagas if v.regiao == r) for r in ORDEM_REGIAO}
    outras = total - sum(contagem.values())
    if outras:
        contagem["outros"] = contagem.get("outros", 0) + outras

    blocos, itens_legenda, linhas_tabela = "", "", []
    for regiao in ORDEM_REGIAO:
        n = contagem.get(regiao, 0)
        if not n:
            continue
        share = n * 100.0 / total
        rotulo = ROTULO_REGIAO[regiao]
        # Rotulo dentro do bloco so quando cabe com folga; nunca cortado.
        dentro = (f'<span class="seg-rotulo">{share:.0f}%</span>'
                  if share >= 9 else "")
        classe = " tinta-escura" if regiao in TINTA_ESCURA else ""
        blocos += (
            f'<div class="seg{classe}" tabindex="0" role="img" '
            f'style="flex:{n};background:{COR_REGIAO[regiao]}" '
            f'{_dica(rotulo, [{"n": "Vagas", "v": f"{n} ({share:.0f}%)", "c": COR_REGIAO[regiao]}])} '
            f'aria-label="{_e(rotulo)}: {n} de {total} vagas, {share:.0f}%">'
            f"{dentro}</div>")
        itens_legenda += (
            f'<span class="legenda-item"><span class="legenda-chave" '
            f'style="background:{COR_REGIAO[regiao]}"></span>{_e(rotulo)}</span>')
        linhas_tabela.append([f'<span class="chave-cor" style="background:'
                              f'{COR_REGIAO[regiao]}"></span>{_e(rotulo)}',
                              str(n), f"{share:.0f}%"])

    tabela = _tabela(["Região", "Vagas", "Participação"], linhas_tabela,
                     "Ver os números em tabela")

    return f"""<section class="grafico">{titulo}
  <div class="composicao">
    <div class="segmentada">{blocos}</div>
  </div>
  <div class="legenda">{itens_legenda}</div>
  {tabela}
</section>"""


def _faisca(valores: list[int]) -> str:
    """Faisca de 12 pontos para um indicador. Sem eixo, sem rotulo."""
    serie = [v or 0 for v in valores][-12:]
    if len(serie) < 2:
        return ""
    alto = max(serie) or 1
    passo = 100.0 / (len(serie) - 1)
    d = " ".join(f"{'M' if i == 0 else 'L'}{i * passo:.2f},"
                 f"{(1 - v / alto) * 100:.2f}" for i, v in enumerate(serie))
    return (f'<svg class="faisca" viewBox="0 0 100 100" preserveAspectRatio="none" '
            f'aria-hidden="true" focusable="false">'
            f'<path class="serie-linha" stroke="var(--tinta-3)" d="{d}"></path>'
            f'</svg>')


# -------------------------------------------------------------------- blocos

# ----------------------------------------------------- salario comparavel
# O salario chega como texto livre, em formato diferente em cada fonte:
#   "$25k - $35k"     "USD 80.000 - 97.000/ano"       "R$ 4.500/mes"
#   "$50-$75 /hour"   "USD 109.600 - 149.625 annual"  "EUR 50000 - 67000/ano"
# Para filtrar, tiramos o MENOR valor da faixa e levamos para base anual.
# Nada e convertido entre moedas: isso exigiria a cotacao do dia, que ficaria
# velha dentro do arquivo e mentiria em silencio. O numero comparado esta
# sempre na moeda da propria vaga, e o filtro avisa isso.

_MOEDAS = (("r$", "BRL"), ("brl", "BRL"), ("us$", "USD"), ("usd", "USD"),
           ("eur", "EUR"), ("€", "EUR"), ("gbp", "GBP"), ("£", "GBP"),
           ("$", "USD"))

# Fatores para anualizar: 2080 h = 40 h x 52 semanas; 260 dias uteis.
_PERIODOS = ((("/h", "hora", "hour", "hourly", " hr"), 2080),
             (("dia", "day", "daily"), 260),
             (("semana", "week", "weekly"), 52),
             (("mes", "mês", "month", "monthly", "mensal", "/mo"), 12),
             (("ano", "anual", "year", "yearly", "annual"), 1))

_NUMERO = re.compile(r"(\d[\d.,]*)\s*(k|mil)?", re.IGNORECASE)


def _valor_numerico(bruto: str, sufixo: str) -> float:
    """'80.000' -> 80000 ; '1,5k' -> 1500 ; '149.625' -> 149625."""
    decimal = re.fullmatch(r"(\d+)[.,](\d{1,2})", bruto)
    valor = (float(f"{decimal.group(1)}.{decimal.group(2)}") if decimal
             else float(re.sub(r"[.,]", "", bruto) or 0))
    return valor * 1000 if sufixo else valor


def _salario_anual(texto: str) -> tuple[int, str]:
    """Menor valor da faixa em base anual, e a moeda. (0, '') quando nao da."""
    if not texto or not texto.strip():
        return 0, ""
    baixo = texto.lower()

    moeda, posicao = "", len(baixo) + 1
    for marca, codigo in _MOEDAS:
        i = baixo.find(marca)
        if 0 <= i < posicao:          # vale a primeira moeda citada
            moeda, posicao = codigo, i
    if not moeda:
        # Fontes citam moedas que nao estao na lista (PLN, PHP, MXV...).
        # Qualquer codigo de tres letras maiusculas antes do numero serve.
        iso = re.match(r"\s*([A-Z]{3})\b", texto)
        if iso:
            moeda = iso.group(1)

    fator = 0
    for marcas, f in _PERIODOS:
        if any(m in baixo for m in marcas):
            fator = f
            break

    for bruto, sufixo in _NUMERO.findall(texto):
        valor = _valor_numerico(bruto, sufixo)
        if valor <= 0:
            continue
        if not fator:
            # Sem periodo escrito, so da para supor base anual se o numero for
            # grande. "$50" solto pode ser hora, dia ou milhar: nao chutamos.
            if valor < 1000:
                return 0, moeda
            fator = 1
        return int(round(valor * fator)), moeda
    return 0, moeda


def _tile(rotulo: str, valor, nota: str, classe: str = "", extra: str = "") -> str:
    return (f'<div class="tile {classe}"><span class="tile-rotulo">{_e(rotulo)}</span>'
            f'<span class="tile-valor">{_e(valor)}</span>'
            f'<span class="tile-nota">{_e(nota)}</span>{extra}</div>')


def _cartao_vaga(vaga: Vaga, nova: bool, pasta: Path | None,
                 situacao: str = "nova") -> str:
    classe = {"candidatar_ja": "cat-ja", "avaliar": "cat-av"}.get(vaga.categoria, "cat-mo")
    anel = "n-alta" if vaga.nota >= 70 else "n-media" if vaga.nota >= 55 else "n-baixa"
    if situacao in ("candidatado", "descartada"):
        classe += " resolvida"

    chips = []
    if situacao == "candidatado":
        chips.append('<span class="chip enviada">ENVIADA</span>')
    elif situacao == "descartada":
        chips.append('<span class="chip descartada">DESCARTADA</span>')
    elif nova:
        chips.append('<span class="chip nova">NOVA</span>')
    rot_regiao = ROTULO_REGIAO.get(vaga.regiao, vaga.regiao)
    rot_modal = ROTULO_MODALIDADE.get(vaga.modalidade, vaga.modalidade)
    chips.append(f'<span class="chip"><span class="pt" style="background:'
                 f'{COR_REGIAO.get(vaga.regiao, "var(--tinta-3)")}"></span>'
                 f"{_e(rot_regiao)}</span>")
    # Vaga remota cai na regiao "Remoto" e na modalidade "Remoto": um chip basta.
    if rot_modal != rot_regiao:
        chips.append(f'<span class="chip">{_e(rot_modal)}</span>')
    chips.append(f'<span class="chip">{_e(vaga.fonte)}</span>')
    chips.append(f'<span class="chip">{_e(vaga.data_texto)}</span>')
    cidade_chave, cidade_rotulo = _cidade(vaga)
    sal_anual, sal_moeda = _salario_anual(vaga.salario)
    if vaga.salario:
        if sal_anual:
            num = f"{sal_anual:,}".replace(",", ".")
            dica_sal = f"No filtro vale {num} {sal_moeda}/ano".strip()
        else:
            dica_sal = "Valor não interpretado: entra só em “Informado”"
        chips.append(f'<span class="chip" title="{_e(dica_sal)}">'
                     f"{_e(vaga.salario)}</span>")
    if vaga.idioma == "en":
        chips.append('<span class="chip">anúncio em inglês</span>')

    porques = "".join(
        f'<p class="porque"><span class="ic" aria-hidden="true">+</span>'
        f"<span>{_e(m)}</span></p>" for m in vaga.motivos[:4])
    alertas = "".join(
        f'<p class="alerta"><span class="ic" aria-hidden="true">!</span>'
        f"<span>{_e(a)}</span></p>" for a in vaga.alertas[:3])

    acoes = [f'<a class="btn primario" href="{_e(vaga.url)}" target="_blank" '
             f'rel="noopener">Abrir o anúncio</a>']
    if pasta:
        acoes.append(f'<a class="btn" href="{_e(pasta.as_uri())}">Pacote</a>')
        acoes.append(f'<a class="btn" href="{_e((pasta / "carta.txt").as_uri())}">Carta</a>')
    acoes.append(
        f'<button type="button" class="btn" '
        f'data-copiar=\'python radar.py candidatei "{_e(vaga.url)}"\' '
        f'data-aviso="Comando copiado. Cole no PowerShell para marcar como enviada.">'
        f"Marquei como enviada</button>")

    empresa = "" if vaga.empresa == EMPRESA_DESCONHECIDA else vaga.empresa
    linha_emp = _e(empresa) or "<i>empresa não informada</i>"
    if vaga.local:
        linha_emp += f'<span class="sep">·</span>{_e(vaga.local)}'

    busca = f"{vaga.titulo} {vaga.empresa} {vaga.local} {vaga.fonte}".lower()
    resumo = (f'<p class="vaga-resumo">{_e(vaga.resumo)}</p>' if vaga.resumo else "")

    return f"""<article class="vaga {classe}" data-regiao="{_e(vaga.regiao)}"
  data-categoria="{_e(vaga.categoria)}" data-modalidade="{_e(vaga.modalidade)}"
  data-situacao="{_e(situacao)}" data-nova="{'1' if nova else '0'}"
  data-nota="{vaga.nota}" data-busca="{_e(busca)}"
  data-salario="{sal_anual}" data-tem-salario="{'1' if vaga.salario.strip() else '0'}"
  data-cidade="{_e(cidade_chave)}">
  <div class="anel {anel}" style="--p:{min(100, max(0, vaga.nota))}" role="img"
       aria-label="Nota {vaga.nota} de 100">
    <span class="anel-num">{vaga.nota}</span>
    <span class="anel-de">de 100</span>
  </div>
  <div>
    <div class="vaga-cabeca">
      <div>
        <h3><a href="{_e(vaga.url)}" target="_blank" rel="noopener">{_e(vaga.titulo)}</a></h3>
        <p class="vaga-empresa">{linha_emp}</p>
      </div>
    </div>
    <div class="chips">{''.join(chips)}</div>
    <div class="porques">{porques}{alertas}</div>
    {resumo}
    <div class="acoes">{''.join(acoes)}</div>
  </div>
</article>"""


def _secao_vagas(id_grupo: str, titulo: str, subtitulo: str, vagas: list[Vaga],
                 novas: set[str], pacotes: dict[str, Path], vazio: str,
                 situacoes: dict[str, str] | None = None) -> str:
    situacoes = situacoes or {}
    if not vagas:
        return (f'<section data-grupo="{_e(id_grupo)}">'
                f'<div class="secao-titulo"><h2>{_e(titulo)}</h2></div>'
                f'<p class="secao-sub">{_e(subtitulo)}</p>'
                f'<div class="vazio">{_e(vazio)}</div></section>')
    cartoes = "".join(
        _cartao_vaga(v, v.chave in novas, pacotes.get(v.url),
                     situacoes.get(v.url, "nova"))
        for v in vagas)
    plural = "s" if len(vagas) != 1 else ""
    return f"""<section data-grupo="{_e(id_grupo)}">
  <div class="secao-titulo"><h2>{_e(titulo)}</h2>
    <span class="selo contador">{len(vagas)} vaga{plural}</span></div>
  <p class="secao-sub">{_e(subtitulo)}</p>
  <div class="lista-vagas">{cartoes}</div>
  <div class="vazio sem-resultado" hidden>Nenhuma vaga desta faixa passa pelos
  filtros atuais.</div>
</section>"""


def _painel_candidaturas(pipeline: dict[str, list[dict]]) -> str:
    colunas = ""
    for status, rotulo, cor, nota in PIPELINE:
        itens = pipeline.get(status, [])
        corpo = ""
        for it in itens:
            empresa = it.get("empresa") or ""
            if empresa == EMPRESA_DESCONHECIDA:
                empresa = "empresa não informada"
            pasta = it.get("pasta_pacote")
            link_pasta = ""
            if pasta:
                try:
                    uri = Path(pasta).as_uri()
                    link_pasta = f' · <a href="{_e(uri)}">pasta</a>'
                except (ValueError, OSError):
                    link_pasta = ""
            corpo += f"""<div class="item">
  <div class="item-topo"><span class="item-nota num">{it.get('nota', 0)}</span>
    <a href="{_e(it.get('url', ''))}" target="_blank" rel="noopener">{_e(it.get('titulo', ''))}</a></div>
  <span class="item-meta">{_e(empresa)}{link_pasta}</span>
</div>"""
        if not itens:
            corpo = ('<div class="vazio" style="padding:14px;font-size:12.5px">'
                     "Nada aqui ainda.</div>")
        colunas += f"""<section class="coluna">
  <div class="coluna-cabeca"><span class="ponto-st" style="background:{cor}"></span>
    <h3>{_e(rotulo)}</h3><span class="qt num">{len(itens)}</span></div>
  <p class="coluna-nota">{_e(nota)}</p>
  <div class="coluna-itens">{corpo}</div>
</section>"""

    return f"""<div class="secao-titulo"><h2>Candidaturas</h2></div>
<p class="secao-sub">O histórico completo, direto do banco local. Para mover uma
vaga de coluna, rode <code>python radar.py candidatei "URL"</code> ou
<code>python radar.py descartar "URL"</code> — o botão
<b>Marquei como enviada</b> em cada vaga copia o comando pronto.</p>
<div class="quadro">{colunas}</div>"""


def _painel_buscas(cfg: Config) -> str:
    grupos = ""
    for grupo in montar_deeplinks(cfg):
        links = "".join(
            f'<a href="{_e(u)}" target="_blank" rel="noopener">{_e(t)}</a>'
            for t, u in grupo["links"])
        grupos += f"""<details class="acordeao">
  <summary>{_e(grupo['titulo'])}<span class="selo">{len(grupo['links'])} buscas</span></summary>
  <div class="acordeao-corpo"><p class="secao-sub">{_e(grupo['nota'])}</p>
  <div class="links-grade">{links}</div></div>
</details>"""
    return f"""<div class="secao-titulo"><h2>Buscas prontas</h2></div>
<p class="secao-sub">LinkedIn, Indeed, Gupy, Catho e os portais portugueses não
permitem consulta automatizada ao acervo — respeitar isso é o que mantém a sua
conta em segurança. Os links abaixo abrem a busca com cargo, região, modalidade
e data já filtrados: é um clique por lista, sem robô no meio.</p>
{grupos}"""


def _painel_fontes(situacao: dict[str, str], por_fonte: list[tuple[str, int]]) -> str:
    linhas = ""
    for nome, texto in situacao.items():
        if texto.startswith("ERRO"):
            classe, rotulo = "erro", "erro"
        elif "desligada" in texto:
            classe, rotulo = "off", "desligada"
        else:
            classe, rotulo = "ok", "respondeu"
        linhas += (f"<tr><td>{_e(nome)}</td>"
                   f'<td><span class="estado-fonte {classe}">'
                   f'<span class="ponto-st"></span>{rotulo}</span></td>'
                   f"<td>{_e(texto)}</td></tr>")

    acumulado = "".join(
        f'<tr><td>{_e(n)}</td><td class="n">{_fmt(q)}</td></tr>'
        for n, q in por_fonte)

    return f"""<div class="secao-titulo"><h2>Fontes</h2></div>
<p class="secao-sub">Fonte com erro normalmente volta sozinha na execução
seguinte. Fonte desligada espera uma chave no <code>config.json</code>, e
nenhuma delas tem preço verificado.</p>
<div class="graficos">
  <section class="grafico">
    <div class="grafico-cabeca"><h3>Nesta execução</h3>
    <p>O que cada fonte respondeu agora.</p></div>
    <table class="dados"><thead><tr><th>Fonte</th><th>Estado</th><th>Detalhe</th>
    </tr></thead><tbody>{linhas}</tbody></table>
  </section>
  <section class="grafico">
    <div class="grafico-cabeca"><h3>Acumulado no histórico</h3>
    <p>Vagas já guardadas por fonte, desde a primeira execução.</p></div>
    <table class="dados"><thead><tr><th>Fonte</th><th>Vagas</th></tr></thead>
    <tbody>{acumulado or '<tr><td colspan="2">Sem histórico ainda.</td></tr>'}</tbody></table>
  </section>
</div>"""


# --------------------------------------------------------------------- painel

RADAR_SVG = """<svg class="radar" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
<defs><linearGradient id="varre-g" x1="0" y1="0" x2="1" y2="0">
<stop offset="0" stop-color="var(--marca)" stop-opacity=".55"/>
<stop offset="1" stop-color="var(--marca)" stop-opacity="0"/></linearGradient></defs>
<circle class="anel-r" cx="24" cy="24" r="21"/><circle class="anel-r" cx="24" cy="24" r="14"/>
<circle class="anel-r" cx="24" cy="24" r="7"/>
<line class="cruz" x1="24" y1="3" x2="24" y2="45"/><line class="cruz" x1="3" y1="24" x2="45" y2="24"/>
<path class="varre" d="M24 24 L45 24 A21 21 0 0 0 31 4.6 Z"/>
<circle class="ponto" cx="33" cy="16" r="2"/>
<circle class="ponto p2" cx="15" cy="31" r="2"/></svg>"""

ICONE_SOL = ('<svg class="sol" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
             '<circle cx="12" cy="12" r="4.2"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2'
             'M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4"/></svg>')
ICONE_LUA = ('<svg class="lua" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
             '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a6.8 6.8 0 0 0 10.5 10.5z"/></svg>')
ICONE_IMPRIMIR = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                  'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
                  '<path d="M7 9V3h10v6M7 19H5a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h14'
                  'a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M7 15h10v6H7z"/></svg>')
ICONE_LUPA = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
              'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
              '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>')


def gerar_html(vagas: list[Vaga], novas: list[Vaga], situacao: dict[str, str],
               pacotes: list[tuple[Vaga, Path]], cfg: Config,
               total_coletado: int, extra: dict | None = None) -> Path:
    """Monta o painel completo e grava relatorios/ultimo.html."""
    extra = extra or {}
    historico = extra.get("historico") or []
    pipeline = extra.get("pipeline") or {}
    por_fonte = extra.get("por_fonte") or []

    agora = datetime.now()
    novas_chaves = {v.chave for v in novas}
    mapa_pacotes = {v.url: p for v, p in pacotes}

    ja = [v for v in vagas if v.categoria == "candidatar_ja"]
    av = [v for v in vagas if v.categoria == "avaliar"]
    mo = [v for v in vagas if v.categoria == "monitorar"]
    por_regiao = {r: sum(1 for v in vagas if v.regiao == r) for r in ORDEM_REGIAO}

    corte = cfg.get_path("busca.nota_candidatar_ja", 70)
    fontes_ok = sum(1 for t in situacao.values()
                    if not t.startswith("ERRO") and "desligada" not in t)
    fontes_erro = sum(1 for t in situacao.values() if t.startswith("ERRO"))
    enviadas = len(pipeline.get("candidatado", []))
    prontos = len(pipeline.get("pacote_gerado", []))

    # delta do hero: compara com a execucao anterior (a atual ainda nao foi gravada)
    anterior = historico[-1].get("aprovadas") if historico else None
    if anterior is None:
        delta_html = '<span class="hero-delta igual">primeira execução</span>'
    else:
        d = len(vagas) - (anterior or 0)
        if d > 0:
            delta_html = f'<span class="hero-delta sobe">+{d} vs. rodada anterior</span>'
        elif d < 0:
            delta_html = f'<span class="hero-delta desce">{d} vs. rodada anterior</span>'
        else:
            delta_html = '<span class="hero-delta igual">igual à rodada anterior</span>'

    if ja:
        hero_nota = (f"{len(ja)} passaram da nota {corte} e já têm pacote de "
                     "candidatura gerado: carta, respostas e link do anúncio na "
                     "pasta <code>candidaturas</code>.")
    elif av:
        hero_nota = ("Nenhuma passou da nota de corte hoje, mas há vagas na faixa "
                     "de avaliar. Vale dar uma olhada antes de descartar.")
    else:
        hero_nota = ("Nada passou do corte hoje. Acontece — as buscas prontas na "
                     "aba <b>Buscas</b> cobrem os portais que o robô não lê.")

    hero = f"""<section class="hero">
  <div class="hero-grade">
    <div>
      <p class="hero-rotulo">Execução de {agora.strftime('%d/%m/%Y às %H:%M')}</p>
      <h1 class="hero-figura"><span data-contar="{len(vagas)}">{len(vagas)}</span>
        <small>vagas compatíveis com o seu perfil</small></h1>
      <p style="margin:var(--e-3) 0 0">{delta_html}</p>
      <p class="hero-nota">{hero_nota}</p>
      <div class="hero-meta">
        <span><b>{_fmt(total_coletado)}</b> anúncios lidos</span>
        <span><b>{fontes_ok}</b> fontes responderam</span>
        <span><b>{fontes_erro}</b> com erro</span>
        <span><b>{len(novas)}</b> nunca mostradas antes</span>
      </div>
    </div>
    <div class="hero-marca-dagua" aria-hidden="true">{RADAR_SVG}</div>
  </div>
</section>"""

    # A execucao de agora so e gravada no banco depois do relatorio, entao ela
    # entra na serie aqui, como ultimo ponto. O delta acima compara com o
    # ultimo ponto gravado, que e a rodada anterior.
    serie = list(historico) + [{
        "quando": agora.isoformat(timespec="seconds"),
        "coletadas": total_coletado,
        "aprovadas": len(vagas),
        "novas": len(novas),
    }]

    faisca = _faisca([h.get("coletadas") or 0 for h in serie])
    tiles = "".join([
        _tile("Candidatar já", len(ja), f"nota {corte} ou mais",
              "destaque" if ja else ""),
        _tile("Vale avaliar", len(av), "compatível, com ressalva"),
        _tile("Novas hoje", len(novas), "entraram neste relatório"),
        _tile("Pacotes prontos", prontos, "aguardando o seu envio"),
        _tile("Candidaturas enviadas", enviadas, "marcadas por você"),
        _tile("Região de BH", por_regiao.get("local", 0), "Betim, Contagem, BH",
              "alerta" if not por_regiao.get("local") else ""),
        _tile("Portugal", por_regiao.get("portugal", 0), "presencial ou remoto"),
        _tile("Remotas", por_regiao.get("remoto", 0), "abertas ao seu país"),
        _tile("Anúncios lidos", _fmt(total_coletado), "antes de qualquer filtro",
              "", faisca),
    ])

    acoes_agora = ""
    if ja or av:
        topo = (ja + av)[:5]
        itens = ""
        for v in topo:
            pasta = mapa_pacotes.get(v.url)
            link = (f' · <a href="{_e(pasta.as_uri())}">pacote</a>' if pasta else "")
            empresa = "" if v.empresa == EMPRESA_DESCONHECIDA else v.empresa
            itens += f"""<div class="item">
  <div class="item-topo"><span class="item-nota num">{v.nota}</span>
    <a href="{_e(v.url)}" target="_blank" rel="noopener">{_e(v.titulo)}</a></div>
  <span class="item-meta">{_e(empresa) or 'empresa não informada'}
    · {_e(ROTULO_REGIAO.get(v.regiao, v.regiao))}{link}</span>
</div>"""
        acoes_agora = f"""<section class="grafico">
  <div class="grafico-cabeca"><h3>Por onde começar</h3>
  <p>As cinco melhores desta execução, na ordem da nota.</p></div>
  <div class="coluna-itens" style="max-height:none">{itens}</div>
</section>"""

    graficos = (f'<div class="graficos">{_grafico_historico(serie)}'
                f'{_grafico_notas(vagas)}{_composicao_regiao(vagas)}'
                f"{acoes_agora}</div>")

    # ------------------------------------------------------------ aba Vagas
    def chips_filtro(dim: str, rotulo: str, opcoes: list[tuple[str, str, int, str]],
                     manter_vazias: bool = False, dica: str = "",
                     extra: str = "", sempre: tuple[str, ...] = ()) -> str:
        """Chips de um filtro. Opcao sem nenhuma vaga sai da lista, porque um
        filtro que leva a zero resultado so ocupa espaco. Duas excecoes:
        manter_vazias, que preserva o grupo inteiro, e sempre, que preserva
        opcoes escolhidas a dedo. Nos dois casos a opcao aparece desabilitada,
        para o campo nao sumir da tela nos dias em que o dado nao veio."""
        botoes = (f'<button type="button" class="chip-f" data-dim="{dim}" '
                  f'data-valor="todas" aria-pressed="true">Todas</button>')
        for valor, texto, qtd, cor in opcoes:
            if not qtd and not manter_vazias and valor not in sempre:
                continue
            ponto = (f'<span class="pt" style="background:{cor}"></span>' if cor else "")
            desligado = ("" if qtd else
                         ' disabled title="Nenhuma vaga desta execução entra aqui"')
            botoes += (f'<button type="button" class="chip-f" data-dim="{dim}" '
                       f'data-valor="{_e(valor)}" aria-pressed="false"{desligado}>'
                       f'{ponto}{_e(texto)} <span class="qt">{qtd}</span></button>')
        # Cada filtro vira um menu: o botao diz a pergunta ("Região") e a
        # resposta que esta valendo ("Região de BH"), em palavras. As opcoes
        # ficam guardadas ate serem pedidas, e a explicacao - que antes era um
        # title que so o mouse achava - aparece escrita dentro do menu, na
        # hora de escolher.
        ajuda = f'<p class="filtro-ajuda">{_e(dica)}</p>' if dica else ""
        return (
            f'<div class="filtro-menu" data-menu="{dim}">'
            f'<button type="button" class="filtro-botao" aria-expanded="false">'
            f'<span class="filtro-nome">{_e(rotulo)}</span>'
            f'<span class="filtro-valor">Todas</span>'
            f'<span class="filtro-seta" aria-hidden="true"></span></button>'
            f'<div class="filtro-opcoes" hidden>{ajuda}'
            f'<div class="filtro-lista">{botoes}</div>{extra}</div></div>')

    # Situacao de cada vaga, para o filtro e para o selo no cartao.
    situacoes: dict[str, str] = {}
    for status_nome, itens in pipeline.items():
        for item in itens:
            if item.get("url"):
                situacoes[item["url"]] = status_nome

    def sit(v: Vaga) -> str:
        return situacoes.get(v.url, "nova")

    n_novas_cartoes = sum(1 for v in vagas if v.chave in novas_chaves)
    opcoes_situacao = [
        ("pendentes", "Ainda não tratadas",
         sum(1 for v in vagas if sit(v) in ("nova", "pacote_gerado")), ""),
        ("pacote_gerado", "Com pacote pronto",
         sum(1 for v in vagas if sit(v) == "pacote_gerado"), "var(--marca)"),
        ("candidatado", "Já enviadas",
         sum(1 for v in vagas if sit(v) == "candidatado"), "var(--bom)"),
        ("descartada", "Descartadas",
         sum(1 for v in vagas if sit(v) == "descartada"), "var(--linha-2)"),
    ]
    opcoes_nota = [(str(p), f"{p}+", sum(1 for v in vagas if v.nota >= p), "")
                   for p in (55, 70, 85)]

    cidades_vistas = [_cidade(v)[0] for v in vagas]
    rotulo_cidade = {chave: rot for chave, rot, _ in CIDADES}
    opcoes_cidade = [(chave, rotulo_cidade[chave], cidades_vistas.count(chave), "")
                     for chave in ORDEM_CIDADES]
    DICA_CIDADE = (
        "A cidade sai do texto de localização do anúncio e, quando ele não "
        "traz localização, do título. Estas três ficam sempre à vista mesmo "
        "zeradas, porque são as que você pediu para acompanhar: as fontes "
        "ativas quase não publicam vaga presencial de Minas, então elas acendem "
        "sozinhas no dia em que uma aparecer.")

    anuais = [_salario_anual(v.salario)[0] for v in vagas]
    opcoes_salario = [
        ("informado", "Informado",
         sum(1 for v in vagas if (v.salario or "").strip()), ""),
    ] + [(str(corte), f"≥ {corte // 1000} mil/ano",
          sum(1 for a in anuais if a >= corte), "")
         for corte in (40000, 80000, 120000)]
    DICA_SALARIO = (
        "O valor comparado é o piso da faixa, em base anual, na moeda da "
        "própria vaga (USD, EUR, BRL…): nada é convertido entre moedas, "
        "porque isso exigiria a cotação do dia. Valor por hora é anualizado "
        "em 2.080 h. Poucas fontes publicam salário — passe o mouse no chip "
        "de salário do cartão para ver o valor que entrou na conta.")

    # O campo e os cortes sao a mesma escolha em dois jeitos de dizer: clicar
    # num corte escreve o numero aqui, e digitar solta os chips.
    CAMPO_SALARIO = (
        '<span class="campo-min">'
        '<input id="salario-min" type="text" inputmode="numeric" autocomplete="off"'
        ' placeholder="ou digite o mínimo" aria-label="Salário mínimo por ano">'
        '<span class="lido num" id="salario-lido" aria-live="polite"></span>'
        "</span>")

    filtros = f"""<div class="filtros" id="filtros" role="group"
  aria-label="Filtros das vagas">
  <div class="filtros-busca">
    <div class="busca-campo">{ICONE_LUPA}
      <input id="busca" type="search" autocomplete="off"
             placeholder="Buscar por cargo, empresa ou fonte… (tecla /)"
             aria-label="Filtrar vagas por texto">
    </div>
    <span class="resultado-contagem num" id="resultado-contagem"
          role="status">{len(vagas)} vagas</span>
  </div>
  <div class="filtros-menus">
  {chips_filtro("regiao", "Região",
                [(r, ROTULO_REGIAO[r], por_regiao.get(r, 0), COR_REGIAO[r])
                 for r in ORDEM_REGIAO], sempre=("local",))}
  {chips_filtro("cidade", "Cidade", opcoes_cidade,
                manter_vazias=True, dica=DICA_CIDADE)}
  {chips_filtro("situacao", "Situação", opcoes_situacao)}
  {chips_filtro("nota", "Nota", opcoes_nota)}
  {chips_filtro("salario", "Salário", opcoes_salario,
                manter_vazias=True, dica=DICA_SALARIO, extra=CAMPO_SALARIO)}
  {chips_filtro("modalidade", "Modalidade",
                [(m, ROTULO_MODALIDADE[m],
                  sum(1 for v in vagas if v.modalidade == m), "")
                 for m in ORDEM_MODALIDADE])}
  <button type="button" class="chip-f chip-solto" data-dim="novas" data-valor="1"
          data-alterna="1" aria-pressed="false"
          {'disabled title="Nenhuma vaga nova nesta execução"' if not n_novas_cartoes else ''}>
    Só as novas <span class="qt">{n_novas_cartoes}</span></button>
  </div>
  <!-- O que esta valendo agora, escrito por extenso. Cada etiqueta sai com um
       clique, sem precisar achar de novo o filtro que a ligou. A faixa so
       existe quando ha filtro: tela limpa quando nao ha nada filtrando. -->
  <div class="filtros-ativos" id="filtros-ativos" hidden>
    <span class="ativos-rotulo">Filtrando por</span>
    <span class="ativos-lista" id="ativos-lista"></span>
    <button type="button" class="btn-limpar" id="limpar-filtros" hidden>limpar tudo</button>
  </div>
</div>"""

    secoes = (
        _secao_vagas("ja", "Candidatar já",
                     "Alta compatibilidade com o seu currículo. O pacote com carta "
                     "e respostas prontas já foi gerado para estas.",
                     ja, novas_chaves, mapa_pacotes,
                     "Nenhuma vaga passou da nota de corte nesta execução.",
                     situacoes) +
        _secao_vagas("av", "Vale avaliar",
                     "Compatível, mas com alguma ressalva: leia os pontos de "
                     "atenção antes de investir tempo.",
                     av, novas_chaves, mapa_pacotes, "Nada nesta faixa hoje.",
                     situacoes) +
        _secao_vagas("mo", "Monitorar",
                     "Entraram no radar mas pedem mudança de área, de nível ou de "
                     "país. Ficam aqui para você decidir.",
                     mo, novas_chaves, mapa_pacotes, "Nada nesta faixa hoje.",
                     situacoes)
    )

    abas = [
        ("resumo", "Painel", ""),
        ("vagas", "Vagas", str(len(vagas))),
        ("candidaturas", "Candidaturas", str(prontos + enviadas)),
        ("buscas", "Buscas", ""),
        ("fontes", "Fontes", str(fontes_erro) if fontes_erro else ""),
    ]
    botoes_aba = ""
    for alvo, texto, conta in abas:
        selo = f'<span class="aba-cont num">{_e(conta)}</span>' if conta else ""
        botoes_aba += (
            f'<button type="button" class="aba" role="tab" data-painel="{alvo}" '
            f'id="aba-{alvo}" aria-controls="{alvo}" aria-selected="false" '
            f'tabindex="-1">{_e(texto)}{selo}</button>')

    perfil = cfg.perfil
    titulo_doc = f"Radar de Vagas · {agora.strftime('%d/%m/%Y')}"

    doc = f"""<!DOCTYPE html>
<html lang="pt-BR" class="sem-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<!-- O painel mostra a busca por emprego de uma pessoa: nome, vagas avaliadas e
     o que ja foi enviado. Publicado na web, nao deve cair em buscador. Em site
     de projeto do GitHub Pages o robots.txt do repositorio e ignorado (vale o
     do dominio), entao a instrucao tem de vir na propria pagina. -->
<meta name="robots" content="noindex, nofollow">
<meta name="color-scheme" content="dark light">
<meta name="description" content="Relatório diário de vagas compatíveis com o
perfil de {_e(perfil.get('nome', ''))}: {len(vagas)} vagas, {len(novas)} novas.">
<meta name="robots" content="noindex,nofollow">
<title>{_e(titulo_doc)}</title>
<style>{_ativo('site.css')}</style>
</head>
<body>
<a class="pular" href="#conteudo">Pular para o conteúdo</a>

<header class="barra">
  <div class="limite">
    <div class="marca">
      {RADAR_SVG}
      <div>
        <div class="marca-nome">Radar de Vagas</div>
        <span class="marca-sub">{_e(perfil.get('cidade', ''))}/{_e(perfil.get('estado', ''))}
          · {agora.strftime('%d/%m %H:%M')}</span>
      </div>
    </div>
    <div class="barra-dir">
      <button type="button" class="btn primario btn-rodar" id="rodar-busca">
        <span class="giro" aria-hidden="true"></span>
        <span class="rotulo">Rodar a busca</span>
      </button>
      <button type="button" class="btn-icone" id="imprimir"
              aria-label="Imprimir ou salvar em PDF" title="Imprimir ou salvar em PDF">
        {ICONE_IMPRIMIR}</button>
      <button type="button" class="btn-icone" id="alternar-tema"
              aria-label="Alternar tema">{ICONE_SOL}{ICONE_LUA}</button>
    </div>
  </div>
</header>

<nav class="navegacao" aria-label="Seções do relatório">
  <div class="limite"><div class="abas" role="tablist" data-aba-padrao="{ABA_INICIAL}">{botoes_aba}</div></div>
</nav>

<main class="limite" id="conteudo">
  <noscript><p class="aviso-nojs">O JavaScript está desligado, então as abas não
  alternam e os filtros não respondem — todas as seções aparecem empilhadas
  abaixo, com os números e os gráficos completos.</p></noscript>

  <section class="painel" id="resumo" role="tabpanel" aria-labelledby="aba-resumo" hidden>
    {hero}
    <div class="tiles">{tiles}</div>
    {graficos}
  </section>

  <section class="painel" id="vagas" role="tabpanel" aria-labelledby="aba-vagas" hidden>
    {filtros}
    {secoes}
  </section>

  <section class="painel" id="candidaturas" role="tabpanel"
           aria-labelledby="aba-candidaturas" hidden>
    {_painel_candidaturas(pipeline)}
  </section>

  <section class="painel" id="buscas" role="tabpanel" aria-labelledby="aba-buscas" hidden>
    {_painel_buscas(cfg)}
  </section>

  <section class="painel" id="fontes" role="tabpanel" aria-labelledby="aba-fontes" hidden>
    {_painel_fontes(situacao, por_fonte)}
  </section>
</main>

<footer class="rodape">
  <div class="limite rodape-grade">
    <div>
      <h4>Como isto roda</h4>
      <p>Gerado na sua máquina por <code>radar.py</code>, todos os dias pelo
      Agendador de Tarefas do Windows. Nenhum dado pessoal sai do computador: o
      robô apenas lê feeds e APIs públicas, com um User-Agent genérico.</p>
    </div>
    <div>
      <h4>Comandos</h4>
      <p><code>python radar.py servir</code> painel com o botão de rodar<br>
      <code>python radar.py</code> roda agora<br>
      <code>python radar.py status</code> histórico<br>
      <code>python radar.py candidatei "URL"</code> marca como enviada<br>
      <code>python radar.py testar-email</code> testa o envio</p>
    </div>
    <div>
      <h4>Vagas remotas cortesia de</h4>
      <p class="credito-fontes">
      <a href="https://remoteok.com" target="_blank" rel="noopener">Remote OK</a>
      <a href="https://remotive.com" target="_blank" rel="noopener">Remotive</a>
      <a href="https://himalayas.app" target="_blank" rel="noopener">Himalayas</a>
      <a href="https://jobicy.com" target="_blank" rel="noopener">Jobicy</a>
      <a href="https://www.arbeitnow.com" target="_blank" rel="noopener">Arbeitnow</a>
      <a href="https://landing.jobs" target="_blank" rel="noopener">Landing.jobs</a>
      <a href="https://weworkremotely.com" target="_blank" rel="noopener">We Work Remotely</a>
      <a href="https://www.net-empregos.com" target="_blank" rel="noopener">Net-Empregos</a>
      </p>
    </div>
  </div>
</footer>

<script>{_ativo('site.js')}</script>
</body></html>"""

    PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)
    destino = PASTA_RELATORIOS / f"radar-{agora.strftime('%Y-%m-%d')}.html"
    destino.write_text(doc, encoding="utf-8")
    (PASTA_RELATORIOS / "ultimo.html").write_text(doc, encoding="utf-8")
    return destino


# ----------------------------------------------------------------- e-mail

# Cliente de e-mail nao tem variavel CSS, flex confiavel nem JavaScript:
# aqui e tabela, largura fixa e estilo em linha. Cores escolhidas para
# funcionar sobre fundo branco (o padrao de Outlook e Gmail).
_EM_TXT = "#1b1f27"
_EM_DIM = "#5b6472"
_EM_LINHA = "#dfe3ea"
_EM_AZUL = "#1366c8"


def _email_vaga(vaga: Vaga, pasta: Path | None) -> str:
    cor = {"candidatar_ja": "#0f9d58", "avaliar": "#b35c00"}.get(
        vaga.categoria, _EM_LINHA)
    empresa = "" if vaga.empresa == EMPRESA_DESCONHECIDA else vaga.empresa
    meta = " · ".join(filter(None, [
        ROTULO_REGIAO.get(vaga.regiao, vaga.regiao),
        ROTULO_MODALIDADE.get(vaga.modalidade, vaga.modalidade),
        vaga.local, vaga.data_texto, vaga.fonte]))
    motivos = "".join(
        f'<div style="font-size:13px;color:{_EM_DIM};padding:1px 0">+ {_e(m)}</div>'
        for m in vaga.motivos[:3])
    nota_pasta = ""
    if pasta:
        nota_pasta = (f'<div style="font-size:12px;color:{_EM_DIM};padding-top:4px">'
                      f"Pacote em <b>{_e(pasta.name)}</b></div>")
    return f"""<tr><td style="padding:0 0 10px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="border:1px solid {_EM_LINHA};border-left:4px solid {cor};border-radius:6px">
<tr><td style="padding:12px 14px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
    <td style="font-size:16px;font-weight:600;line-height:1.3">
      <a href="{_e(vaga.url)}" style="color:{_EM_TXT};text-decoration:none">{_e(vaga.titulo)}</a></td>
    <td align="right" width="54" style="font-size:19px;font-weight:700;color:{cor};
      padding-left:10px">{vaga.nota}</td>
  </tr></table>
  <div style="font-size:14px;color:{_EM_DIM};padding:2px 0 6px">
    {_e(empresa) or 'empresa não informada'}</div>
  <div style="font-size:12px;color:{_EM_DIM};padding-bottom:6px">{_e(meta)}</div>
  {motivos}{nota_pasta}
  <div style="padding-top:9px"><a href="{_e(vaga.url)}"
    style="background:{_EM_AZUL};color:#fff;text-decoration:none;font-size:13px;
    font-weight:600;padding:7px 14px;border-radius:5px;display:inline-block">
    Abrir o anúncio</a></div>
</td></tr></table></td></tr>"""


def gerar_email_html(vagas: list[Vaga], novas: list[Vaga],
                     pacotes: list[tuple[Vaga, Path]], cfg: Config,
                     total_coletado: int, caminho_painel: Path) -> Path:
    """Versao simples do relatorio, para o corpo da mensagem de e-mail."""
    agora = datetime.now()
    mapa = {v.url: p for v, p in pacotes}
    ja = [v for v in vagas if v.categoria == "candidatar_ja"]
    av = [v for v in vagas if v.categoria == "avaliar"]
    corte = cfg.get_path("busca.nota_candidatar_ja", 70)

    def numero(valor, rotulo: str) -> str:
        return (f'<td align="center" style="padding:10px 6px">'
                f'<div style="font-size:24px;font-weight:700;color:{_EM_TXT}">{valor}</div>'
                f'<div style="font-size:11px;color:{_EM_DIM}">{_e(rotulo)}</div></td>')

    blocos = ""
    for titulo, grupo, limite in (("Candidatar já", ja, 8), ("Vale avaliar", av, 5)):
        if not grupo:
            continue
        linhas = "".join(_email_vaga(v, mapa.get(v.url)) for v in grupo[:limite])
        resto = ""
        if len(grupo) > limite:
            resto = (f'<div style="font-size:13px;color:{_EM_DIM};padding:0 0 14px">'
                     f"+ {len(grupo) - limite} outras nesta faixa, no relatório completo.</div>")
        blocos += (f'<h2 style="font-size:16px;color:{_EM_TXT};margin:18px 0 10px">'
                   f"{_e(titulo)} <span style=\"font-weight:400;color:{_EM_DIM}\">"
                   f"({len(grupo)})</span></h2>"
                   f'<table role="presentation" width="100%" cellpadding="0" '
                   f'cellspacing="0">{linhas}</table>{resto}')

    if not blocos:
        blocos = (f'<div style="border:1px dashed {_EM_LINHA};border-radius:6px;'
                  f'padding:16px;font-size:14px;color:{_EM_DIM}">Nenhuma vaga passou '
                  "da nota de corte nesta execução. O relatório completo tem as "
                  "buscas prontas nos portais que o robô não lê.</div>")

    try:
        uri_painel = caminho_painel.as_uri()
    except (ValueError, OSError):
        uri_painel = ""

    doc = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radar de Vagas - {agora.strftime('%d/%m/%Y')}</title></head>
<body style="margin:0;padding:0;background:#f4f6f9">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="background:#f4f6f9"><tr><td align="center" style="padding:22px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="max-width:620px;background:#fff;border:1px solid {_EM_LINHA};
 border-radius:10px;font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif">
<tr><td style="padding:20px 22px 0">
  <div style="font-size:11px;letter-spacing:.09em;text-transform:uppercase;
    color:{_EM_DIM}">Radar de Vagas</div>
  <div style="font-size:20px;font-weight:700;color:{_EM_TXT};padding-top:3px">
    {agora.strftime('%d/%m/%Y')} às {agora.strftime('%H:%M')}</div>
</td></tr>
<tr><td style="padding:14px 16px 0">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
   style="background:#f7f9fc;border:1px solid {_EM_LINHA};border-radius:8px"><tr>
    {numero(len(vagas), 'compatíveis')}
    {numero(len(novas), 'novas')}
    {numero(len(ja), f'nota {corte}+')}
    {numero(len(pacotes), 'pacotes')}
    {numero(_fmt(total_coletado), 'anúncios lidos')}
  </tr></table>
</td></tr>
<tr><td style="padding:4px 22px 0">{blocos}</td></tr>
<tr><td style="padding:10px 22px 22px;border-top:1px solid {_EM_LINHA}">
  <div style="font-size:13px;color:{_EM_DIM};line-height:1.6">
    O painel completo — com filtros, gráficos e o quadro de candidaturas — está
    na sua máquina:<br>
    <a href="{_e(uri_painel)}" style="color:{_EM_AZUL}">{_e(caminho_painel)}</a>
  </div>
  <div style="font-size:12px;color:{_EM_DIM};padding-top:10px;line-height:1.6">
    Gerado por <code>radar.py</code> no seu computador. Para parar de receber,
    mude <code>notificacao_email.ativo</code> para <code>false</code> no
    <code>config.json</code>.
  </div>
</td></tr></table></td></tr></table></body></html>"""

    PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)
    destino = PASTA_RELATORIOS / "ultimo-email.html"
    destino.write_text(doc, encoding="utf-8")
    return destino


# ---------------------------------------------------------------- markdown

def gerar_markdown(vagas: list[Vaga], novas: list[Vaga],
                   pacotes: list[tuple[Vaga, Path]]) -> str:
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    ja = [v for v in vagas if v.categoria == "candidatar_ja"]
    av = [v for v in vagas if v.categoria == "avaliar"]
    linhas = [f"# Radar de Vagas - {agora}", "",
              f"{len(vagas)} vagas compatíveis | {len(novas)} novas | "
              f"{len(ja)} para candidatar já | {len(pacotes)} pacotes gerados", ""]
    for titulo, grupo in (("Candidatar já", ja), ("Vale avaliar", av)):
        if not grupo:
            continue
        linhas += [f"## {titulo}", ""]
        for v in grupo:
            linhas.append(f"### [{v.nota}] {v.titulo} - {v.empresa}")
            linhas.append(f"{ROTULO_REGIAO.get(v.regiao, v.regiao)} | "
                          f"{ROTULO_MODALIDADE.get(v.modalidade, v.modalidade)} | "
                          f"{v.local or 'local não informado'} | {v.data_texto} | {v.fonte}")
            for m in v.motivos[:3]:
                linhas.append(f"- + {m}")
            for a in v.alertas[:2]:
                linhas.append(f"- ! {a}")
            linhas += [f"- {v.url}", ""]
    return "\n".join(linhas)
