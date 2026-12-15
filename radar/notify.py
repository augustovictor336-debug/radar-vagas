"""Envio opcional do relatorio por e-mail.

Para ligar:  python radar.py configurar-email
Para testar: python radar.py testar-email

A senha NAO fica no config.json. Ela e gravada em dados/email.json, com a
permissao do arquivo reduzida ao seu usuario do Windows. Com Gmail, use uma
SENHA DE APP (https://myaccount.google.com/apppasswords), que exige a
verificacao em duas etapas ligada, nunca a senha principal da conta.

Se preferir nao gravar nada em disco, defina as variaveis de ambiente
RADAR_EMAIL_USUARIO e RADAR_EMAIL_SENHA: elas tem prioridade sobre o arquivo.
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import smtplib
import subprocess
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from .config import PASTA_DADOS, PASTA_RELATORIOS, Config

log = logging.getLogger("radar")

ARQUIVO_CREDENCIAL = PASTA_DADOS / "email.json"
VAR_USUARIO = "RADAR_EMAIL_USUARIO"
VAR_SENHA = "RADAR_EMAIL_SENHA"

PADRAO_HOST = "smtp.gmail.com"
PADRAO_PORTA = 587


# ------------------------------------------------------------------ credencial

def ler_credencial(cfg: Config | None = None) -> tuple[str, str]:
    """Remetente e senha de app: ambiente, depois arquivo, depois config antigo."""
    usuario = os.environ.get(VAR_USUARIO, "").strip()
    senha = os.environ.get(VAR_SENHA, "").strip()
    if usuario and senha:
        return usuario, senha

    if ARQUIVO_CREDENCIAL.exists():
        try:
            dados = json.loads(ARQUIVO_CREDENCIAL.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("nao foi possivel ler %s: %s", ARQUIVO_CREDENCIAL.name, exc)
        else:
            usuario = usuario or str(dados.get("usuario", "")).strip()
            senha = senha or str(dados.get("senha_app", "")).strip()

    # Compatibilidade: se alguem ja tinha preenchido direto no config.json.
    if cfg is not None:
        conf = cfg.get("notificacao_email", {}) or {}
        usuario = usuario or str(conf.get("usuario", "")).strip()
        senha = senha or str(conf.get("senha_app", "")).strip()

    return usuario, senha


def _proteger(caminho: Path) -> bool:
    """Tira a heranca de permissao e deixa so o usuario atual com acesso."""
    conta = os.environ.get("USERNAME", "")
    if not conta:
        return False
    try:
        r = subprocess.run(
            ["icacls", str(caminho), "/inheritance:r", "/grant:r", f"{conta}:(R,W)"],
            capture_output=True, text=True, timeout=20, check=False)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _destinatario(cfg: Config) -> str:
    conf = cfg.get("notificacao_email", {}) or {}
    return (str(conf.get("para", "")).strip()
            or str(cfg.perfil.get("email", "")).strip())


def _servidor(cfg: Config) -> tuple[str, int]:
    conf = cfg.get("notificacao_email", {}) or {}
    return (str(conf.get("smtp_host") or PADRAO_HOST),
            int(conf.get("smtp_porta") or PADRAO_PORTA))


def _explicar_falha(exc: Exception, porta: int = PADRAO_PORTA) -> str:
    """Traduz o erro do servidor para algo em que se possa agir."""
    texto = str(exc)
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if "534" in texto or "application-specific" in texto.lower():
            return ("o Gmail exige SENHA DE APP. Ligue a verificacao em duas etapas "
                    "e gere uma em https://myaccount.google.com/apppasswords")
        return ("usuario ou senha de app recusados. Gere outra senha de app e rode "
                "'python radar.py configurar-email' de novo")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "o servidor recusou o destinatario: confira notificacao_email.para"
    if isinstance(exc, (TimeoutError, OSError)):
        return ("nao foi possivel falar com o servidor SMTP. Pode ser a rede, o "
                f"antivirus ou a porta {porta} bloqueada")
    return texto


# ---------------------------------------------------------------------- envio

def _montar(cfg: Config, assunto: str, corpo_md: str,
            html_path: Path | None) -> EmailMessage | None:
    usuario, _ = ler_credencial(cfg)
    para = _destinatario(cfg)
    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = usuario
    msg["To"] = para
    msg.set_content(corpo_md)
    if html_path is not None:
        try:
            msg.add_alternative(html_path.read_text(encoding="utf-8"), subtype="html")
        except OSError as exc:
            log.warning("nao foi possivel anexar o HTML: %s", exc)
    return msg


def _entregar(cfg: Config, msg: EmailMessage) -> tuple[bool, str]:
    usuario, senha = ler_credencial(cfg)
    host, porta = _servidor(cfg)
    try:
        with smtplib.SMTP(host, porta, timeout=45) as servidor:
            servidor.starttls()
            servidor.login(usuario, senha)
            servidor.send_message(msg)
    except Exception as exc:  # noqa: BLE001
        return False, _explicar_falha(exc, porta)
    return True, ""


def enviar(cfg: Config, assunto: str, corpo_md: str, html_path: Path) -> bool:
    """Envia o relatorio do dia. Nunca levanta excecao: so registra no log."""
    conf = cfg.get("notificacao_email", {}) or {}
    if not conf.get("ativo"):
        return False
    # Valvula para testar uma execucao inteira sem disparar mensagem:
    #   $env:RADAR_SEM_EMAIL = "1"
    if os.environ.get("RADAR_SEM_EMAIL", "").strip() not in ("", "0"):
        log.info("envio de e-mail suspenso por RADAR_SEM_EMAIL")
        return False

    usuario, senha = ler_credencial(cfg)
    para = _destinatario(cfg)
    if not usuario or not senha:
        log.warning("e-mail ligado mas sem remetente/senha. Rode uma vez: "
                    "python radar.py configurar-email")
        return False
    if not para:
        log.warning("e-mail ligado mas sem destinatario: preencha "
                    "notificacao_email.para no config.json")
        return False

    msg = _montar(cfg, assunto, corpo_md, html_path)
    ok, erro = _entregar(cfg, msg)
    if ok:
        log.info("relatorio enviado por e-mail para %s", para)
    else:
        log.warning("falha ao enviar e-mail: %s", erro)
    return ok


# -------------------------------------------------------------------- comandos

def configurar(cfg: Config) -> int:
    """Pergunta remetente e senha de app e grava fora do config.json."""
    print("\nConfigurar o envio do relatorio por e-mail")
    print("-" * 58)
    print("Remetente : uma conta Gmail com verificacao em duas etapas ligada.")
    print("Senha     : a SENHA DE APP de 16 letras gerada em")
    print("            https://myaccount.google.com/apppasswords")
    print("            (a senha normal da conta nao funciona aqui e nao deve")
    print("             ser usada; a senha de app da acesso apenas ao envio)")
    print(f"\nOnde fica  : {ARQUIVO_CREDENCIAL}")
    print("             nunca no config.json, nunca no relatorio.\n")

    atual, _ = ler_credencial()
    rotulo = f" [{atual}]" if atual else ""
    try:
        usuario = input(f"Gmail que vai enviar{rotulo}: ").strip() or atual
    except EOFError:
        print("\nesse comando precisa de teclado. Rode no PowerShell, nao agendado.")
        return 2
    if not usuario:
        print("\nsem remetente: nada foi gravado.")
        return 1

    senha = getpass.getpass("Senha de app (nao aparece na tela): ")
    senha = senha.replace(" ", "").strip()   # o Google mostra em grupos de 4
    if not senha:
        print("\nsem senha: nada foi gravado.")
        return 1

    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    ARQUIVO_CREDENCIAL.write_text(
        json.dumps({"usuario": usuario, "senha_app": senha,
                    "gravado_em": datetime.now().isoformat(timespec="seconds")},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    protegido = _proteger(ARQUIVO_CREDENCIAL)

    print(f"\ngravado em {ARQUIVO_CREDENCIAL}")
    print("permissao reduzida ao seu usuario do Windows: "
          + ("sim" if protegido else "NAO (confira voce mesmo)"))

    para = _destinatario(cfg)
    print(f"destinatario do relatorio: {para or '(vazio: preencha notificacao_email.para)'}")
    if not cfg.get_path("notificacao_email.ativo"):
        print("\nATENCAO: notificacao_email.ativo ainda esta false no config.json.")
        print("Mude para true para o envio entrar na rodada diaria.")
    print("\nAgora teste:  python radar.py testar-email\n")
    return 0


def testar(cfg: Config) -> int:
    """Manda uma mensagem de teste e diz exatamente o que falhou."""
    usuario, senha = ler_credencial(cfg)
    para = _destinatario(cfg)
    host, porta = _servidor(cfg)

    print("\nTeste de envio de e-mail")
    print("-" * 58)
    print(f"  servidor     : {host}:{porta}")
    print(f"  remetente    : {usuario or '(vazio)'}")
    print(f"  senha de app : {'definida (' + str(len(senha)) + ' caracteres)' if senha else '(vazia)'}")
    print(f"  destinatario : {para or '(vazio)'}")
    print(f"  ligado       : {bool(cfg.get_path('notificacao_email.ativo'))}")

    if not usuario or not senha:
        print("\nfalta a credencial. Rode: python radar.py configurar-email\n")
        return 1
    if not para:
        print("\nfalta o destinatario: preencha notificacao_email.para no config.json\n")
        return 1

    # A versao de e-mail do relatorio, nao o painel: cliente de e-mail nao
    # renderiza o painel (descarta JavaScript e quase todo CSS moderno).
    ultimo = PASTA_RELATORIOS / "ultimo-email.html"
    if not ultimo.exists():
        ultimo = PASTA_RELATORIOS / "ultimo.html"
    corpo = ("Teste do Radar de Vagas.\n\n"
             "Se voce esta lendo isto, o envio diario esta funcionando.\n"
             f"Enviado em {datetime.now():%d/%m/%Y as %H:%M}.\n")
    msg = _montar(cfg, "Radar de Vagas - teste de envio", corpo,
                  ultimo if ultimo.exists() else None)

    print("\nenviando...")
    ok, erro = _entregar(cfg, msg)
    if ok:
        print(f"enviado. Procure na caixa de entrada de {para}")
        print("(se nao chegar em alguns minutos, olhe no spam)\n")
        return 0
    print(f"NAO enviou: {erro}\n")
    return 1
