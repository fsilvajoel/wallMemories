from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .banco import Banco
from .immich import ErroImmich, Immich
from .polaroid import Corte, montar
from .revisao import Estado


@dataclass(frozen=True)
class ResumoEntrega:
    """Resultado de uma entrega."""

    fotos: int  # originais entregues
    polaroids: int  # Polaroids geradas
    sobras_no_album: list[str]  # ids de fotos que ficam no album mas nao estao na selecao
    falhas: list[str]  # mensagens de falha (nao impedem as outras fotos)
    repetidos: list[str] = field(default_factory=list)  # ids de momentos repetidos em outra conta (aviso)


def _slug_titulo(titulo: str) -> str:
    """Tira acentos e caracteres invalidos do titulo para uso em nome de arquivo, limite 50."""
    normalizado = unicodedata.normalize("NFD", titulo)
    sem_acentos = "".join(c for c in normalizado if unicodedata.category(c) != "Mn")
    limpo = "".join(c if c.isalnum() or c in (" ", "-", "_") else "-" for c in sem_acentos)
    limpo = "-".join(limpo.split())
    return limpo[:50]


def _nome_arquivo(
    data: str, titulo_slug: str, indice: int, sufixo: str, extensao: str, usados: set[str]
) -> str:
    """Nome `AAAA-MM-DD_titulo_N_id.ext`; nunca repete um já usado, nem mudando só a extensão."""
    raiz = f"{data}_{titulo_slug}_{indice}{sufixo}"
    candidata = raiz
    n = 2
    while candidata in usados:
        candidata = f"{raiz}_{n}"
        n += 1
    usados.add(candidata)
    return candidata + extensao


def entregar(
    immich: Immich,
    banco: Banco,
    pasta: Path,
    album: str = "Parede",
    *,
    mesmo_sem_local: bool = False,
    sem_album: bool = False,
) -> ResumoEntrega:
    """Entrega momentos aprovados: originais e Polaroids em ``pasta/``.

    Baixa o original so se ainda nao estiver na pasta; a Polaroid e sempre
    regenerada a partir do original, com corte e legenda da revisao.
    """
    originais = pasta / "originais"
    polaroids = pasta / "polaroids"
    originais.mkdir(parents=True, exist_ok=True)
    polaroids.mkdir(parents=True, exist_ok=True)

    aprovadas = [r for r in banco.revisoes() if r.estado == Estado.APROVADO]

    repetidos = [revisao.id for revisao in aprovadas if revisao.repetido_em]

    sem_local_fotos: list[str] = []
    for revisao in aprovadas:
        for foto_id in revisao.sem_local:
            if foto_id in revisao.escolhidas:
                sem_local_fotos.append(f"{revisao.id}:{foto_id}")
    if sem_local_fotos and not mesmo_sem_local:
        falhas_sem_local = [f"sem local: {item}" for item in sem_local_fotos]
        return ResumoEntrega(
            fotos=0,
            polaroids=0,
            sobras_no_album=[],
            falhas=falhas_sem_local,
            repetidos=repetidos,
        )

    ids_no_album: set[str] = set()
    album_id: str | None = None
    if not sem_album:
        album_id = immich.achar_album(album)
        if album_id is not None:
            ids_no_album = immich.ids_do_album(album_id)

    nomes_usados: set[str] = set()
    nomes_originais: set[str] = set()  # arquivos desta rodada, por pasta
    nomes_polaroids: set[str] = set()
    entregues_ids: set[str] = set()  # ids de fotos entregues com sucesso
    falhas: list[str] = []
    qtd_fotos = 0
    qtd_polaroids = 0

    for revisao in aprovadas:
        data = revisao.inicio.date().isoformat()
        titulo_slug = _slug_titulo(revisao.titulo)
        for indice, foto_id in enumerate(revisao.escolhidas, start=1):
            foto = banco.foto(foto_id)
            if foto is None:
                falhas.append(f"foto nao encontrada: {foto_id}")
                continue
            extensao = Path(foto.nome_arquivo).suffix
            # O id no nome impede reaproveitar o original de outra foto depois de uma troca.
            nome = _nome_arquivo(
                data, titulo_slug, indice, f"_{foto_id[:8]}", extensao, nomes_usados
            )
            raiz = Path(nome).stem
            nomes_originais.add(nome)
            nomes_polaroids.add(f"{raiz}.jpg")
            caminho_original = originais / nome
            if not caminho_original.exists():
                try:
                    immich.baixar_original(foto_id, caminho_original)
                except ErroImmich as exc:
                    falhas.append(f"{foto_id}: {exc}")
                    continue
                except Exception as exc:  # noqa: BLE001 - falha na baixa nao para as outras
                    falhas.append(f"{foto_id}: falha ao baixar original: {exc}")
                    continue
            corte_tupla = revisao.cortes.get(foto_id)
            corte = (
                Corte(x=0.0, y=0.0, lado=1.0)
                if corte_tupla is None
                else Corte(x=corte_tupla[0], y=corte_tupla[1], lado=corte_tupla[2])
            )
            texto = revisao.legendas.get(foto_id, "")
            destino_polaroid = polaroids / (raiz + ".jpg")
            try:
                montar(caminho_original, corte, texto, destino_polaroid)
            except Exception as exc:  # noqa: BLE001 - falha na polaroid nao para as outras
                falhas.append(f"{foto_id}: falha na polaroid: {exc}")
                continue
            qtd_fotos += 1
            qtd_polaroids += 1
            entregues_ids.add(foto_id)

    sobras_no_album = sorted(ids_no_album - entregues_ids)

    novas_ids_album = [fid for fid in entregues_ids if fid not in ids_no_album]
    if not sem_album and qtd_fotos > 0:
        if album_id is None:
            album_id = immich.criar_album(album)
        if novas_ids_album:
            immich.adicionar_ao_album(album_id, novas_ids_album)

    # Apagar arquivos de rodadas anteriores que nao fazem mais parte da selecao.
    for pasta_arquivos, atuais in ((originais, nomes_originais), (polaroids, nomes_polaroids)):
        for arquivo in pasta_arquivos.iterdir():
            if arquivo.is_file() and arquivo.name not in atuais:
                arquivo.unlink()

    return ResumoEntrega(
        fotos=qtd_fotos,
        polaroids=qtd_polaroids,
        sobras_no_album=sobras_no_album,
        falhas=falhas,
        repetidos=repetidos,
    )
