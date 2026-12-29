from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from parede.banco import Banco
from parede.cruzamento import cruzar, fotos_em_comum
from parede.preparo import Preparo
from parede.qualidade import Qualidade
from parede.revisao import Estado, Revisao
from parede.tipos import Foto


def _foto(
    id_foto: str,
    *,
    quando: datetime | None = None,
    cidade: str | None = None,
    checksum: str = "soma",
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=f"{id_foto}.jpg",
        quando=quando,
        largura=2000,
        altura=1500,
        favorita=False,
        lat=None,
        lon=None,
        cidade=cidade,
        estado=None,
        pais=None,
        camera="Camera",
        duplicata_id=None,
        checksum=checksum,
        pessoas=(),
    )


def _banco_com_fotos(
    tmp_path: Path,
    fotos: list[Foto],
    qualidades: dict[str, Qualidade] | None = None,
) -> Banco:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos(fotos)
    if qualidades:
        for fid, q in qualidades.items():
            banco.salvar_qualidade(fid, q)
    return banco


def test_preparo_thread_eh_daemon(tmp_path: Path) -> None:
    """A thread do Preparo deve ser daemon para não travar o reinício."""
    preparo = Preparo(tmp_path, lambda avisar: None)
    preparo.iniciar()
    preparo.aguardar(5)
    thread = preparo._thread
    assert thread is not None
    assert thread.daemon is True


def test_fotos_em_comum_5000_fotos_por_conta(tmp_path: Path) -> None:
    """5000 fotos em cada conta, resultado correto e termina em menos de 3 s."""
    quando = datetime(2023, 6, 15, 12, 0, 0)

    fotos_joel: list[Foto] = []
    fotos_esposa: list[Foto] = []
    for i in range(5000):
        chk = f"chk{i:05d}" if i % 2 == 0 else f"unique_j{i:05d}"
        fotos_joel.append(_foto(f"j{i:05d}", quando=quando, checksum=chk))
        if i % 2 == 0:
            fotos_esposa.append(_foto(f"e{i:05d}", quando=quando, checksum=chk))

    banco_joel = _banco_com_fotos(tmp_path / "joel", fotos_joel)
    banco_esposa = _banco_com_fotos(tmp_path / "esposa", fotos_esposa)

    inicio = time.monotonic()
    resultado = fotos_em_comum({"joel": banco_joel, "esposa": banco_esposa}, "joel")
    elapsed = time.monotonic() - inicio

    assert elapsed < 3.0, f"levou {elapsed:.2f}s"
    esperados = {f"j{i:05d}": "esposa" for i in range(0, 5000, 2)}
    assert resultado == esperados


def test_cruzar_5000_fotos_por_conta(tmp_path: Path) -> None:
    """cruzar com 5000 fotos por conta termina rápido e com resultado correto."""
    quando = datetime(2023, 6, 15, 12, 0, 0)

    fotos_joel = [_foto(f"j{i:05d}", quando=quando, checksum=f"chk{i:05d}") for i in range(5000)]
    fotos_esposa = [_foto(f"e{i:05d}", quando=quando, checksum=f"chk{i:05d}") for i in range(5000)]

    escolhidas = tuple(f"j{i:05d}" for i in range(0, 100, 2))
    revisoes_joel = [
        Revisao(
            id="rj",
            titulo="Momento",
            inicio=quando,
            fim=quando,
            motivos=("data especial",),
            nota=5.0,
            total_fotos=1,
            estado=Estado.NOVO,
            editado=False,
            escolhidas=escolhidas,
            reservas=(),
            legendas={},
            cortes={},
            sem_local=(),
            repetido_em=None,
        )
    ]
    escolhidas_e = tuple(f"e{i:05d}" for i in range(0, 100, 2))
    revisoes_esposa = [
        Revisao(
            id="re",
            titulo="Momento",
            inicio=quando,
            fim=quando,
            motivos=("data especial",),
            nota=5.0,
            total_fotos=1,
            estado=Estado.NOVO,
            editado=False,
            escolhidas=escolhidas_e,
            reservas=(),
            legendas={},
            cortes={},
            sem_local=(),
            repetido_em=None,
        )
    ]

    banco_joel = Banco(tmp_path / "joel" / "parede.db")
    banco_joel.salvar_fotos(fotos_joel)
    for r in revisoes_joel:
        banco_joel.salvar_revisao(r)

    banco_esposa = Banco(tmp_path / "esposa" / "parede.db")
    banco_esposa.salvar_fotos(fotos_esposa)
    for r in revisoes_esposa:
        banco_esposa.salvar_revisao(r)

    inicio = time.monotonic()
    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})
    elapsed = time.monotonic() - inicio

    assert elapsed < 3.0, f"levou {elapsed:.2f}s"
    assert total == 2
