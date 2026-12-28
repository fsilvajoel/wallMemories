from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


@dataclass(frozen=True)
class Foto:
    id: str
    nome_arquivo: str
    quando: datetime | None  # hora local, sem fuso
    largura: int
    altura: int
    favorita: bool
    lat: float | None
    lon: float | None
    cidade: str | None
    estado: str | None
    pais: str | None
    camera: str | None
    duplicata_id: str | None
    checksum: str
    pessoas: tuple[str, ...]  # ids


@dataclass(frozen=True)
class Pessoa:
    id: str
    nome: str
    nascimento: date | None
    favorita: bool


@dataclass(frozen=True)
class Rosto:
    x1: float
    y1: float
    x2: float
    y2: float  # frações 0..1 da imagem


@dataclass(frozen=True)
class DataEspecial:
    nome: str
    dia: int
    mes: int
    ano: int | None


@dataclass(frozen=True)
class Conta:
    nome: str
    url: str
    chave: str
    pasta: Path

    def __repr__(self) -> str:
        # A chave da API nunca aparece em mensagens de erro, logs nem repr.
        return f"Conta(nome={self.nome!r}, url={self.url!r}, pasta={self.pasta!r})"
