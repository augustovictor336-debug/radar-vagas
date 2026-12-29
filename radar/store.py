"""Banco local (SQLite) com historico de vagas e controle de candidaturas.

Serve a tres coisas:
  1. nao repetir no relatorio de amanha a vaga que ja apareceu hoje;
  2. reconhecer a mesma vaga publicada em duas fontes diferentes;
  3. guardar em que pe esta cada candidatura.
"""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .model import Vaga

ESQUEMA = """
CREATE TABLE IF NOT EXISTS vagas (
    id              TEXT PRIMARY KEY,
    chave           TEXT NOT NULL,
    fonte           TEXT NOT NULL,
    titulo          TEXT NOT NULL,
    empresa         TEXT NOT NULL,
    url             TEXT NOT NULL,
    local           TEXT,
    salario         TEXT,
    tipo_contrato   TEXT,
    idioma          TEXT,
    publicada_em    TEXT,
    nota            INTEGER,
    categoria       TEXT,
    regiao          TEXT,
    modalidade      TEXT,
    motivos         TEXT,
    alertas         TEXT,
    vista_primeiro  TEXT NOT NULL,
    vista_ultimo    TEXT NOT NULL,
    execucoes       INTEGER NOT NULL DEFAULT 1,
    incluida_a_mao  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_vagas_chave ON vagas(chave);
CREATE INDEX IF NOT EXISTS idx_vagas_nota ON vagas(nota);

CREATE TABLE IF NOT EXISTS candidaturas (
    vaga_id      TEXT PRIMARY KEY REFERENCES vagas(id),
    status       TEXT NOT NULL,
    atualizado   TEXT NOT NULL,
    pasta_pacote TEXT,
    observacao   TEXT
);

CREATE TABLE IF NOT EXISTS execucoes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    quando         TEXT NOT NULL,
    coletadas      INTEGER,
    aprovadas      INTEGER,
    novas          INTEGER,
    relatorio      TEXT,
    situacao_fontes TEXT
);
"""

STATUS_NOVA = "nova"
STATUS_PACOTE = "pacote_gerado"
STATUS_CANDIDATADO = "candidatado"
STATUS_DESCARTADA = "descartada"


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def id_vaga(vaga: Vaga) -> str:
    base = vaga.url or (vaga.titulo + vaga.empresa)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:20]


def vaga_de_linha(linha) -> Vaga:
    """Reconstroi uma Vaga a partir de uma linha da tabela vagas.

    Usado para repintar o relatorio sem consultar as fontes de novo. A
    descricao nao e guardada no banco (ocuparia muito e nao e usada na
    pontuacao depois), por isso o resumo do cartao sai vazio no repintar.
    """
    publicada = None
    if linha["publicada_em"]:
        try:
            publicada = datetime.fromisoformat(linha["publicada_em"])
        except (TypeError, ValueError):
            publicada = None
    vaga = Vaga(
        fonte=linha["fonte"], titulo=linha["titulo"], empresa=linha["empresa"],
        url=linha["url"], local=linha["local"] or "",
        publicada_em=publicada, tipo_contrato=linha["tipo_contrato"] or "",
        salario=linha["salario"] or "",
        # Gravado na coleta, quando o anuncio ainda tinha texto para analisar.
        idioma_salvo=linha["idioma"] or "",
    )
    vaga.nota = linha["nota"] or 0
    vaga.categoria = linha["categoria"] or ""
    vaga.regiao = linha["regiao"] or "outros"
    vaga.modalidade = linha["modalidade"] or "indefinido"
    vaga.motivos = [m for m in (linha["motivos"] or "").split("; ") if m]
    vaga.alertas = [a for a in (linha["alertas"] or "").split("; ") if a]
    return vaga


class Banco:
    def __init__(self, caminho: Path):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(caminho))
        self.con.row_factory = sqlite3.Row
        self.con.executescript(ESQUEMA)
        self._migrar()
        self.con.commit()

    def _migrar(self) -> None:
        """Acrescenta coluna que banco antigo nao tem.

        O esquema e CREATE TABLE IF NOT EXISTS: num banco que ja existe ele nao
        acrescenta coluna nenhuma. Sem isto, quem ja usava o radar ficaria sem
        `incluida_a_mao` e toda consulta que a cita quebraria no proximo uso.
        """
        colunas = {linha["name"] for linha
                   in self.con.execute("PRAGMA table_info(vagas)")}
        if "incluida_a_mao" not in colunas:
            self.con.execute("ALTER TABLE vagas ADD COLUMN"
                             " incluida_a_mao INTEGER NOT NULL DEFAULT 0")

    def fechar(self) -> None:
        self.con.close()

    def __enter__(self) -> "Banco":
        return self

    def __exit__(self, *_exc) -> None:
        self.fechar()

    # ------------------------------------------------------------- registro

    def registrar(self, vagas: list[Vaga], marca: str = "",
                  a_mao: bool = False) -> tuple[list[Vaga], list[Vaga]]:
        """Grava/atualiza as vagas. Devolve (novas, ja_conhecidas).

        `marca` e o valor de vista_ultimo a gravar; vazio significa agora. Quem
        inclui uma vaga fora de uma execucao passa a marca da rodada atual
        (`marca_ultima`), senao a vaga nova vira sozinha "a ultima execucao" -
        veja o aviso em `vagas_da_ultima_execucao`.

        `a_mao` marca a vaga escolhida pela pessoa, nao achada por uma fonte.
        Ela leva a marca da rodada atual, como qualquer vaga gravada fora de
        uma execucao - e a proxima busca, que nao a reve, carimbaria as outras
        e so ela ficaria para tras. A marca a mantem no painel sem precisar
        mentir sobre quando foi vista: veja `vagas_a_mao_vivas`.
        """
        novas: list[Vaga] = []
        conhecidas: list[Vaga] = []
        agora = marca or _agora()
        with closing(self.con.cursor()) as cur:
            for vaga in vagas:
                vid = id_vaga(vaga)
                cur.execute("SELECT id FROM vagas WHERE id = ? OR chave = ?",
                            (vid, vaga.chave))
                existente = cur.fetchone()
                dados = (
                    vid, vaga.chave, vaga.fonte, vaga.titulo, vaga.empresa, vaga.url,
                    vaga.local, vaga.salario, vaga.tipo_contrato, vaga.idioma,
                    vaga.publicada_em.isoformat() if vaga.publicada_em else "",
                    vaga.nota, vaga.categoria, vaga.regiao, vaga.modalidade,
                    "; ".join(vaga.motivos), "; ".join(vaga.alertas), agora, agora,
                    1 if a_mao else 0,
                )
                if existente:
                    # Regiao e modalidade acompanham nota e categoria: as quatro
                    # saem da mesma pontuacao, e quando ela melhora a vaga ja
                    # conhecida tem de ganhar a classificacao nova. Sem isto um
                    # rotulo errado ficava gravado para sempre.
                    #
                    # Titulo e empresa tambem: a vaga renomeada no portal ficava
                    # com o nome da primeira vez que foi vista, para sempre. Uma
                    # vaga da FCamara passou 13 dias no painel como "Analista de
                    # Suporte Junior" depois de virar "Analista de Suporte
                    # Ferroviario" no anuncio. E `chave` vai junto porque e feita
                    # desses dois (`chave_dedupe`): deixa-la para tras faria a
                    # mesma vaga, vinda de outra fonte, entrar como vaga nova -
                    # que foi exatamente como a duplicata apareceu.
                    cur.execute(
                        "UPDATE vagas SET vista_ultimo = ?, execucoes = execucoes + 1,"
                        " nota = ?, categoria = ?, regiao = ?, modalidade = ?,"
                        " titulo = ?, empresa = ?, chave = ?"
                        " WHERE id = ?",
                        (agora, vaga.nota, vaga.categoria, vaga.regiao,
                         vaga.modalidade, vaga.titulo, vaga.empresa, vaga.chave,
                         existente["id"]))
                    if a_mao:
                        cur.execute("UPDATE vagas SET incluida_a_mao = 1"
                                    " WHERE id = ?", (existente["id"],))
                    conhecidas.append(vaga)
                else:
                    cur.execute(
                        "INSERT INTO vagas (id, chave, fonte, titulo, empresa, url,"
                        " local, salario, tipo_contrato, idioma, publicada_em, nota,"
                        " categoria, regiao, modalidade, motivos, alertas,"
                        " vista_primeiro, vista_ultimo, incluida_a_mao) VALUES"
                        " (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", dados)
                    cur.execute(
                        "INSERT OR IGNORE INTO candidaturas (vaga_id, status, atualizado)"
                        " VALUES (?,?,?)", (vid, STATUS_NOVA, agora))
                    novas.append(vaga)
        self.con.commit()
        return novas, conhecidas

    # ----------------------------------------------------------- candidaturas

    def status(self, vaga: Vaga) -> str:
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT status FROM candidaturas WHERE vaga_id = ?",
                        (id_vaga(vaga),))
            linha = cur.fetchone()
        return linha["status"] if linha else STATUS_NOVA

    def definir_status(self, vaga: Vaga, status: str, pasta: str = "",
                       observacao: str = "") -> None:
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "INSERT INTO candidaturas (vaga_id, status, atualizado, pasta_pacote, observacao)"
                " VALUES (?,?,?,?,?)"
                " ON CONFLICT(vaga_id) DO UPDATE SET status=excluded.status,"
                " atualizado=excluded.atualizado,"
                " pasta_pacote=COALESCE(NULLIF(excluded.pasta_pacote,''), pasta_pacote),"
                " observacao=COALESCE(NULLIF(excluded.observacao,''), observacao)",
                (id_vaga(vaga), status, _agora(), pasta, observacao))
        self.con.commit()

    def pacote_ja_gerado(self, vaga: Vaga) -> bool:
        """True se ja existe pacote para esta vaga ou para a mesma vaga de outra fonte."""
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT 1 FROM candidaturas c JOIN vagas v ON v.id = c.vaga_id"
                " WHERE (v.id = ? OR v.chave = ?) AND c.status IN (?,?) LIMIT 1",
                (id_vaga(vaga), vaga.chave, STATUS_PACOTE, STATUS_CANDIDATADO))
            return cur.fetchone() is not None

    # -------------------------------------------------------------- consultas

    def registrar_execucao(self, coletadas: int, aprovadas: int, novas: int,
                           relatorio: str, situacao: str) -> None:
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "INSERT INTO execucoes (quando, coletadas, aprovadas, novas,"
                " relatorio, situacao_fontes) VALUES (?,?,?,?,?,?)",
                (_agora(), coletadas, aprovadas, novas, relatorio, situacao))
        self.con.commit()

    def resumo(self) -> dict:
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT COUNT(*) n FROM vagas")
            total = cur.fetchone()["n"]
            cur.execute("SELECT COUNT(*) n FROM execucoes")
            execucoes = cur.fetchone()["n"]
            cur.execute("SELECT status, COUNT(*) n FROM candidaturas GROUP BY status")
            por_status = {r["status"]: r["n"] for r in cur.fetchall()}
        return {"total_vagas": total, "execucoes": execucoes, "por_status": por_status}

    def historico(self, limite: int = 30) -> list[dict]:
        """Ultimas execucoes, da mais antiga para a mais nova (ordem de grafico)."""
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT quando, coletadas, aprovadas, novas FROM execucoes"
                " ORDER BY id DESC LIMIT ?", (limite,))
            linhas = [dict(r) for r in cur.fetchall()]
        return list(reversed(linhas))

    def pipeline(self, limite_por_status: int = 80) -> dict[str, list[dict]]:
        """Candidaturas agrupadas por status, cada grupo da maior nota para a menor."""
        grupos: dict[str, list[dict]] = {
            STATUS_NOVA: [], STATUS_PACOTE: [],
            STATUS_CANDIDATADO: [], STATUS_DESCARTADA: [],
        }
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT c.status, c.atualizado, c.pasta_pacote, v.titulo, v.empresa,"
                " v.url, v.nota, v.regiao, v.fonte FROM candidaturas c"
                " JOIN vagas v ON v.id = c.vaga_id"
                " ORDER BY v.nota DESC, v.titulo")
            for linha in cur.fetchall():
                grupo = grupos.setdefault(linha["status"], [])
                if len(grupo) < limite_por_status:
                    grupo.append(dict(linha))
        return grupos

    def ultima_execucao(self) -> dict | None:
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT * FROM execucoes ORDER BY id DESC LIMIT 1")
            linha = cur.fetchone()
        return dict(linha) if linha else None

    def marca_ultima(self) -> str:
        """O vista_ultimo da rodada mais recente, ou "" se o banco esta vazio.

        Serve a quem grava uma vaga fora de uma execucao e quer que ela entre
        na rodada atual em vez de formar uma rodada de uma vaga so.
        """
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT MAX(vista_ultimo) m FROM vagas")
            return cur.fetchone()["m"] or ""

    def vagas_da_ultima_execucao(self) -> list[sqlite3.Row]:
        """As vagas vistas na rodada mais recente (mesmo vista_ultimo).

        Atencao: o corte e por igualdade com o MAIOR vista_ultimo, nao por id
        de execucao. Gravar uma vaga com a marca de agora, fora de uma rodada,
        faz o painel passar a mostrar apenas ela.
        """
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT MAX(vista_ultimo) m FROM vagas")
            marca = cur.fetchone()["m"]
            if not marca:
                return []
            cur.execute("SELECT * FROM vagas WHERE vista_ultimo = ?"
                        " ORDER BY nota DESC, titulo", (marca,))
            return cur.fetchall()

    def vagas_a_mao_vivas(self) -> list[sqlite3.Row]:
        """As vagas incluidas a mao que ainda nao foram descartadas.

        Elas entram no painel junto com a rodada do dia. Sem isto sumiam na
        busca seguinte: `vagas_da_ultima_execucao` corta por igualdade com o
        maior vista_ultimo, e nenhuma fonte reve uma vaga que veio do olho da
        pessoa - de um portal que proibe leitura automatica, quase sempre.
        Descartar e o que as tira da lista; candidatura enviada nao, porque a
        vaga ja enviada aparece com o selo, como qualquer outra.
        """
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT v.* FROM vagas v"
                " LEFT JOIN candidaturas c ON c.vaga_id = v.id"
                " WHERE v.incluida_a_mao = 1"
                "   AND COALESCE(c.status, ?) <> ?"
                " ORDER BY v.nota DESC, v.titulo",
                (STATUS_NOVA, STATUS_DESCARTADA))
            return cur.fetchall()

    def pacotes_ativos(self) -> list[tuple[Vaga, Path]]:
        """Toda vaga que tem pasta de candidatura gerada, com a pasta.

        O relatorio usa isto para o botao 'Pacote' aparecer tambem nas vagas
        cujo pacote foi gerado numa execucao anterior, nao so nas de hoje.
        """
        saida: list[tuple[Vaga, Path]] = []
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT v.*, c.pasta_pacote FROM candidaturas c"
                " JOIN vagas v ON v.id = c.vaga_id"
                " WHERE c.pasta_pacote IS NOT NULL AND c.pasta_pacote <> ''"
                " ORDER BY v.nota DESC")
            for linha in cur.fetchall():
                pasta = Path(linha["pasta_pacote"])
                if pasta.is_dir():
                    saida.append((vaga_de_linha(linha), pasta))
        return saida

    def contagem_por_fonte(self) -> list[tuple[str, int]]:
        """Quantas vagas do historico vieram de cada fonte, da maior para a menor."""
        with closing(self.con.cursor()) as cur:
            cur.execute("SELECT fonte, COUNT(*) n FROM vagas GROUP BY fonte"
                        " ORDER BY n DESC, fonte")
            return [(r["fonte"], r["n"]) for r in cur.fetchall()]

    def pendentes_de_candidatura(self, limite: int = 50) -> list[sqlite3.Row]:
        with closing(self.con.cursor()) as cur:
            cur.execute(
                "SELECT v.*, c.status, c.pasta_pacote FROM vagas v"
                " JOIN candidaturas c ON c.vaga_id = v.id"
                " WHERE c.status IN (?,?) AND v.categoria IN ('candidatar_ja','avaliar')"
                " ORDER BY v.nota DESC LIMIT ?",
                (STATUS_NOVA, STATUS_PACOTE, limite))
            return cur.fetchall()
