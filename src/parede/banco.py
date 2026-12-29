from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from .qualidade import Qualidade
from .revisao import Estado, Revisao
from .tipos import Foto, Pessoa


class Banco:
    """SQLite de uma conta: espelha fotos e pessoas do Immich, com trava interna."""

    def __init__(self, caminho: Path) -> None:
        self._caminho = caminho
        self._lock: threading.Lock = threading.Lock()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self._conexao = sqlite3.connect(str(caminho), check_same_thread=False)
        self._conexao.row_factory = sqlite3.Row
        self._conexao.execute("PRAGMA journal_mode=WAL")
        self._conexao.execute(
            "CREATE TABLE IF NOT EXISTS fotos ("
            "id TEXT PRIMARY KEY, "
            "nome_arquivo TEXT NOT NULL, "
            "quando TEXT, "
            "largura INTEGER NOT NULL, "
            "altura INTEGER NOT NULL, "
            "favorita INTEGER NOT NULL, "
            "lat REAL, lon REAL, cidade TEXT, estado TEXT, pais TEXT, "
            "camera TEXT, duplicata_id TEXT, checksum TEXT NOT NULL DEFAULT '', "
            "pessoas TEXT NOT NULL DEFAULT '[]')"
        )
        self._conexao.execute(
            "CREATE TABLE IF NOT EXISTS pessoas ("
            "id TEXT PRIMARY KEY, nome TEXT NOT NULL, nascimento TEXT, "
            "favorita INTEGER NOT NULL)"
        )
        self._conexao.execute(
            "CREATE TABLE IF NOT EXISTS qualidades ("
            "foto_id TEXT PRIMARY KEY, "
            "nitidez REAL NOT NULL, "
            "exposicao REAL NOT NULL, "
            "dhash TEXT NOT NULL)"
        )
        self._conexao.execute(
            "CREATE TABLE IF NOT EXISTS revisoes ("
            "id TEXT PRIMARY KEY, "
            "titulo TEXT NOT NULL, "
            "inicio TEXT NOT NULL, "
            "fim TEXT NOT NULL, "
            "motivos TEXT NOT NULL, "
            "nota REAL NOT NULL, "
            "total_fotos INTEGER NOT NULL, "
            "estado TEXT NOT NULL, "
            "editado INTEGER NOT NULL, "
            "escolhidas TEXT NOT NULL, "
            "reservas TEXT NOT NULL, "
            "legendas TEXT NOT NULL, "
            "cortes TEXT NOT NULL, "
            "sem_local TEXT NOT NULL, "
            "repetido_em TEXT)"
        )
        self._conexao.commit()

    def salvar_fotos(self, fotos: Iterable[Foto]) -> None:
        """Insere ou atualiza fotos por id e remove as que não vieram na lista."""
        lista = list(fotos)
        with self._lock, self._conexao:
                self._conexao.executemany(
                    """
                    INSERT INTO fotos (
                        id, nome_arquivo, quando, largura, altura, favorita,
                        lat, lon, cidade, estado, pais, camera, duplicata_id,
                        checksum, pessoas
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        nome_arquivo=excluded.nome_arquivo,
                        quando=excluded.quando,
                        largura=excluded.largura,
                        altura=excluded.altura,
                        favorita=excluded.favorita,
                        lat=excluded.lat,
                        lon=excluded.lon,
                        cidade=excluded.cidade,
                        estado=excluded.estado,
                        pais=excluded.pais,
                        camera=excluded.camera,
                        duplicata_id=excluded.duplicata_id,
                        checksum=excluded.checksum,
                        pessoas=excluded.pessoas
                    """,
                    [self._valores_foto(foto) for foto in lista],
                )
                ids = {foto.id for foto in lista}
                if ids:
                    self._conexao.execute(
                        "CREATE TEMP TABLE IF NOT EXISTS _novos_ids (id TEXT PRIMARY KEY)"
                    )
                    self._conexao.execute("DELETE FROM _novos_ids")
                    self._conexao.executemany(
                        "INSERT INTO _novos_ids (id) VALUES (?)",
                        [(identificador,) for identificador in ids],
                    )
                    self._conexao.execute(
                        "DELETE FROM fotos WHERE id NOT IN (SELECT id FROM _novos_ids)"
                    )
                    self._conexao.execute("DROP TABLE _novos_ids")

    def fotos(self) -> list[Foto]:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT id, nome_arquivo, quando, largura, altura, favorita, lat, lon, "
                "cidade, estado, pais, camera, duplicata_id, checksum, pessoas "
                "FROM fotos ORDER BY id"
            )
            return [self._ler_foto(linha) for linha in cursor.fetchall()]

    def salvar_pessoas(self, pessoas: list[Pessoa]) -> None:
        with self._lock, self._conexao:
            if not pessoas:
                self._conexao.execute("DELETE FROM pessoas")
                return
            self._conexao.executemany(
                """
                INSERT INTO pessoas (id, nome, nascimento, favorita)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nome=excluded.nome,
                    nascimento=excluded.nascimento,
                    favorita=excluded.favorita
                """,
                [
                    (
                        pessoa.id,
                        pessoa.nome,
                        pessoa.nascimento.isoformat()
                        if pessoa.nascimento is not None
                        else None,
                        int(pessoa.favorita),
                    )
                    for pessoa in pessoas
                ],
            )
            ids = {pessoa.id for pessoa in pessoas}
            if ids:
                self._conexao.execute(
                    "CREATE TEMP TABLE IF NOT EXISTS _novos_ids_pessoas (id TEXT PRIMARY KEY)"
                )
                self._conexao.execute("DELETE FROM _novos_ids_pessoas")
                self._conexao.executemany(
                    "INSERT INTO _novos_ids_pessoas (id) VALUES (?)",
                    [(identificador,) for identificador in ids],
                )
                self._conexao.execute(
                    "DELETE FROM pessoas WHERE id NOT IN (SELECT id FROM _novos_ids_pessoas)"
                )
                self._conexao.execute("DROP TABLE _novos_ids_pessoas")

    def pessoas(self) -> list[Pessoa]:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT id, nome, nascimento, favorita FROM pessoas ORDER BY id"
            )
            return [self._ler_pessoa(linha) for linha in cursor.fetchall()]

    @staticmethod
    def _valores_foto(foto: Foto) -> tuple[object, ...]:
        return (
            foto.id,
            foto.nome_arquivo,
            foto.quando.isoformat() if foto.quando is not None else None,
            foto.largura,
            foto.altura,
            int(foto.favorita),
            foto.lat,
            foto.lon,
            foto.cidade,
            foto.estado,
            foto.pais,
            foto.camera,
            foto.duplicata_id,
            foto.checksum,
            json.dumps(list(foto.pessoas)),
        )

    @classmethod
    def _ler_foto(cls, linha: sqlite3.Row) -> Foto:
        quando_bruto: str | None = linha["quando"]
        quando: datetime | None = None
        if quando_bruto is not None:
            quando = datetime.fromisoformat(quando_bruto)
        pessoas_bruto: str = linha["pessoas"] or "[]"
        pessoas_ids: list[str] = json.loads(pessoas_bruto)
        return Foto(
            id=linha["id"],
            nome_arquivo=linha["nome_arquivo"],
            quando=quando,
            largura=linha["largura"],
            altura=linha["altura"],
            favorita=bool(linha["favorita"]),
            lat=linha["lat"],
            lon=linha["lon"],
            cidade=linha["cidade"],
            estado=linha["estado"],
            pais=linha["pais"],
            camera=linha["camera"],
            duplicata_id=linha["duplicata_id"],
            checksum=linha["checksum"],
            pessoas=tuple(pessoas_ids),
        )

    @staticmethod
    def _ler_pessoa(linha: sqlite3.Row) -> Pessoa:
        nascimento_bruto: str | None = linha["nascimento"]
        nascimento = (
            datetime.fromisoformat(nascimento_bruto).date()
            if nascimento_bruto is not None
            else None
        )
        return Pessoa(
            id=linha["id"],
            nome=linha["nome"],
            nascimento=nascimento,
            favorita=bool(linha["favorita"]),
        )

    def foto(self, id: str) -> Foto | None:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT id, nome_arquivo, quando, largura, altura, favorita, lat, lon, "
                "cidade, estado, pais, camera, duplicata_id, checksum, pessoas "
                "FROM fotos WHERE id = ?",
                (id,),
            )
            linha = cursor.fetchone()
            if linha is None:
                return None
            return self._ler_foto(linha)

    def qualidades(self) -> dict[str, Qualidade]:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT foto_id, nitidez, exposicao, dhash FROM qualidades"
            )
            resultado: dict[str, Qualidade] = {}
            for linha in cursor.fetchall():
                try:
                    dhash = int(linha["dhash"])
                except (TypeError, ValueError):
                    continue
                resultado[linha["foto_id"]] = Qualidade(
                    nitidez=linha["nitidez"],
                    exposicao=linha["exposicao"],
                    dhash=dhash,
                )
            return resultado

    def salvar_qualidade(self, foto_id: str, qualidade: Qualidade) -> None:
        with self._lock, self._conexao:
            self._conexao.execute(
                """
                INSERT INTO qualidades (foto_id, nitidez, exposicao, dhash)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(foto_id) DO UPDATE SET
                    nitidez=excluded.nitidez,
                    exposicao=excluded.exposicao,
                    dhash=excluded.dhash
                """,
                (foto_id, qualidade.nitidez, qualidade.exposicao, str(qualidade.dhash)),
            )

    def revisoes(self) -> list[Revisao]:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT id, titulo, inicio, fim, motivos, nota, total_fotos, estado, "
                "editado, escolhidas, reservas, legendas, cortes, sem_local, repetido_em "
                "FROM revisoes ORDER BY nota DESC, id"
            )
            return [self._ler_revisao(linha) for linha in cursor.fetchall()]

    def revisao(self, id: str) -> Revisao | None:
        with self._lock:
            cursor = self._conexao.execute(
                "SELECT id, titulo, inicio, fim, motivos, nota, total_fotos, estado, "
                "editado, escolhidas, reservas, legendas, cortes, sem_local, repetido_em "
                "FROM revisoes WHERE id = ?",
                (id,),
            )
            linha = cursor.fetchone()
            if linha is None:
                return None
            return self._ler_revisao(linha)

    def salvar_revisao(self, revisao: Revisao) -> None:
        with self._lock, self._conexao:
            self._conexao.execute(
                """
                INSERT INTO revisoes (
                    id, titulo, inicio, fim, motivos, nota, total_fotos, estado,
                    editado, escolhidas, reservas, legendas, cortes, sem_local, repetido_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    titulo=excluded.titulo,
                    inicio=excluded.inicio,
                    fim=excluded.fim,
                    motivos=excluded.motivos,
                    nota=excluded.nota,
                    total_fotos=excluded.total_fotos,
                    estado=excluded.estado,
                    editado=excluded.editado,
                    escolhidas=excluded.escolhidas,
                    reservas=excluded.reservas,
                    legendas=excluded.legendas,
                    cortes=excluded.cortes,
                    sem_local=excluded.sem_local,
                    repetido_em=excluded.repetido_em
                """,
                self._valores_revisao(revisao),
            )

    def excluir_revisao(self, id: str) -> None:
        with self._lock, self._conexao:
            self._conexao.execute("DELETE FROM revisoes WHERE id = ?", (id,))

    def marcar_repetido(self, id: str, conta: str | None) -> None:
        """Atualiza apenas a coluna repetido_em da revisão, sem regravar os outros campos."""
        with self._lock, self._conexao:
            self._conexao.execute(
                "UPDATE revisoes SET repetido_em = ? WHERE id = ?",
                (conta, id),
            )

    @staticmethod
    def _valores_revisao(revisao: Revisao) -> tuple[object, ...]:
        def cortes_json(cortes: dict[str, tuple[float, float, float]]) -> str:
            return json.dumps(
                {foto_id: list(corte) for foto_id, corte in cortes.items()}
            )

        return (
            revisao.id,
            revisao.titulo,
            revisao.inicio.isoformat(),
            revisao.fim.isoformat(),
            json.dumps(list(revisao.motivos)),
            revisao.nota,
            revisao.total_fotos,
            revisao.estado.value,
            int(revisao.editado),
            json.dumps(list(revisao.escolhidas)),
            json.dumps(list(revisao.reservas)),
            json.dumps(dict(revisao.legendas)),
            cortes_json(dict(revisao.cortes)),
            json.dumps(list(revisao.sem_local)),
            revisao.repetido_em,
        )

    @classmethod
    def _ler_revisao(cls, linha: sqlite3.Row) -> Revisao:
        def cortes_tuplas(cortes: dict[str, list[float]]) -> dict[str, tuple[float, float, float]]:
            return {
                foto_id: (float(valores[0]), float(valores[1]), float(valores[2]))
                for foto_id, valores in cortes.items()
            }

        return Revisao(
            id=linha["id"],
            titulo=linha["titulo"],
            inicio=datetime.fromisoformat(linha["inicio"]),
            fim=datetime.fromisoformat(linha["fim"]),
            motivos=tuple(json.loads(linha["motivos"] or "[]")),
            nota=linha["nota"],
            total_fotos=linha["total_fotos"],
            estado=Estado(linha["estado"]),
            editado=bool(linha["editado"]),
            escolhidas=tuple(json.loads(linha["escolhidas"] or "[]")),
            reservas=tuple(json.loads(linha["reservas"] or "[]")),
            legendas={str(k): str(v) for k, v in json.loads(linha["legendas"] or "{}").items()},
            cortes=cortes_tuplas(json.loads(linha["cortes"] or "{}")),
            sem_local=tuple(json.loads(linha["sem_local"] or "[]")),
            repetido_em=linha["repetido_em"],
        )
