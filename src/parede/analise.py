from __future__ import annotations

import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .banco import Banco
from .coleta import eh_print
from .immich import Immich
from .momentos import (
    Momento,
    Motivo,
    _cidade_mais_frequente,
    _pessoas_frequentes,
    detectar,
)
from .polaroid import (
    Corte,
    corte_padrao,
    local_sugerido,
    montar,
)
from .polaroid import legenda as fazer_legenda
from .qualidade import Qualidade, medir
from .revisao import Estado, Revisao
from .selecao import classificar, escolher
from .tipos import Conta, DataEspecial, Foto

MAX_PREVIAS_SIMULTANEAS = 4
NUM_ESCOLHIDAS = 4
NUM_RESERVAS = 8

_MOTIVO_LEGIVEL = {
    Motivo.VIAGEM: "viagem",
    Motivo.DATA: "data especial",
    Motivo.ANIVERSARIO: "aniversario",
    Motivo.FERIADO: "feriado",
    Motivo.PICO: "muitas fotos",
    Motivo.FAVORITAS: "favoritas",
}


def _motivos_legiveis(motivos: tuple[Motivo, ...]) -> tuple[str, ...]:
    return tuple(_MOTIVO_LEGIVEL.get(m, m.value) for m in motivos)


class ImagensImmich:
    """Cumple ``Imagens``; previa vem do Immich com cache em ``dados/<conta>/previas/``."""

    def __init__(self, immich: Immich, banco: Banco, conta: Conta) -> None:
        self._immich = immich
        self._banco = banco
        self._pasta_cache = conta.pasta / "previas"
        self._lock = threading.Lock()

    def previa(self, foto_id: str) -> bytes:
        self._validar_id(foto_id)
        caminho = self._pasta_cache / f"{foto_id}.jpg"
        with self._lock:
            if caminho.exists():
                return caminho.read_bytes()
        dados = self._immich.previa(foto_id)
        with self._lock:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_bytes(dados)
        return dados

    def polaroid(
        self, foto_id: str, corte: tuple[float, float, float], legenda: str
    ) -> bytes:
        self._validar_id(foto_id)
        foto = self._banco.foto(foto_id)
        if foto is None:
            raise ValueError(f"foto {foto_id!r} nao esta no banco")
        corte_obj = Corte(x=corte[0], y=corte[1], lado=corte[2])
        with tempfile.TemporaryDirectory() as tmp:
            origem = Path(tmp) / f"{foto_id}.jpg"
            self._immich.baixar_original(foto_id, origem)
            destino = Path(tmp) / "saida.jpg"
            montar(origem, corte_obj, legenda, destino)
            return destino.read_bytes()

    @staticmethod
    def _validar_id(foto_id: str) -> None:
        if not foto_id or "/" in foto_id or "\\" in foto_id or ".." in foto_id:
            raise ValueError(f"id de foto invalido: {foto_id!r}")


def _repetido_em(
    momento: Momento, banco: Banco, outros: dict[str, Banco]
) -> str | None:
    fotos_por_id = {f.id: f for f in banco.fotos()}
    membros = [
        fotos_por_id[fid] for fid in momento.fotos if fid in fotos_por_id
    ]
    checksums = {f.checksum for f in membros if f.checksum}
    cidade = _cidade_mais_frequente(membros)

    for nome_outra, outro_banco in outros.items():
        for outra_foto in outro_banco.fotos():
            if outra_foto.checksum and outra_foto.checksum in checksums:
                return nome_outra
        if cidade is None:
            continue
        for outra_revisao in outro_banco.revisoes():
            if not (
                momento.inicio <= outra_revisao.fim
                and outra_revisao.inicio <= momento.fim
            ):
                continue
            ids_outra = set(outra_revisao.escolhidas) | set(
                outra_revisao.reservas
            )
            fotos_outra: list[Foto] = []
            for fid in ids_outra:
                encontrada = outro_banco.foto(fid)
                if encontrada is not None:
                    fotos_outra.append(encontrada)
            if _cidade_mais_frequente(fotos_outra) == cidade:
                return nome_outra
    return None


def analisar(
    immich: Immich,
    banco: Banco,
    datas: list[DataEspecial],
    outros: dict[str, Banco],
) -> int:
    """Detecta momentos, mede qualidade e cria revisoes. Retorna o numero de revisoes salvas."""
    fotos = [f for f in banco.fotos() if not eh_print(f)]
    pessoas = banco.pessoas()
    momentos = detectar(fotos, pessoas, datas)

    favoritas = {p.id for p in pessoas if p.favorita}
    frequentes = _pessoas_frequentes(fotos, pessoas)[:10]
    importantes = favoritas | set(frequentes)

    ids_momento = {fid for m in momentos for fid in m.fotos}
    ja_tem = set(banco.qualidades().keys())
    para_medir = [f for f in fotos if f.id in ids_momento and f.id not in ja_tem]

    qualidades: dict[str, Qualidade] = dict(banco.qualidades())

    def _medir_seguro(foto: Foto) -> tuple[str, Qualidade | None]:
        try:
            previa = immich.previa(foto.id)
            return foto.id, medir(previa)
        except Exception:  # noqa: BLE001 - falha em uma previa nao para a analise
            return foto.id, None

    with ThreadPoolExecutor(max_workers=MAX_PREVIAS_SIMULTANEAS) as pool:
        futuros = {
            pool.submit(_medir_seguro, foto): foto.id for foto in para_medir
        }
        for futuro in as_completed(list(futuros)):
            foto_id, qualidade = futuro.result()
            if qualidade is not None:
                qualidades[foto_id] = qualidade
                banco.salvar_qualidade(foto_id, qualidade)

    revisoes_existentes = {r.id: r for r in banco.revisoes()}
    ids_momentos_atuais = {m.id for m in momentos}

    for id_revisao, revisao in list(revisoes_existentes.items()):
        if id_revisao not in ids_momentos_atuais and not revisao.editado and revisao.estado == Estado.NOVO:
            banco.excluir_revisao(id_revisao)

    fotos_por_id = {f.id: f for f in fotos}
    contador = 0

    for momento in momentos:
        fotos_momento = [
            f for f in fotos if f.id in momento.fotos and f.id in qualidades
        ]
        if not fotos_momento:
            continue

        tipos = {f.id: classificar(f, [], []) for f in fotos_momento}
        escolha = escolher(
            fotos_momento,
            qualidades,
            tipos,
            importantes,
            n=NUM_ESCOLHIDAS,
            reservas=NUM_RESERVAS,
        )

        revisao_existente = revisoes_existentes.get(momento.id)
        if (
            revisao_existente is not None
            and (revisao_existente.editado or revisao_existente.estado != Estado.NOVO)
        ):
            continue

        todas_escolhidas = list(escolha.escolhidas) + list(escolha.reservas)
        legendas: dict[str, str] = {}
        cortes: dict[str, tuple[float, float, float]] = {}
        sem_local: list[str] = []
        vizinhas = fotos_momento

        for fid in todas_escolhidas:
            foto = fotos_por_id.get(fid)
            if foto is None:
                continue
            local = local_sugerido(foto, vizinhas)
            legendas[fid] = fazer_legenda(foto, local)
            if local is None:
                sem_local.append(fid)
            corte = corte_padrao(foto.largura, foto.altura, [])
            cortes[fid] = (corte.x, corte.y, corte.lado)

        revisao = Revisao(
            id=momento.id,
            titulo=momento.titulo,
            inicio=momento.inicio,
            fim=momento.fim,
            motivos=_motivos_legiveis(momento.motivos),
            nota=momento.nota,
            total_fotos=len(momento.fotos),
            estado=Estado.NOVO,
            editado=False,
            escolhidas=escolha.escolhidas,
            reservas=escolha.reservas,
            legendas=legendas,
            cortes=cortes,
            sem_local=tuple(sem_local),
            repetido_em=_repetido_em(momento, banco, outros),
        )
        banco.salvar_revisao(revisao)
        contador += 1

    return contador
