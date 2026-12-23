#!/usr/bin/env python3
"""Radar de Vagas - busca diaria de vagas compativeis com o seu curriculo.

Uso:
  python radar.py                      executa a busca completa e gera o relatorio
  python radar.py --abrir              idem, abrindo o relatorio no navegador
  python radar.py --sem-cache          ignora o cache de 6h e vai direto nas fontes
  python radar.py --sem-pacotes        nao gera as pastas de candidatura
  python radar.py servir               abre o painel local, com o botao de rodar
  python radar.py servir 8080          idem, em outra porta
  python radar.py repintar             remonta o painel pelo banco (sem rede)
  python radar.py repintar --abrir     idem, e abre no navegador
  python radar.py status               resumo do historico e das candidaturas
  python radar.py candidatei "URL"     marca a vaga como candidatada
  python radar.py descartar "URL"      marca a vaga como descartada
  python radar.py adicionar "URL" --titulo "..." [--empresa "..."]
                                       inclui a mao uma vaga que as fontes nao
                                       trazem (Indeed, LinkedIn, Catho). Opcoes:
                                       --local, --salario, --fonte, --data
                                       AAAA-MM-DD, --texto arquivo.txt (sem ele,
                                       cole o anuncio e feche com Ctrl+Z Enter)
  python radar.py abrir                abre o ultimo relatorio
  python radar.py fontes               testa so a conexao com as fontes
  python radar.py configurar-email     grava o remetente e a senha de app
  python radar.py testar-email         manda uma mensagem de teste
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from radar import config as cfgmod  # noqa: E402
from radar import report, sources  # noqa: E402
from radar.applypack import gerar_pacotes  # noqa: E402
from radar import notify  # noqa: E402
from radar.notify import enviar  # noqa: E402
from radar.model import Vaga  # noqa: E402
from radar.score import pontuar, pontuar_todas  # noqa: E402
from radar.store import (  # noqa: E402
    STATUS_CANDIDATADO,
    STATUS_DESCARTADA,
    Banco,
    vaga_de_linha,
)


def preparar_log(verboso: bool = False) -> None:
    cfgmod.criar_pastas()
    arquivo = cfgmod.PASTA_LOGS / f"radar-{datetime.now():%Y-%m}.log"
    formato = "%(asctime)s %(levelname)-7s %(message)s"
    logging.basicConfig(
        level=logging.DEBUG if verboso else logging.INFO,
        format=formato,
        handlers=[
            logging.FileHandler(arquivo, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    # O console do Windows as vezes nao aceita acento: evitamos quebrar o log.
    for h in logging.getLogger().handlers:
        if isinstance(h, logging.StreamHandler):
            try:
                h.stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass


log = logging.getLogger("radar")


# ------------------------------------------------------------------- comandos

def executar(abrir: bool, gerar_pacote: bool) -> int:
    cfg = cfgmod.carregar()
    log.info("=" * 68)
    log.info("Radar de Vagas iniciado para %s", cfg.perfil.get("nome", "(sem nome)"))

    if str(cfg.perfil.get("linkedin", "")).startswith("PREENCHER"):
        log.warning("config.json: o campo perfil.linkedin ainda esta com o texto "
                    "de exemplo. As cartas vao sair com ele.")

    coletadas, situacao = sources.coletar_todas(cfg)
    log.info("%d anuncios coletados no total", len(coletadas))
    if not coletadas:
        log.error("nenhuma fonte respondeu. Verifique a conexao com a internet.")
        return 1

    aprovadas = pontuar_todas(coletadas, cfg)
    log.info("%d vagas passaram da nota minima de %s",
             len(aprovadas), cfg.get_path("busca.nota_minima_relatorio"))

    with Banco(cfgmod.BANCO) as banco:
        novas, _conhecidas = banco.registrar(aprovadas)
        log.info("%d delas sao novas (nunca apareceram em relatorio anterior)", len(novas))

        pacotes = []
        if gerar_pacote:
            pacotes = gerar_pacotes(aprovadas, cfg, banco)
            log.info("%d pacotes de candidatura gerados", len(pacotes))

        # Lido depois de gerar os pacotes, para o quadro de candidaturas do
        # painel ja refletir os pacotes desta execucao.
        extra = {
            "historico": banco.historico(30),
            "pipeline": banco.pipeline(),
            "por_fonte": banco.contagem_por_fonte(),
        }
        # Todos os pacotes que existem, nao so os desta rodada: assim o botao
        # "Pacote" aparece tambem nas vagas cujo pacote saiu num dia anterior.
        pacotes_links = banco.pacotes_ativos()

        # As vagas incluidas a mao entram no relatorio do dia junto com as
        # achadas hoje. Nenhuma fonte as reve - vieram de portal que proibe
        # leitura automatica - entao sem isto some do painel a vaga que a
        # pessoa escolheu, logo na busca seguinte. Depois dos pacotes, de
        # proposito: o pacote delas ja saiu na inclusao, e nao se gera outro.
        aprovadas = juntar_vagas_a_mao(aprovadas, banco)

        html_path = report.gerar_html(aprovadas, novas, situacao, pacotes_links,
                                      cfg, len(coletadas), extra)
        markdown = report.gerar_markdown(aprovadas, novas, pacotes)
        (cfgmod.PASTA_RELATORIOS / "ultimo.md").write_text(markdown, encoding="utf-8")

        # O painel usa JavaScript e CSS moderno, que cliente de e-mail descarta.
        # A mensagem leva uma versao propria, em tabela e estilo em linha.
        email_path = report.gerar_email_html(aprovadas, novas, pacotes_links, cfg,
                                             len(coletadas), html_path)

        banco.registrar_execucao(len(coletadas), len(aprovadas), len(novas),
                                 str(html_path),
                                 "; ".join(f"{k}={v}" for k, v in situacao.items()))

    ja = sum(1 for v in aprovadas if v.categoria == "candidatar_ja")
    log.info("-" * 68)
    log.info("RESULTADO: %d compativeis | %d novas | %d para candidatar ja | %d pacotes",
             len(aprovadas), len(novas), ja, len(pacotes))
    log.info("Relatorio: %s", html_path)

    assunto = (f"Radar de Vagas {datetime.now():%d/%m} - {len(novas)} novas, "
               f"{ja} para candidatar ja")
    enviar(cfg, assunto, markdown, email_path)

    # Depois do e-mail, de proposito: publicar e o passo que depende de rede e
    # de credencial, e nenhuma falha dele pode custar o relatorio do dia.
    if cfg.get_path("publicacao.ativo", False):
        publicou, motivo = publicar_painel(html_path)
        (log.info if publicou else log.warning)("publicacao: %s", motivo)

    if abrir:
        webbrowser.open(f"{html_path.as_uri()}#{report.ABA_INICIAL}")
    return 0


PASTA_PUBLICACAO = "docs"


def _git(*args: str, tempo: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cfgmod.RAIZ), *args],
                          capture_output=True, text=True, timeout=tempo,
                          encoding="utf-8", errors="replace")


def url_pages() -> str:
    """O endereco do GitHub Pages deduzido do remoto, ou "" se nao der.

    Sai do proprio `git remote` para que um fork mostre o endereco dele, e nao
    o do repositorio de origem.
    """
    try:
        url = _git("remote", "get-url", "origin", tempo=30).stdout.strip()
    except Exception:                                       # noqa: BLE001
        return ""
    alvo = url.removesuffix(".git")
    for prefixo in ("https://github.com/", "git@github.com:"):
        if alvo.startswith(prefixo):
            dono, _, repo = alvo[len(prefixo):].partition("/")
            if dono and repo:
                return f"https://{dono}.github.io/{repo}/"
    return ""


def publicar_painel(html_path: Path) -> tuple[bool, str]:
    """Copia o painel para docs/ e envia ao GitHub Pages.

    Publica UM arquivo e mais nada: o `git add` recebe o caminho exato, nunca
    `-A`. E deliberado. Este repositorio convive com dados que nao podem subir
    - config.json com telefone e e-mail, candidaturas/ com as respostas de
    formulario, o banco inteiro -, e um `add -A` rodando sozinho todo dia
    transformaria qualquer descuido no .gitignore em vazamento publico.

    Nunca levanta excecao: a busca do dia nao pode falhar porque a internet
    caiu ou o token do git expirou. Devolve (publicou, motivo).
    """
    try:
        if not (cfgmod.RAIZ / ".git").is_dir():
            return False, "a pasta do projeto nao e um repositorio git"
        destino = cfgmod.RAIZ / PASTA_PUBLICACAO / "index.html"
        if not destino.parent.is_dir():
            return False, f"a pasta {PASTA_PUBLICACAO}/ nao existe"
        if not _git("remote", tempo=30).stdout.strip():
            return False, "o repositorio nao tem remoto configurado"

        shutil.copy2(html_path, destino)
        relativo = f"{PASTA_PUBLICACAO}/index.html"
        if not _git("status", "--porcelain", "--", relativo).stdout.strip():
            return True, "o painel no ar ja estava igual a este"

        _git("add", "--", relativo)
        msg = f"Atualiza o painel publicado ({datetime.now():%d/%m/%Y %H:%M})"
        feito = _git("commit", "-q", "-m", msg, "--", relativo)
        if feito.returncode:
            return False, f"git commit: {(feito.stderr or feito.stdout).strip()[:140]}"
        enviado = _git("push", "origin", "HEAD", tempo=300)
        if enviado.returncode:
            # O commit fica local: a execucao de amanha tenta de novo e leva
            # os dois de uma vez.
            return False, f"git push: {(enviado.stderr or enviado.stdout).strip()[:160]}"
        endereco = url_pages()
        return True, "painel publicado" + (f" em {endereco}" if endereco else "")
    except Exception as e:                                  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def comando_publicar() -> int:
    cfgmod.carregar()
    caminho = cfgmod.PASTA_RELATORIOS / "ultimo.html"
    if not caminho.exists():
        print("nenhum painel gerado ainda. Rode: python radar.py")
        return 1
    publicou, motivo = publicar_painel(caminho)
    print(("publicado: " if publicou else "nao publicado: ") + motivo)
    return 0 if publicou else 1


def juntar_vagas_a_mao(vagas: list[Vaga], banco: Banco) -> list[Vaga]:
    """Acrescenta as vagas incluidas a mao que ainda nao estao na lista.

    A vaga escolhida a mao que uma fonte tambem trouxe hoje ja esta em `vagas`:
    a url evita a copia. A ordem final e a mesma de `pontuar_todas`, porque o
    relatorio nao reordena - monta os cartoes na ordem em que recebe.
    """
    conhecidas = {v.url for v in vagas}
    extras = [vaga_de_linha(l) for l in banco.vagas_a_mao_vivas()
              if l["url"] not in conhecidas]
    if not extras:
        return vagas
    juntas = vagas + extras
    juntas.sort(key=lambda v: (-v.nota, v.dias if v.dias is not None else 99))
    return juntas


def comando_repintar(abrir: bool) -> int:
    """Monta o painel de novo a partir do banco, sem rede e sem e-mail.

    Serve para ver o efeito de uma mudanca de layout ou de config sem gastar
    uma consulta as fontes, e para recuperar o relatorio se o arquivo HTML
    for apagado.
    """
    cfg = cfgmod.carregar()
    with Banco(cfgmod.BANCO) as banco:
        linhas = banco.vagas_da_ultima_execucao()
        if not linhas:
            print("sem historico ainda. Rode primeiro: python radar.py")
            return 1

        vagas = [vaga_de_linha(l) for l in linhas]
        # "Nova" e a vaga que apareceu NESTA rodada pela primeira vez. As
        # incluidas a mao entram so na linha seguinte, depois desta conta, de
        # proposito: vistas uma vez so e numa rodada antiga, passariam no
        # primeiro teste e seriam anunciadas como novas em todo repintar. O
        # segundo teste mantem isso verdadeiro se a ordem um dia mudar.
        marca = max(l["vista_ultimo"] for l in linhas)
        novas = [v for l, v in zip(linhas, vagas)
                 if l["vista_primeiro"] == l["vista_ultimo"]
                 and l["vista_ultimo"] == marca]
        vagas = juntar_vagas_a_mao(vagas, banco)

        execucao = banco.ultima_execucao() or {}
        situacao: dict[str, str] = {}
        for parte in (execucao.get("situacao_fontes") or "").split("; "):
            if "=" in parte:
                nome, _, texto = parte.partition("=")
                situacao[nome.strip()] = texto.strip()

        # Esta execucao JA esta gravada, e gerar_html acrescenta a atual como
        # ultimo ponto da serie: tiramos a ultima para nao duplicar o ponto.
        extra = {
            "historico": banco.historico(31)[:-1],
            "pipeline": banco.pipeline(),
            "por_fonte": banco.contagem_por_fonte(),
        }
        pacotes = banco.pacotes_ativos()
        total = execucao.get("coletadas") or len(vagas)

        html_path = report.gerar_html(vagas, novas, situacao, pacotes, cfg,
                                      total, extra)
        report.gerar_email_html(vagas, novas, pacotes, cfg, total, html_path)

    print(f"painel remontado a partir do banco: {html_path}")
    print(f"  {len(vagas)} vagas da ultima execucao, {len(novas)} novas, "
          f"{len(pacotes)} pacotes")
    print("  nenhum e-mail foi enviado e nenhuma fonte foi consultada.")
    if abrir:
        webbrowser.open(f"{html_path.as_uri()}#{report.ABA_INICIAL}")
    return 0


def comando_status() -> int:
    cfg = cfgmod.carregar()
    with Banco(cfgmod.BANCO) as banco:
        r = banco.resumo()
        print(f"\nHistorico do Radar de Vagas")
        print(f"  execucoes registradas : {r['execucoes']}")
        print(f"  vagas no historico    : {r['total_vagas']}")
        print("  situacao das candidaturas:")
        for status, n in sorted(r["por_status"].items()):
            print(f"    {status:16} {n}")
        pendentes = banco.pendentes_de_candidatura(15)
        if pendentes:
            print("\nMelhores vagas ainda sem candidatura enviada:")
            for linha in pendentes:
                print(f"  [{linha['nota']:3}] {linha['titulo'][:52]:52} "
                      f"{linha['empresa'][:24]:24} {linha['status']}")
                print(f"        {linha['url']}")
    nota = cfg.get_path("busca.nota_candidatar_ja")
    print(f"\nNota de corte para 'candidatar ja': {nota}")
    print(f"Ultimo relatorio: {cfgmod.PASTA_RELATORIOS / 'ultimo.html'}\n")
    return 0


def comando_marcar(url: str, status: str) -> int:
    cfgmod.carregar()
    if not url:
        print("informe a URL da vaga: python radar.py candidatei \"https://...\"")
        return 2
    with Banco(cfgmod.BANCO) as banco:
        from contextlib import closing
        with closing(banco.con.cursor()) as cur:
            cur.execute("SELECT id, titulo, empresa FROM vagas WHERE url = ?", (url,))
            linha = cur.fetchone()
            if not linha:
                cur.execute("SELECT id, titulo, empresa FROM vagas WHERE url LIKE ?",
                            (f"%{url.strip('/').split('/')[-1]}%",))
                linha = cur.fetchone()
        if not linha:
            print(f"essa URL nao esta no historico ainda: {url}")
            return 1
        with closing(banco.con.cursor()) as cur:
            cur.execute(
                "INSERT INTO candidaturas (vaga_id, status, atualizado) VALUES (?,?,?)"
                " ON CONFLICT(vaga_id) DO UPDATE SET status=excluded.status,"
                " atualizado=excluded.atualizado",
                (linha["id"], status, datetime.now().isoformat(timespec="seconds")))
        banco.con.commit()
    rotulo = "candidatada" if status == STATUS_CANDIDATADO else "descartada"
    print(f"marcada como {rotulo}: {linha['titulo']} - {linha['empresa']}")
    return 0


def _opcao(args: list[str], nome: str, padrao: str = "") -> str:
    """Le `--nome valor` ou `--nome=valor` da linha de comando."""
    for i, a in enumerate(args):
        if a == f"--{nome}" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(f"--{nome}="):
            return a.split("=", 1)[1]
    return padrao


def comando_adicionar(args: list[str]) -> int:
    """Inclui uma vaga que nenhuma fonte traz, com o texto colado pela pessoa.

    Portal que proibe leitura automatica no robots.txt - Indeed, LinkedIn,
    Catho - nunca vai virar fonte deste robo. Mas a vaga vista por lá merece o
    mesmo tratamento das outras: nota, carta, respostas de formulario e lugar no
    funil. Aqui o olho faz a coleta e o sistema faz o resto.
    """
    cfg = cfgmod.carregar()

    url = next((a for a in args[1:] if a.lower().startswith("http")), "")
    titulo = _opcao(args, "titulo")
    if not url or not titulo:
        print('uso: python radar.py adicionar "https://..." --titulo "Analista '
              'de Suporte" [--empresa "..."] [--local "Belo Horizonte/MG"]\n'
              "      [--salario \"...\"] [--fonte \"Indeed\"] [--data AAAA-MM-DD]"
              " [--texto anuncio.txt]\n"
              "      [--sem-pacote] [--enviada]   so registra que voce ja se"
              " candidatou; dispensa o texto")
        return 2

    sem_pacote = "--sem-pacote" in args
    arquivo = _opcao(args, "texto")
    if arquivo:
        caminho = Path(arquivo)
        if not caminho.is_file():
            print(f"arquivo nao encontrado: {caminho}")
            return 2
        descricao = caminho.read_text(encoding="utf-8", errors="replace")
    elif sem_pacote:
        # Registro de candidatura ja enviada, ou de vaga cujo anuncio nao se
        # pode ler: sem pacote nao ha carta para escrever, entao o texto do
        # anuncio deixa de ser obrigatorio. A nota sai so do titulo.
        descricao = ""
    else:
        print("cole o texto do anuncio abaixo e termine com Ctrl+Z e Enter:")
        descricao = sys.stdin.read()
    if not descricao.strip() and not sem_pacote:
        # A mesma regra do gerador de pacotes: sem o anuncio, a carta nao tem
        # argumento e as respostas do formulario saem genericas.
        print("sem o texto do anuncio nao da para escrever a carta. Cole a "
              "descricao da vaga, ou use --sem-pacote para so registrar que "
              "voce se candidatou.")
        return 2

    # Com fuso, sempre: `dias_desde` compara com um horario em UTC, e uma data
    # ingenua quebraria a conta da idade do anuncio.
    publicada = datetime.now(timezone.utc)
    data_txt = _opcao(args, "data")
    if data_txt:
        try:
            publicada = datetime.fromisoformat(data_txt)
        except ValueError:
            print(f"data invalida: {data_txt!r}. Use AAAA-MM-DD.")
            return 2
        if publicada.tzinfo is None:
            publicada = publicada.replace(tzinfo=timezone.utc)

    vaga = Vaga(
        fonte=_opcao(args, "fonte", "Manual"),
        titulo=titulo,
        empresa=_opcao(args, "empresa"),
        url=url,
        local=_opcao(args, "local"),
        descricao=descricao,
        salario=_opcao(args, "salario"),
        publicada_em=publicada,
    )
    # `pontuar`, nao `pontuar_todas`: esta vaga foi escolhida a mao, entao nem a
    # nota minima nem o prazo de publicacao podem descarta-la. A nota continua
    # sendo calculada, e aparece no painel como nas outras.
    vaga = pontuar(vaga, cfg)

    with Banco(cfgmod.BANCO) as banco:
        # Entra na rodada que o painel esta mostrando. Com a marca de agora ela
        # viraria sozinha "a ultima execucao" e esconderia as demais.
        novas, _conhecidas = banco.registrar(
            [vaga], marca=banco.marca_ultima(), a_mao=True)
        pacotes = []
        if not sem_pacote:
            pacotes = gerar_pacotes([vaga], cfg, banco, limite_nota=0)
        if "--enviada" in args:
            # Depois do pacote: `definir_status` guarda a pasta, e candidatado
            # vem por ultimo para nao ser sobrescrito por pacote_gerado.
            banco.definir_status(vaga, STATUS_CANDIDATADO)

    print(f"{'incluida' if novas else 'ja estava no sistema, atualizada'}: "
          f"{vaga.titulo} - {vaga.empresa}")
    print(f"  nota {vaga.nota} ({vaga.categoria}), regiao {vaga.regiao}, "
          f"modalidade {vaga.modalidade}, idioma {vaga.idioma}")
    if vaga.motivos:
        print(f"  a favor: {'; '.join(vaga.motivos[:4])}")
    if vaga.alertas:
        print(f"  atencao: {'; '.join(vaga.alertas[:4])}")
    if pacotes:
        print(f"  pacote de candidatura: {pacotes[0][1]}")
    elif not sem_pacote:
        print("  pacote nao gerado (ja existia um para esta vaga)")
    if "--enviada" in args:
        print("  marcada como candidatura enviada")
    print("  rode 'python radar.py repintar' para ver no painel")
    return 0


def comando_abrir() -> int:
    cfgmod.carregar()
    caminho = cfgmod.PASTA_RELATORIOS / "ultimo.html"
    if not caminho.exists():
        print("nenhum relatorio gerado ainda. Rode: python radar.py")
        return 1
    webbrowser.open(f"{caminho.as_uri()}#{report.ABA_INICIAL}")
    print(f"abrindo {caminho}")
    return 0


def comando_fontes() -> int:
    cfg = cfgmod.carregar()
    sources.USAR_CACHE = False
    print("\ntestando as fontes (sem cache, pode levar um minuto)...\n")
    for nome, funcao in sources.REGISTRO.items():
        if not cfg.fonte_ativa(nome):
            print(f"  {nome:16} desligada no config.json")
            continue
        try:
            vagas = funcao(cfg)
            print(f"  {nome:16} OK   {len(vagas):4} anuncios")
        except Exception as exc:  # noqa: BLE001
            print(f"  {nome:16} ERRO {type(exc).__name__}: {exc}")
    print()
    return 0


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:]]
    verboso = "--verboso" in args or "-v" in args
    preparar_log(verboso)

    if "--sem-cache" in args:
        sources.USAR_CACHE = False
    abrir = "--abrir" in args
    gerar_pacote = "--sem-pacotes" not in args

    posicionais = [a for a in args if not a.startswith("-")]
    comando = posicionais[0].lower() if posicionais else "executar"

    if comando in ("executar", "rodar"):
        return executar(abrir, gerar_pacote)
    if comando == "servir":
        from radar.server import servir
        porta = 8777
        if len(posicionais) > 1 and posicionais[1].isdigit():
            porta = int(posicionais[1])
        cfgmod.carregar()
        return servir(porta, abrir="--sem-abrir" not in args)
    if comando in ("repintar", "remontar"):
        return comando_repintar(abrir)
    if comando == "status":
        return comando_status()
    if comando in ("candidatei", "candidatado"):
        return comando_marcar(posicionais[1] if len(posicionais) > 1 else "",
                              STATUS_CANDIDATADO)
    if comando in ("descartar", "descartada"):
        return comando_marcar(posicionais[1] if len(posicionais) > 1 else "",
                              STATUS_DESCARTADA)
    if comando in ("adicionar", "incluir"):
        # Recebe `args`, nao `posicionais`: aqui as opcoes --titulo e companhia
        # fazem parte do comando.
        return comando_adicionar(args)
    if comando == "abrir":
        return comando_abrir()
    if comando == "fontes":
        return comando_fontes()
    if comando in ("publicar", "publicar-painel"):
        return comando_publicar()
    if comando in ("configurar-email", "configurar_email"):
        return notify.configurar(cfgmod.carregar())
    if comando in ("testar-email", "testar_email"):
        return notify.testar(cfgmod.carregar())

    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except KeyboardInterrupt:
        print("\ninterrompido")
        sys.exit(130)
