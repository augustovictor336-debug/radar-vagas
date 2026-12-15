"""Servidor local opcional: o painel com o botao de rodar funcionando.

    python radar.py servir

Por que isto existe: o painel aberto com dois cliques roda como `file://`, e
uma pagina nessa condicao nao pode iniciar um programa - e o navegador
protegendo voce, nao um defeito. Entao o botao "Rodar a busca" so funciona de
verdade quando a pagina vem de um servidor que tenha permissao para isso.
Este e esse servidor, e ele roda na sua maquina, sob o seu usuario.

SEGURANCA - o que este servidor faz para nao virar uma porta de entrada:

  * escuta em 127.0.0.1, nunca em 0.0.0.0: nada fora desta maquina alcanca;
  * sorteia um token a cada inicializacao e injeta na pagina que serve, entao
    so a pagina servida por ele sabe o token;
  * exige esse token num cabecalho proprio (X-Radar-Token). Um site qualquer
    aberto no seu navegador consegue mandar POST para 127.0.0.1, mas nao
    consegue por um cabecalho proprio sem antes pedir preflight CORS - que
    este servidor nega. E, sem o token, nao passa de qualquer forma;
  * recusa requisicao com cabecalho Origin de outra origem;
  * so serve arquivo de dentro de relatorios\\ e candidaturas\\, com o caminho
    resolvido e conferido - nao da para subir de diretorio;
  * o unico comando que ele executa e `radar.py`, sem nenhum argumento vindo
    da requisicao. Nao existe caminho entre o que chega pela rede e a linha de
    comando.
"""

from __future__ import annotations

import http.server
import json
import mimetypes
import secrets
import socket
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path

from .config import PASTA_CANDIDATURAS, PASTA_RELATORIOS, RAIZ
from .report import ABA_INICIAL

TOKEN = secrets.token_urlsafe(24)
PASTAS_PERMITIDAS = (PASTA_RELATORIOS.resolve(), PASTA_CANDIDATURAS.resolve())
MAX_LINHAS = 400


class Execucao:
    """Uma execucao do radar por vez, com a saida acumulada para a pagina."""

    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.rodando = False
        self.linhas: list[str] = []
        self.codigo: int | None = None
        self.inicio: datetime | None = None

    def estado(self) -> dict:
        with self.trava:
            return {
                "rodando": self.rodando,
                "linhas": self.linhas[-40:],
                "codigo": self.codigo,
                "desde": self.inicio.strftime("%H:%M:%S") if self.inicio else None,
            }

    def iniciar(self) -> tuple[bool, str]:
        with self.trava:
            if self.rodando:
                return False, "ja esta rodando"
            self.rodando = True
            self.linhas = []
            self.codigo = None
            self.inicio = datetime.now()
        threading.Thread(target=self._rodar, daemon=True).start()
        return True, "iniciado"

    def _rodar(self) -> None:
        # Comando fixo: nada do que chega pela rede entra aqui.
        comando = [sys.executable, str(RAIZ / "radar.py")]
        try:
            processo = subprocess.Popen(
                comando, cwd=str(RAIZ), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1)
            for linha in processo.stdout:  # type: ignore[union-attr]
                with self.trava:
                    self.linhas.append(linha.rstrip())
                    del self.linhas[:-MAX_LINHAS]
            processo.wait()
            codigo = processo.returncode
        except Exception as exc:  # noqa: BLE001
            with self.trava:
                self.linhas.append(f"falha ao iniciar: {type(exc).__name__}: {exc}")
            codigo = 1
        with self.trava:
            self.rodando = False
            self.codigo = codigo


EXECUCAO = Execucao()


def _caminho_seguro(caminho_url: str) -> Path | None:
    """Resolve a URL para um arquivo dentro das pastas permitidas, ou None."""
    relativo = urllib.parse.unquote(caminho_url.split("?", 1)[0]).lstrip("/")
    if not relativo:
        return None
    try:
        alvo = (RAIZ / relativo).resolve()
    except (OSError, ValueError):
        return None
    for permitida in PASTAS_PERMITIDAS:
        try:
            if alvo == permitida or alvo.is_relative_to(permitida):
                return alvo
        except (OSError, ValueError):
            continue
    return None


def _painel_servido() -> bytes:
    """O painel com os links file:// reescritos e o token injetado."""
    arquivo = PASTA_RELATORIOS / "ultimo.html"
    if not arquivo.exists():
        return ("<!DOCTYPE html><meta charset='utf-8'><body style='font:16px "
                "system-ui;padding:40px'><h1>Nenhum relatorio ainda</h1>"
                "<p>Rode uma vez <code>python radar.py</code> e recarregue."
                "</body>").encode("utf-8")

    html = arquivo.read_text(encoding="utf-8")
    # Pagina servida por http nao abre link file://: os caminhos das pastas de
    # candidatura passam a apontar para este mesmo servidor.
    prefixo = RAIZ.as_uri().rstrip("/") + "/"
    html = html.replace(prefixo, "/")
    injecao = (f'<script>window.RADAR_SERVIDO=true;'
               f'window.RADAR_TOKEN="{TOKEN}";</script></head>')
    html = html.replace("</head>", injecao, 1)
    return html.encode("utf-8")


def _listar(pasta: Path) -> bytes:
    itens = sorted(pasta.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    linhas = "".join(
        f'<li><a href="/{urllib.parse.quote(str(p.relative_to(RAIZ)).replace(chr(92), "/"))}">'
        f'{p.name}{"/" if p.is_dir() else ""}</a></li>' for p in itens)
    return (f"<!DOCTYPE html><meta charset='utf-8'><title>{pasta.name}</title>"
            f"<body style='font:15px system-ui;padding:28px;max-width:780px'>"
            f"<h1 style='font-size:19px'>{pasta.name}</h1><ul>{linhas}</ul>"
            f"</body>").encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "RadarDeVagas"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------- utilidades

    def log_message(self, formato: str, *args) -> None:
        return  # o console e do radar, nao do servidor

    def _responder(self, codigo: int, corpo: bytes, tipo: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionAbortedError):
            pass

    def _json(self, codigo: int, dados: dict) -> None:
        self._responder(codigo, json.dumps(dados, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8")

    def _autorizado(self) -> bool:
        if self.headers.get("X-Radar-Token") != TOKEN:
            return False
        origem = self.headers.get("Origin")
        if origem and urllib.parse.urlparse(origem).hostname not in (
                "127.0.0.1", "localhost"):
            return False
        return True

    # ---------------------------------------------------------------- metodos

    def do_OPTIONS(self) -> None:
        # Sem CORS: nenhum outro site fala com este servidor.
        self._responder(405, b"", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        if self.path.split("?", 1)[0] != "/api/rodar":
            self._json(404, {"erro": "endpoint desconhecido"})
            return
        if not self._autorizado():
            self._json(403, {"erro": "token invalido"})
            return
        ok, mensagem = EXECUCAO.iniciar()
        self._json(200 if ok else 409, {"ok": ok, "mensagem": mensagem})

    def do_GET(self) -> None:
        caminho = self.path.split("?", 1)[0]

        if caminho in ("/", "/index.html", "/painel"):
            self._responder(200, _painel_servido(), "text/html; charset=utf-8")
            return

        if caminho == "/api/estado":
            if not self._autorizado():
                self._json(403, {"erro": "token invalido"})
                return
            self._json(200, EXECUCAO.estado())
            return

        alvo = _caminho_seguro(caminho)
        if alvo is None or not alvo.exists():
            self._responder(404, b"nao encontrado", "text/plain; charset=utf-8")
            return
        if alvo.is_dir():
            self._responder(200, _listar(alvo), "text/html; charset=utf-8")
            return

        tipo, _ = mimetypes.guess_type(alvo.name)
        if alvo.suffix.lower() in (".html", ".htm", ".txt", ".md", ".csv", ".url"):
            tipo = {"html": "text/html", "htm": "text/html"}.get(
                alvo.suffix.lower().lstrip("."), "text/plain") + "; charset=utf-8"
        try:
            self._responder(200, alvo.read_bytes(), tipo or "application/octet-stream")
        except OSError as exc:
            self._responder(500, str(exc).encode("utf-8"), "text/plain; charset=utf-8")


def _porta_livre(preferida: int) -> int:
    for porta in range(preferida, preferida + 12):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", porta))
                return porta
            except OSError:
                continue
    raise SystemExit(f"nenhuma porta livre entre {preferida} e {preferida + 11}")


def servir(porta: int = 8777, abrir: bool = True) -> int:
    porta = _porta_livre(porta)
    endereco = f"http://127.0.0.1:{porta}/"
    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", porta), Handler)

    print()
    print("  Radar de Vagas - painel local")
    print(f"  {endereco}")
    print()
    print("  Escutando so em 127.0.0.1: nada fora desta maquina alcanca.")
    print("  O botao 'Rodar a busca agora' no topo do painel funciona aqui.")
    print("  Para encerrar: Ctrl+C")
    print()

    if abrir:
        # Com a ancora: sem ela o painel abre no resumo.
        webbrowser.open(f"{endereco}#{ABA_INICIAL}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n  encerrado.")
    finally:
        servidor.server_close()
    return 0
