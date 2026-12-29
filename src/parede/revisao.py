from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from .tipos import Foto


class Estado(StrEnum):
    NOVO = "novo"
    APROVADO = "aprovado"
    DESCARTADO = "descartado"


CorteXYL = tuple[float, float, float]  # x, y (canto), lado (fracao do lado menor)


@dataclass(frozen=True)
class Revisao:
    id: str
    titulo: str
    inicio: datetime
    fim: datetime
    motivos: tuple[str, ...]
    nota: float
    total_fotos: int
    estado: Estado
    editado: bool
    escolhidas: tuple[str, ...]
    reservas: tuple[str, ...]
    legendas: dict[str, str]
    cortes: dict[str, CorteXYL]  # para escolhidas e reservas
    sem_local: tuple[str, ...]  # fotos sem local e com legenda ainda nao editada
    repetido_em: str | None


class Repositorio(Protocol):
    def revisoes(self) -> list[Revisao]: ...
    def revisao(self, id: str) -> Revisao | None: ...
    def salvar_revisao(self, revisao: Revisao) -> None: ...
    def foto(self, id: str) -> Foto | None: ...


class Imagens(Protocol):
    def previa(self, foto_id: str) -> bytes: ...  # foto inteira
    def polaroid(self, foto_id: str, corte: CorteXYL, legenda: str) -> bytes: ...  # igual a impressao


def _exigir_na_revisao(r: Revisao, foto_id: str) -> None:
    if foto_id not in r.escolhidas and foto_id not in r.reservas:
        raise ValueError(f"foto {foto_id!r} nao esta na revisao")


def trocar(r: Revisao, sai: str, entra: str) -> Revisao:
    """Troca de lugar entre escolhidas e reservas."""
    if sai not in r.escolhidas:
        raise ValueError(f"foto {sai!r} nao esta entre as escolhidas")
    if entra not in r.reservas:
        raise ValueError(f"foto {entra!r} nao esta entre as reservas")
    if sai == entra:
        raise ValueError("id repetido entre escolhidas e reservas")
    escolhidas = tuple(entra if foto == sai else foto for foto in r.escolhidas)
    reservas = tuple(sai if foto == entra else foto for foto in r.reservas)
    return replace(r, escolhidas=escolhidas, reservas=reservas, editado=True)


def tirar(r: Revisao, foto_id: str) -> Revisao:
    """Escolhida vai para o começo das reservas."""
    _exigir_na_revisao(r, foto_id)
    if foto_id not in r.escolhidas:
        raise ValueError(f"foto {foto_id!r} nao esta entre as escolhidas")
    escolhidas = tuple(foto for foto in r.escolhidas if foto != foto_id)
    reservas = (foto_id,) + r.reservas
    return replace(r, escolhidas=escolhidas, reservas=reservas, editado=True)


def incluir(r: Revisao, foto_id: str) -> Revisao:
    """Reserva vai para o fim das escolhidas."""
    _exigir_na_revisao(r, foto_id)
    if foto_id not in r.reservas:
        raise ValueError(f"foto {foto_id!r} nao esta entre as reservas")
    reservas = tuple(foto for foto in r.reservas if foto != foto_id)
    escolhidas = r.escolhidas + (foto_id,)
    return replace(r, escolhidas=escolhidas, reservas=reservas, editado=True)


def editar_legenda(r: Revisao, foto_id: str, texto: str) -> Revisao:
    """Atualiza a legenda e tira a foto de sem_local."""
    _exigir_na_revisao(r, foto_id)
    legendas = dict(r.legendas)
    legendas[foto_id] = texto
    sem_local = tuple(foto for foto in r.sem_local if foto != foto_id)
    return replace(r, legendas=legendas, sem_local=sem_local, editado=True)


def editar_titulo(r: Revisao, titulo: str) -> Revisao:
    return replace(r, titulo=titulo, editado=True)


def ajustar_corte(r: Revisao, foto: Foto, corte: CorteXYL) -> Revisao:
    _exigir_na_revisao(r, foto.id)
    x, y, lado = corte
    if lado <= 0.0:
        raise ValueError("tamanho do corte fora dos limites")
    lado_ajustado = False
    if x < 0.0:
        if x < -0.01:
            raise ValueError("canto do corte fora dos limites da foto")
        x = 0.0
    elif x > 1.0:
        if x > 1.01:
            raise ValueError("canto do corte fora dos limites da foto")
        x = 1.0
    if y < 0.0:
        if y < -0.01:
            raise ValueError("canto do corte fora dos limites da foto")
        y = 0.0
    elif y > 1.0:
        if y > 1.01:
            raise ValueError("canto do corte fora dos limites da foto")
        y = 1.0
    if lado > 1.0:
        if lado > 1.01:
            raise ValueError("tamanho do corte fora dos limites")
        lado = 1.0
        lado_ajustado = True
    limite = min(foto.largura, foto.altura)
    espaco_h = foto.largura - lado * limite
    if x * foto.largura > espaco_h:
        if lado_ajustado:
            lado = (foto.largura - x * foto.largura) / limite
        elif x > 0.0:
            if x * foto.largura > espaco_h + 0.01 * foto.largura:
                raise ValueError("corte sai dos limites horizontais da foto")
            x = espaco_h / foto.largura
        else:
            raise ValueError("corte sai dos limites horizontais da foto")
    espaco_v = foto.altura - lado * limite
    if y * foto.altura > espaco_v:
        if lado_ajustado:
            lado = (foto.altura - y * foto.altura) / limite
        elif y > 0.0:
            if y * foto.altura > espaco_v + 0.01 * foto.altura:
                raise ValueError("corte sai dos limites verticais da foto")
            y = espaco_v / foto.altura
        else:
            raise ValueError("corte sai dos limites verticais da foto")
    cortes = dict(r.cortes)
    cortes[foto.id] = (x, y, lado)
    return replace(r, cortes=cortes, editado=True)


def mudar_estado(r: Revisao, estado: Estado) -> Revisao:
    return replace(r, estado=estado, editado=True)
