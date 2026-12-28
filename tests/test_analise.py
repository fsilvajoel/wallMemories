from __future__ import annotations

import io
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import numpy as np
from PIL import Image

from parede.analise import ImagensImmich, analisar
from parede.banco import Banco
from parede.immich import ErroImmich
from parede.revisao import Estado, Revisao
from parede.tipos import Conta, DataEspecial, Foto, Pessoa, Rosto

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


def _imagem_bytes(semente: int = 0) -> bytes:
    """Blocos aleatórios: nítida, bem exposta e diferente a cada semente."""
    blocos = np.random.default_rng(semente).integers(40, 215, (8, 9), dtype=np.uint8)
    imagem = Image.fromarray(blocos).resize((225, 200), Image.Resampling.NEAREST)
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
        self.rostos_por_foto: dict[str, list] = {}
        self.falhar_rostos: set[str] = set()
        self.resultados_buscar: dict[str, list[str]] = {}
        self.falhar_buscar: set[str] = set()
        self.chamadas_baixar_original: list[str] = []
        self.chamadas_buscar: list[tuple[str, object, object]] = []

    def previa(self, foto_id: str) -> bytes:
        self.chamadas_previa.append(foto_id)
        if foto_id in self.falhar:
            raise ErroImmich("falha na previa")
        return self.previas.get(foto_id, _imagem_bytes())

    def rostos(self, foto_id: str) -> list:
        if foto_id in self.falhar_rostos:
            raise ErroImmich("falha em rostos")
        return self.rostos_por_foto.get(foto_id, [])

    def buscar(self, texto: str, de: object, ate: object) -> list[str]:
        self.chamadas_buscar.append((texto, de, ate))
        if texto in self.falhar_buscar:
            raise ErroImmich("falha na busca")
        return self.resultados_buscar.get(texto, [])

    def baixar_original(self, foto_id: str, destino: Path) -> None:
        self.chamadas_baixar_original.append(foto_id)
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


def _cenario(tmp_path: Path, pessoas: tuple[str, ...] = ()) -> tuple[Banco, ImmichFalso]:
    """Três fotos distintas no dia 14/01/2023, que é data especial."""
    fotos = [
        _foto(f"f{n}", quando=datetime(2023, 1, 14, 9 + n, 0), cidade="Praia", checksum=f"s{n}",
              largura=4000, altura=3000, pessoas=pessoas)
        for n in (1, 2, 3)
    ]
    immich = ImmichFalso()
    immich.previas = {f.id: _imagem_bytes(n) for n, f in enumerate(fotos)}
    return _banco_com_fotos(tmp_path, fotos), immich


def _analisada(immich: ImmichFalso, banco: Banco) -> Revisao:
    analisar(immich, banco, _datas(), {})
    revisao = banco.revisao(_momento_esperado())
    assert revisao is not None
    assert set(revisao.escolhidas) == {"f1", "f2", "f3"}
    return revisao


def test_corte_deslocado_com_rosto_na_ponta(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    immich.rostos_por_foto = {"f1": [Rosto(x1=0.88, y1=0.4, x2=0.98, y2=0.6)]}
    cortes = _analisada(immich, banco).cortes
    assert cortes["f1"] == (0.25, 0.0, 1.0)  # encostado na direita
    assert cortes["f2"] == (0.125, 0.0, 1.0)  # central


def test_falha_em_rostos_usa_corte_central(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    immich.falhar_rostos = {"f1"}
    assert _analisada(immich, banco).cortes["f1"] == (0.125, 0.0, 1.0)


def test_buscar_so_quando_tem_foto_sem_pessoas_e_recalcula(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path / "a", pessoas=("p1",))
    _analisada(immich, banco)
    assert immich.chamadas_buscar == []

    banco, immich = _cenario(tmp_path / "b")
    revisao = _analisada(immich, banco)
    assert [c[0] for c in immich.chamadas_buscar] == ["paisagem ou lugar", "detalhe de comida ou objeto"]

    banco.salvar_revisao(replace(revisao, estado=Estado.APROVADO))
    analisar(immich, banco, _datas(), {})
    assert len(immich.chamadas_buscar) == 2


def test_falha_na_busca_usa_listas_vazias(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    immich.falhar_buscar = {"paisagem ou lugar", "detalhe de comida ou objeto"}
    _analisada(immich, banco)


def test_polaroid_usa_previa_nao_baixa_original(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    imagens = ImagensImmich(immich, banco, replace(JOEL, pasta=tmp_path))
    assert imagens.polaroid("f1", (0.0, 0.0, 1.0), "Praia").startswith(b"\xff\xd8")
    imagens.polaroid("f1", (0.0, 0.0, 1.0), "Outro texto")
    assert immich.chamadas_previa == ["f1"]
    assert immich.chamadas_baixar_original == []


def test_previa_cache_gravado_com_temporario_e_renomeado(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    imagens = ImagensImmich(immich, banco, replace(JOEL, pasta=tmp_path))
    assert imagens.previa("f1") == imagens.previa("f1")
    assert [a.name for a in (tmp_path / "previas").iterdir()] == ["f1.jpg"]


def test_motivo_aniversario_com_acento(tmp_path: Path) -> None:
    banco, immich = _cenario(tmp_path)
    banco.salvar_pessoas([Pessoa("p1", "Ana", date(1980, 1, 14), False)])
    assert "aniversário" in _analisada(immich, banco).motivos


def test_salvar_pessoas_lista_vazia_apaga_todas(tmp_path: Path) -> None:
    """salvar_pessoas com lista vazia apaga todas as pessoas do banco."""
    banco = Banco(tmp_path / "parede.db")
    pessoas = [
        Pessoa(id="p1", nome="Joao", nascimento=None, favorita=True),
        Pessoa(id="p2", nome="Maria", nascimento=None, favorita=False),
    ]
    banco.salvar_pessoas(pessoas)
    assert len(banco.pessoas()) == 2

    banco.salvar_pessoas([])
    assert len(banco.pessoas()) == 0


def test_avisar_callback_chamado_com_medidas_e_total(tmp_path: Path) -> None:
    """analisar aceita o paramentro opcional avisar, chamado com (feitas, total)."""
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

    chamadas: list[tuple[int, int]] = []

    def avisar(feitas: int, total: int) -> None:
        chamadas.append((feitas, total))

    analisar(imich, banco, datas, {}, avisar=avisar)

    assert chamadas == [(1, 3), (2, 3), (3, 3)]
