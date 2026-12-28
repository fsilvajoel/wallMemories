from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from PIL import Image

from parede.analise import analisar
from parede.banco import Banco
from parede.immich import ErroImmich
from parede.revisao import Estado, Revisao
from parede.tipos import Conta, DataEspecial, Foto, Pessoa

JOEL = Conta(
    nome="joel",
    url="http://immich.local:2283",
    chave="chave-sintetica-joel",
    pasta=Path("dados/joel"),
)

ESPOSA = Conta(
    nome="esposa",
    url="http://immich.local:2283",
    chave="chave-sintetica-esposa",
    pasta=Path("dados/esposa"),
)


def _imagem_bytes() -> bytes:
    imagem = Image.new("L", (200, 200), 128)
    buf = io.BytesIO()
    imagem.save(buf, format="PNG")
    return buf.getvalue()


def _foto(
    id_foto: str,
    *,
    quando: datetime | None = None,
    favorita: bool = False,
    cidade: str | None = None,
    checksum: str = "soma",
    largura: int = 2000,
    altura: int = 1500,
    pessoas: tuple[str, ...] = (),
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=f"{id_foto}.jpg",
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=favorita,
        lat=None,
        lon=None,
        cidade=cidade,
        estado=None,
        pais=None,
        camera="Camera",
        duplicata_id=None,
        checksum=checksum,
        pessoas=pessoas,
    )


class ImmichFalso:
    """Imagem em memoria que registra chamadas de previa."""

    def __init__(self) -> None:
        self.previas: dict[str, bytes] = {}
        self.chamadas_previa: list[str] = []
        self.falhar: set[str] = set()

    def previa(self, foto_id: str) -> bytes:
        self.chamadas_previa.append(foto_id)
        if foto_id in self.falhar:
            raise ErroImmich("falha na previa")
        return self.previas.get(foto_id, _imagem_bytes())

    def baixar_original(self, foto_id: str, destino: Path) -> None:
        destino.write_bytes(b"original")


def _banco_com_fotos(
    tmp_path: Path, fotos: list[Foto], pessoas: list[Pessoa] | None = None
) -> Banco:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos(fotos)
    banco.salvar_pessoas(pessoas or [])
    return banco


def _datas() -> list[DataEspecial]:
    return [DataEspecial(nome="Aniversario Joel", dia=14, mes=1, ano=None)]


def _momento_esperado() -> str:
    return "2023-01-14-dia"


def test_reanalisar_preserva_revisao(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    datas = _datas()
    fotos = [
        _foto("f1", quando=quando, favorita=True, cidade="Praia"),
        _foto("f2", quando=quando.replace(hour=11), favorita=True, cidade="Praia"),
        _foto("f3", quando=quando.replace(hour=12), cidade="Praia"),
    ]
    banco = _banco_com_fotos(tmp_path, fotos)
    imich = ImmichFalso()
    imich.previas = {f.id: _imagem_bytes() for f in fotos}

    analisar(imich, banco, datas, {})

    revisao = banco.revisao(_momento_esperado())
    assert revisao is not None
    assert revisao.estado == Estado.NOVO
    assert revisao.editado is False
    assert revisao.titulo != ""
    assert revisao.escolhidas

    aprovada = Revisao(**{**revisao.__dict__, "estado": Estado.APROVADO})
    banco.salvar_revisao(aprovada)

    analisar(imich, banco, datas, {})

    novamente = banco.revisao(_momento_esperado())
    assert novamente is not None
    assert novamente.estado == Estado.APROVADO
    assert novamente.editado is False
    assert novamente.titulo == revisao.titulo
    assert novamente.escolhidas == revisao.escolhidas
    assert novamente.reservas == revisao.reservas
    assert novamente.legendas == revisao.legendas
    assert novamente.cortes == revisao.cortes


def test_reanalisar_preserva_editado(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    datas = _datas()
    fotos = [
        _foto("f1", quando=quando, favorita=True, cidade="Praia"),
        _foto("f2", quando=quando.replace(hour=11), favorita=True, cidade="Praia"),
        _foto("f3", quando=quando.replace(hour=12), cidade="Praia"),
    ]
    banco = _banco_com_fotos(tmp_path, fotos)
    imich = ImmichFalso()
    imich.previas = {f.id: _imagem_bytes() for f in fotos}

    analisar(imich, banco, datas, {})

    revisao = banco.revisao(_momento_esperado())
    assert revisao is not None
    editada = Revisao(
        **{
            **revisao.__dict__,
            "editado": True,
            "legendas": {**revisao.legendas, "f1": "Legenda editada"},
        }
    )
    banco.salvar_revisao(editada)

    analisar(imich, banco, datas, {})

    novamente = banco.revisao(_momento_esperado())
    assert novamente is not None
    assert novamente.editado is True
    assert novamente.legendas["f1"] == "Legenda editada"


def test_segunda_analise_nao_mede_de_novo(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    datas = _datas()
    fotos = [
        _foto("f1", quando=quando, favorita=True),
        _foto("f2", quando=quando.replace(hour=11), favorita=True),
        _foto("f3", quando=quando.replace(hour=12)),
    ]
    banco = _banco_com_fotos(tmp_path, fotos)
    imich = ImmichFalso()
    imich.previas = {f.id: _imagem_bytes() for f in fotos}

    analisar(imich, banco, datas, {})
    chamadas_primeira = len(imich.chamadas_previa)

    analisar(imich, banco, datas, {})
    chamadas_segunda = len(imich.chamadas_previa) - chamadas_primeira

    assert chamadas_segunda == 0


def test_marca_repetido_em_outra_conta(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    datas = _datas()

    fotos_joel = [
        _foto("f1", quando=quando, favorita=True, cidade="Praia", checksum="abc123"),
        _foto("f2", quando=quando.replace(hour=11), favorita=True, cidade="Praia", checksum="def456"),
        _foto("f3", quando=quando.replace(hour=12), cidade="Praia", checksum="ghi789"),
    ]
    banco_joel = _banco_com_fotos(tmp_path / "joel", fotos_joel)

    fotos_esposa = [
        _foto("e1", quando=quando.replace(hour=10, minute=30), cidade="Praia", checksum="abc123"),
    ]
    banco_esposa = _banco_com_fotos(tmp_path / "esposa", fotos_esposa)
    revisao_esposa = Revisao(
        id="2023-01-14-dia",
        titulo="Aniversario Joel",
        inicio=datetime(2023, 1, 14, 9, 0),
        fim=datetime(2023, 1, 14, 13, 0),
        motivos=("data especial", "favoritas"),
        nota=5.0,
        total_fotos=1,
        estado=Estado.NOVO,
        editado=False,
        escolhidas=("e1",),
        reservas=(),
        legendas={"e1": "Praia"},
        cortes={"e1": (0.0, 0.0, 1.0)},
        sem_local=(),
        repetido_em=None,
    )
    banco_esposa.salvar_revisao(revisao_esposa)

    imich = ImmichFalso()
    imich.previas = {f.id: _imagem_bytes() for f in fotos_joel}

    analisar(imich, banco_joel, datas, {"esposa": banco_esposa})

    revisao = banco_joel.revisao(_momento_esperado())
    assert revisao is not None
    assert revisao.repetido_em == "esposa"


def test_falha_em_uma_previa_nao_para_a_analise(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    datas = _datas()
    fotos = [
        _foto("f1", quando=quando, favorita=True),
        _foto("f2", quando=quando.replace(hour=11), favorita=True),
        _foto("f3", quando=quando.replace(hour=12)),
    ]
    banco = _banco_com_fotos(tmp_path, fotos)
    imich = ImmichFalso()
    imich.previas = {f.id: _imagem_bytes() for f in fotos if f.id != "f2"}
    imich.falhar = {"f2"}

    total = analisar(imich, banco, datas, {})

    assert total >= 1
    qualidades = banco.qualidades()
    assert "f1" in qualidades
    assert "f3" in qualidades
    assert "f2" not in qualidades
