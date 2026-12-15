"""Estrutura unica de vaga, usada por todas as fontes depois da normalizacao."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .util import chave_dedupe, detectar_idioma, dias_desde, limpar_html, truncar

# Algumas fontes (Net-Empregos, por exemplo) nao publicam o nome da empresa.
# A carta de apresentacao reconhece este valor e troca a saudacao por uma
# generica, em vez de escrever "Prezada equipe de recrutamento da (...)".
EMPRESA_DESCONHECIDA = "(empresa não informada no anúncio)"


@dataclass
class Vaga:
    fonte: str
    titulo: str
    empresa: str
    url: str
    local: str = ""
    descricao: str = ""
    publicada_em: datetime | None = None
    tipo_contrato: str = ""
    salario: str = ""
    tags: list[str] = field(default_factory=list)
    logo: str = ""
    # Idioma detectado quando o anuncio ainda tinha o texto completo. O banco
    # guarda esta coluna mas nao a descricao, entao sem isto toda vaga relida
    # do banco voltaria como inglesa - e a carta sairia no idioma errado.
    idioma_salvo: str = ""

    # Preenchidos pela pontuacao.
    nota: int = 0
    categoria: str = ""
    motivos: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)
    regiao: str = "outros"
    modalidade: str = "indefinido"

    def __post_init__(self) -> None:
        self.titulo = (self.titulo or "").strip()
        self.empresa = (self.empresa or "").strip() or EMPRESA_DESCONHECIDA
        self.url = (self.url or "").strip()
        self.local = (self.local or "").strip()
        if self.descricao and "<" in self.descricao:
            self.descricao = limpar_html(self.descricao)
        self.descricao = (self.descricao or "").strip()
        self.tags = [str(t).strip() for t in (self.tags or []) if str(t).strip()]

    @property
    def chave(self) -> str:
        return chave_dedupe(self.titulo, self.empresa)

    @property
    def idioma(self) -> str:
        if self.idioma_salvo:
            return self.idioma_salvo
        # Sem descricao, o titulo quase nunca tem as palavras-marca. A regiao e
        # entao o melhor palpite: vaga de BH ou de Portugal e em portugues.
        padrao = "pt" if self.regiao in ("local", "brasil", "portugal") else "en"
        return detectar_idioma(f"{self.titulo}\n{self.descricao}", padrao=padrao)

    @property
    def dias(self) -> int | None:
        return dias_desde(self.publicada_em)

    @property
    def data_texto(self) -> str:
        if not self.publicada_em:
            return "data nao informada"
        d = self.dias
        if d == 0:
            return "hoje"
        if d == 1:
            return "ontem"
        return f"ha {d} dias"

    @property
    def texto_busca(self) -> str:
        return "\n".join([self.titulo, self.empresa, self.local,
                          " ".join(self.tags), self.descricao])

    @property
    def resumo(self) -> str:
        return truncar(self.descricao.replace("\n", " "), 320)

    def para_dict(self) -> dict:
        return {
            "fonte": self.fonte,
            "titulo": self.titulo,
            "empresa": self.empresa,
            "url": self.url,
            "local": self.local,
            "publicada_em": self.publicada_em.isoformat() if self.publicada_em else "",
            "tipo_contrato": self.tipo_contrato,
            "salario": self.salario,
            "nota": self.nota,
            "categoria": self.categoria,
            "regiao": self.regiao,
            "modalidade": self.modalidade,
            "idioma": self.idioma,
            "motivos": "; ".join(self.motivos),
            "alertas": "; ".join(self.alertas),
            "chave": self.chave,
        }
