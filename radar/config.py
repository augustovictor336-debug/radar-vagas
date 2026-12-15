"""Leitura do config.json e caminhos do projeto."""

from __future__ import annotations

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CAMINHO_CONFIG = RAIZ / "config.json"
PASTA_DADOS = RAIZ / "dados"
PASTA_RELATORIOS = RAIZ / "relatorios"
PASTA_CANDIDATURAS = RAIZ / "candidaturas"
PASTA_LOGS = RAIZ / "logs"
BANCO = PASTA_DADOS / "vagas.sqlite3"


class Config(dict):
    """dict com acesso por caminho pontilhado: cfg.get_path('busca.nota_minima_relatorio')."""

    def get_path(self, caminho: str, padrao=None):
        no = self
        for parte in caminho.split("."):
            if not isinstance(no, dict) or parte not in no:
                return padrao
            no = no[parte]
        return no

    @property
    def perfil(self) -> dict:
        return self.get("perfil", {})

    def fonte(self, nome: str) -> dict:
        return self.get("fontes", {}).get(nome, {})

    def fonte_ativa(self, nome: str) -> bool:
        return bool(self.fonte(nome).get("ativo"))

    def lista_normalizada(self, caminho: str) -> list[str]:
        from .util import normalizar
        valores = self.get_path(caminho, []) or []
        return [normalizar(v) for v in valores if str(v).strip()]

    def lista_tokenizada(self, caminho: str) -> list[str]:
        """Termos prontos para comparacao por palavra inteira (ver util.tokenizar)."""
        from .util import tokenizar
        valores = self.get_path(caminho, []) or []
        vistos: list[str] = []
        for v in valores:
            if not str(v).strip():
                continue
            termo = tokenizar(v).strip()
            if termo and termo not in vistos:
                vistos.append(termo)
        return vistos


def criar_pastas() -> None:
    for pasta in (PASTA_DADOS, PASTA_RELATORIOS, PASTA_CANDIDATURAS, PASTA_LOGS):
        pasta.mkdir(parents=True, exist_ok=True)


def carregar(caminho: Path | None = None) -> Config:
    destino = caminho or CAMINHO_CONFIG
    if not destino.exists():
        raise SystemExit(f"config.json nao encontrado em {destino}")
    try:
        with destino.open("r", encoding="utf-8") as fh:
            dados = json.load(fh)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"config.json tem erro de sintaxe na linha {exc.lineno}, coluna {exc.colno}: {exc.msg}"
        ) from exc
    criar_pastas()
    return Config(dados)
