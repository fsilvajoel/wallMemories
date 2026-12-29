from __future__ import annotations

from datetime import datetime
from pathlib import Path

from parede.banco import Banco
from parede.cruzamento import cruzar, fotos_em_comum
from parede.qualidade import Qualidade
from parede.revisao import Estado, Revisao
from parede.tipos import Foto


def _foto(
    id_foto: str,
    *,
    quando: datetime | None = None,
    cidade: str | None = None,
    checksum: str = "soma",
    lat: float | None = None,
    lon: float | None = None,
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=f"{id_foto}.jpg",
        quando=quando,
        largura=2000,
        altura=1500,
        favorita=False,
        lat=lat,
        lon=lon,
        cidade=cidade,
        estado=None,
        pais=None,
        camera="Camera",
        duplicata_id=None,
        checksum=checksum,
        pessoas=(),
    )


def _banco_com_fotos_e_revisoes(
    tmp_path: Path,
    fotos: list[Foto],
    revisoes: list[Revisao],
    qualidades: dict[str, Qualidade] | None = None,
) -> Banco:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos(fotos)
    if qualidades:
        for fid, q in qualidades.items():
            banco.salvar_qualidade(fid, q)
    for r in revisoes:
        banco.salvar_revisao(r)
    return banco


def _revisao(
    id_rev: str,
    *,
    inicio: datetime,
    fim: datetime,
    escolhidas: tuple[str, ...] = (),
    reservas: tuple[str, ...] = (),
    estado: Estado = Estado.NOVO,
    editado: bool = False,
    repetido_em: str | None = None,
) -> Revisao:
    return Revisao(
        id=id_rev,
        titulo="Momento",
        inicio=inicio,
        fim=fim,
        motivos=("data especial",),
        nota=5.0,
        total_fotos=1,
        estado=estado,
        editado=editado,
        escolhidas=escolhidas,
        reservas=reservas,
        legendas={},
        cortes={},
        sem_local=(),
        repetido_em=repetido_em,
    )


def _quando(hora: int = 10) -> datetime:
    return datetime(2023, 1, 14, hora, 0, 0)


def _revisao_do(banco: Banco, id_rev: str) -> Revisao:
    r = banco.revisao(id_rev)
    assert r is not None
    return r


def test_cruzar_uma_conta_retorna_zero(tmp_path: Path) -> None:
    banco = _banco_com_fotos_e_revisoes(
        tmp_path,
        [_foto("f1", quando=_quando(), cidade="Praia")],
        [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))],
    )
    assert cruzar({"joel": banco}) == 0


def test_cruzar_sem_revisoes_retorna_zero(tmp_path: Path) -> None:
    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", [], [])
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", [], [])
    assert cruzar({"joel": banco_joel, "esposa": banco_esposa}) == 0


def test_cruzar_marca_por_checksum_igual(tmp_path: Path) -> None:
    quando = _quando()
    fotos_joel = [_foto("f1", quando=quando, cidade="Praia", checksum="abc123")]
    fotos_esposa = [_foto("e1", quando=quando, cidade="Praia", checksum="abc123")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 2
    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"


def test_cruzar_marca_por_tempo_e_dhash(tmp_path: Path) -> None:
    quando = _quando()
    # dhash 0 vs 1023 -> hamming = 10 (<= 10, match)
    qualidades_joel = {"f1": Qualidade(nitidez=0.5, exposicao=0.5, dhash=0)}
    qualidades_esposa = {"e1": Qualidade(nitidez=0.5, exposicao=0.5, dhash=1023)}
    fotos_joel = [_foto("f1", quando=quando, checksum="")]
    fotos_esposa = [_foto("e1", quando=quando.replace(second=1), checksum="")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(
        tmp_path / "joel", fotos_joel, revisoes_joel, qualidades_joel
    )
    banco_esposa = _banco_com_fotos_e_revisoes(
        tmp_path / "esposa", fotos_esposa, revisoes_esposa, qualidades_esposa
    )

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 2
    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"


def test_cruzar_nao_marca_quando_dhash_acima_de_dez(tmp_path: Path) -> None:
    quando = _quando()
    # dhash 0 vs 2047 -> hamming = 11 (> 10, sem match)
    qualidades_joel = {"f1": Qualidade(nitidez=0.5, exposicao=0.5, dhash=0)}
    qualidades_esposa = {"e1": Qualidade(nitidez=0.5, exposicao=0.5, dhash=2047)}
    fotos_joel = [_foto("f1", quando=quando, checksum="")]
    fotos_esposa = [_foto("e1", quando=quando.replace(second=1), checksum="")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(
        tmp_path / "joel", fotos_joel, revisoes_joel, qualidades_joel
    )
    banco_esposa = _banco_com_fotos_e_revisoes(
        tmp_path / "esposa", fotos_esposa, revisoes_esposa, qualidades_esposa
    )

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 0
    assert _revisao_do(banco_joel, "r1").repetido_em is None
    assert _revisao_do(banco_esposa, "r2").repetido_em is None


def test_cruzar_marca_por_periodo_e_cidade(tmp_path: Path) -> None:
    # Sem checksum, sem qualidades: só período + cidade
    fotos_joel = [_foto("f1", quando=_quando(10), cidade="Praia")]
    fotos_esposa = [_foto("e1", quando=_quando(10), cidade="Praia")]
    # Períodos se sobrepõem: joel 09-11, esposa 10-12
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(10), fim=_quando(12), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 2
    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"


def test_cruzar_nao_marca_quando_cidade_diferente(tmp_path: Path) -> None:
    fotos_joel = [_foto("f1", quando=_quando(10), cidade="Praia", checksum="")]
    fotos_esposa = [_foto("e1", quando=_quando(10), cidade="Montanha", checksum="")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(10), fim=_quando(12), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 0


def test_cruzar_nao_marca_quando_periodo_nao_sobrepoe(tmp_path: Path) -> None:
    fotos_joel = [_foto("f1", quando=_quando(10), cidade="Praia", checksum="")]
    fotos_esposa = [_foto("e1", quando=_quando(10), cidade="Praia", checksum="")]
    # Períodos não se sobrepõem: joel 08-09, esposa 10-11
    revisoes_joel = [_revisao("r1", inicio=_quando(8), fim=_quando(9), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(10), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    total = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert total == 0


def test_cruzar_e_bidirecional(tmp_path: Path) -> None:
    quando = _quando()
    fotos_joel = [_foto("f1", quando=quando, cidade="Praia", checksum="abc123")]
    fotos_esposa = [_foto("e1", quando=quando, cidade="Praia", checksum="abc123")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"


def test_cruzar_remove_marca_quando_nao_eh_mais_repetido(tmp_path: Path) -> None:
    quando = _quando()
    # Primeira chamada: marca
    fotos_joel = [_foto("f1", quando=quando, cidade="Praia", checksum="abc123")]
    fotos_esposa = [_foto("e1", quando=quando, cidade="Praia", checksum="abc123")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    cruzar({"joel": banco_joel, "esposa": banco_esposa})
    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"

    # Segunda chamada: altera a foto da esposa para não ser mais a mesma
    banco_esposa.salvar_fotos([_foto("e1", quando=quando, cidade="Montanha", checksum="xyz999")])
    cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert _revisao_do(banco_joel, "r1").repetido_em is None
    assert _revisao_do(banco_esposa, "r2").repetido_em is None


def test_cruzar_idempotente(tmp_path: Path) -> None:
    quando = _quando()
    fotos_joel = [_foto("f1", quando=quando, cidade="Praia", checksum="abc123")]
    fotos_esposa = [_foto("e1", quando=quando, cidade="Praia", checksum="abc123")]
    revisoes_joel = [_revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",))]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    r1 = cruzar({"joel": banco_joel, "esposa": banco_esposa})
    r2 = cruzar({"joel": banco_joel, "esposa": banco_esposa})

    assert r1 == r2 == 2
    assert _revisao_do(banco_joel, "r1").repetido_em == "esposa"
    assert _revisao_do(banco_esposa, "r2").repetido_em == "joel"


def test_cruzar_nao_altera_outros_campos_revisao_aprovada_editada(tmp_path: Path) -> None:
    quando = _quando()
    fotos_joel = [_foto("f1", quando=quando, cidade="Praia", checksum="abc123")]
    fotos_esposa = [_foto("e1", quando=quando, cidade="Montanha", checksum="xyz999")]  # diferente cidade
    revisoes_joel = [
        _revisao(
            "r1",
            inicio=_quando(9),
            fim=_quando(11),
            escolhidas=("f1",),
            estado=Estado.APROVADO,
            editado=True,
        )
    ]
    revisoes_esposa = [_revisao("r2", inicio=_quando(9), fim=_quando(11), escolhidas=("e1",))]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, revisoes_joel)
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, revisoes_esposa)

    antes = _revisao_do(banco_joel, "r1")

    cruzar({"joel": banco_joel, "esposa": banco_esposa})

    depois = _revisao_do(banco_joel, "r1")
    # repetido_em não muda porque as fotos são diferentes
    assert depois.repetido_em == antes.repetido_em
    assert depois.titulo == antes.titulo
    assert depois.inicio == antes.inicio
    assert depois.fim == antes.fim
    assert depois.motivos == antes.motivos
    assert depois.nota == antes.nota
    assert depois.total_fotos == antes.total_fotos
    assert depois.estado == antes.estado
    assert depois.editado == antes.editado
    assert depois.escolhidas == antes.escolhidas
    assert depois.reservas == antes.reservas
    assert depois.legendas == antes.legendas
    assert depois.cortes == antes.cortes
    assert depois.sem_local == antes.sem_local


def test_fotos_em_comum_por_checksum(tmp_path: Path) -> None:
    quando = _quando()
    fotos_joel = [_foto("f1", quando=quando, checksum="abc123"), _foto("f2", quando=quando, checksum="def456")]
    fotos_esposa = [_foto("e1", quando=quando, checksum="abc123")]

    banco_joel = _banco_com_fotos_e_revisoes(tmp_path / "joel", fotos_joel, [])
    banco_esposa = _banco_com_fotos_e_revisoes(tmp_path / "esposa", fotos_esposa, [])

    resultado = fotos_em_comum({"joel": banco_joel, "esposa": banco_esposa}, "joel")

    assert resultado == {"f1": "esposa"}


def test_fotos_em_comum_uma_conta_retorna_vazio(tmp_path: Path) -> None:
    banco = _banco_com_fotos_e_revisoes(tmp_path, [_foto("f1", checksum="abc")], [])
    assert fotos_em_comum({"joel": banco}, "joel") == {}


def test_fotos_em_comum_conta_inexistente_retorna_vazio(tmp_path: Path) -> None:
    banco = _banco_com_fotos_e_revisoes(tmp_path, [], [])
    assert fotos_em_comum({"joel": banco}, "inexistente") == {}


def test_marcar_repetido_apenas_coluna_repetido_em(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "parede.db")
    foto = _foto("f1", quando=_quando(), cidade="Praia")
    banco.salvar_fotos([foto])
    revisao = _revisao("r1", inicio=_quando(9), fim=_quando(11), escolhidas=("f1",), repetido_em=None)
    banco.salvar_revisao(revisao)

    banco.marcar_repetido("r1", "esposa")

    novamente = banco.revisao("r1")
    assert novamente is not None
    assert novamente.repetido_em == "esposa"
    # Outros campos inalterados
    assert novamente.titulo == "Momento"
    assert novamente.estado == Estado.NOVO
    assert novamente.editado is False
    assert novamente.escolhidas == ("f1",)

    banco.marcar_repetido("r1", None)
    novamente2 = banco.revisao("r1")
    assert novamente2 is not None
    assert novamente2.repetido_em is None
