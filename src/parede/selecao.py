from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .qualidade import Qualidade
from .tipos import Foto

# Pesos calibrados com fotos reais: lembrança é gente; objeto só entra na falta de opção.
PESO_PESSOAS = 1.0
PESO_DETALHE = -2.5
PESO_MESMO_TIPO = -1.5
PESO_MESMO_INSTANTE = -1.0
PESO_PARECIDA = -1.0
DISTANCIA_PARECIDA = 20  # bits do dHash; até 10 já conta como repetida


class Tipo(StrEnum):
    GRUPO = "grupo"
    RETRATO = "retrato"
    LUGAR = "lugar"
    DETALHE = "detalhe"


@dataclass(frozen=True)
class Escolha:
    escolhidas: tuple[str, ...]
    reservas: tuple[str, ...]


def classificar(
    foto: Foto, ordem_lugar: list[str], ordem_detalhe: list[str]
) -> Tipo:
    """Classifica uma foto em GRUPO, RETRATO, LUGAR ou DETALHE.

    3+ pessoas -> GRUPO; 1-2 pessoas -> RETRATO; sem pessoas: decide pela
    posição nas listas de busca (empate ou ausente: LUGAR).
    """
    n_pessoas = len(foto.pessoas)
    if n_pessoas >= 3:
        return Tipo.GRUPO
    if n_pessoas >= 1:
        return Tipo.RETRATO
    pos_lugar = _indice(foto.id, ordem_lugar)
    pos_detalhe = _indice(foto.id, ordem_detalhe)
    if pos_lugar is None and pos_detalhe is None:
        return Tipo.LUGAR
    if pos_lugar is None:
        return Tipo.DETALHE
    if pos_detalhe is None:
        return Tipo.LUGAR
    return Tipo.LUGAR if pos_lugar <= pos_detalhe else Tipo.DETALHE


def _indice(item: str, lista: list[str]) -> int | None:
    try:
        return lista.index(item)
    except ValueError:
        return None


def _eliminada(foto: Foto, qualidade: Qualidade) -> bool:
    """True se a foto deve ser eliminada (favoritas só por resolução)."""
    if min(foto.largura, foto.altura) < 622:
        return True
    if foto.favorita:
        return False
    return qualidade.nitidez < 0.1 or qualidade.exposicao < 0.5


def _distancia_hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _nota_foto(foto: Foto, qualidade: Qualidade, importantes: set[str]) -> float:
    pontos = 0.0
    if foto.favorita:
        pontos += 3.0
    if any(pessoa in importantes for pessoa in foto.pessoas):
        pontos += 1.0
    if foto.pessoas:
        pontos += PESO_PESSOAS
    pontos += qualidade.nitidez + qualidade.exposicao
    return pontos


def _dentro_de_10_minutos(quando: datetime | None, escolhidos: list[Foto]) -> bool:
    if quando is None:
        return False
    for outro in escolhidos:
        if outro.quando is None:
            continue
        if abs((quando - outro.quando).total_seconds()) <= 600:
            return True
    return False


def _chave_desempate(foto: Foto) -> tuple[bool, datetime, str]:
    quando = foto.quando
    return (quando is None, quando if quando is not None else datetime.min, foto.id)


class _UnionFind:
    def __init__(self, ids: list[str]) -> None:
        self._pai = {ident: ident for ident in ids}

    def encontrar(self, x: str) -> str:
        raiz = x
        while self._pai[raiz] != raiz:
            raiz = self._pai[raiz]
        while self._pai[x] != raiz:
            self._pai[x], x = raiz, self._pai[x]
        return raiz

    def unir(self, x: str, y: str) -> None:
        px, py = self.encontrar(x), self.encontrar(y)
        if px != py:
            self._pai[px] = py


def escolher(
    fotos: list[Foto],
    q: dict[str, Qualidade],
    tipos: dict[str, Tipo],
    importantes: set[str],
    n: int = 4,
    reservas: int = 8,
) -> Escolha:
    """Escolhe até n fotos e até `reservas` reservas de forma gulosa.

    A lista de entrada já vem sem prints. Fotos sem Qualidade no dicionário são
    ignoradas. Reservas não repetem escolhidas nem fotos eliminadas por
    repetição. Empates desempatam por `quando` e depois por `id`.
    """
    # 1. Só fotos com qualidade conhecida
    com_qualidade = [f for f in fotos if f.id in q]

    # 2. Eliminar por qualidade (favoritas só por resolução)
    sobreviventes: list[Foto] = []
    for foto in com_qualidade:
        if not _eliminada(foto, q[foto.id]):
            sobreviventes.append(foto)

    if not sobreviventes:
        return Escolha(escolhidas=(), reservas=())

    # 3. Agrupar duplicatas (mesmo duplicata_id ou dHash <= 10)
    uf = _UnionFind([f.id for f in sobreviventes])
    por_duplicata: dict[str, list[str]] = {}
    for foto in sobreviventes:
        if foto.duplicata_id is not None:
            por_duplicata.setdefault(foto.duplicata_id, []).append(foto.id)
    for ids_mesmo_duplicata in por_duplicata.values():
        primeiro = ids_mesmo_duplicata[0]
        for outro in ids_mesmo_duplicata[1:]:
            uf.unir(primeiro, outro)
    dhash_por_id = {f.id: q[f.id].dhash for f in sobreviventes}
    for i in range(len(sobreviventes)):
        for j in range(i + 1, len(sobreviventes)):
            a, b = sobreviventes[i], sobreviventes[j]
            if _distancia_hamming(dhash_por_id[a.id], dhash_por_id[b.id]) <= 10:
                uf.unir(a.id, b.id)

    # 4. De cada grupo, ficar com a de maior nota
    grupos: dict[str, list[Foto]] = {}
    for foto in sobreviventes:
        grupos.setdefault(uf.encontrar(foto.id), []).append(foto)
    notas = {
        f.id: _nota_foto(f, q[f.id], importantes)
        + (PESO_DETALHE if tipos.get(f.id) == Tipo.DETALHE and not f.favorita else 0.0)
        for f in sobreviventes
    }
    melhores: list[Foto] = []
    for membros in grupos.values():
        melhores.append(max(membros, key=lambda f: (notas[f.id], f.id)))
    ids_eliminadas_por_repeticao = {f.id for f in sobreviventes} - {
        f.id for f in melhores
    }

    # 5. Ordem determinística para desempate (quando, depois id)
    melhores.sort(key=_chave_desempate)

    # 6. Seleção gulosa das escolhidas
    escolhidas: list[Foto] = []
    restantes = list(melhores)
    while len(escolhidas) < n and restantes:
        melhor_idx = 0
        melhor_ajustada: float | None = None
        for idx, foto in enumerate(restantes):
            tipo = tipos.get(foto.id)
            mesmo_tipo = sum(
                1 for e in escolhidas if tipos.get(e.id) == tipo
            )
            ajuste = PESO_MESMO_TIPO * min(mesmo_tipo, 2)
            if _dentro_de_10_minutos(foto.quando, escolhidas):
                ajuste += PESO_MESMO_INSTANTE
            if any(
                _distancia_hamming(dhash_por_id[foto.id], dhash_por_id[e.id]) <= DISTANCIA_PARECIDA
                for e in escolhidas
            ):
                ajuste += PESO_PARECIDA
            ajustada = notas[foto.id] + ajuste
            if melhor_ajustada is None or ajustada > melhor_ajustada:
                melhor_ajustada = ajustada
                melhor_idx = idx
            elif ajustada == melhor_ajustada and _chave_desempate(foto) < _chave_desempate(restantes[melhor_idx]):
                    melhor_idx = idx
        escolhidas.append(restantes.pop(melhor_idx))

    # 7. Reservas: melhores restantes, sem repetir escolhidas nem eliminadas por
    # repetição, ordenadas por nota (desc) e depois desempate
    ids_escolhidas = {e.id for e in escolhidas}
    candidatas_reservas = [
        f
        for f in melhores
        if f.id not in ids_escolhidas
        and f.id not in ids_eliminadas_por_repeticao
    ]
    candidatas_reservas.sort(
        key=lambda f: (-notas[f.id], _chave_desempate(f))
    )
    reservas_finais = candidatas_reservas[:reservas]

    return Escolha(
        escolhidas=tuple(e.id for e in escolhidas),
        reservas=tuple(f.id for f in reservas_finais),
    )
