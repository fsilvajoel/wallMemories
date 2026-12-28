from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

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
