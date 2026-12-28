from __future__ import annotations

import io
from datetime import datetime

from PIL import Image, ImageFilter

from parede.qualidade import Qualidade, medir
from parede.selecao import Tipo, classificar, escolher
from parede.tipos import Foto


def _foto(
    id_: str,
    *,
    quando: datetime | None = None,
    favorita: bool = False,
    largura: int = 1000,
    altura: int = 1000,
    pessoas: tuple[str, ...] = (),
    duplicata_id: str | None = None,
) -> Foto:
    return Foto(
        id=id_,
        nome_arquivo=f"{id_}.jpg",
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=favorita,
        lat=None,
        lon=None,
        cidade=None,
        estado=None,
        pais=None,
        camera=None,
        duplicata_id=duplicata_id,
        checksum="abc",
        pessoas=pessoas,
    )


def _imagem_bytes(*, desfocado: bool = False) -> bytes:
    imagem = Image.new("L", (200, 200), 128)
    for y in range(0, 200, 8):
        for x in range(0, 200, 8):
            if (x // 8 + y // 8) % 2 == 0:
                for dy in range(8):
                    for dx in range(8):
                        if y + dy < 200 and x + dx < 200:
                            imagem.putpixel((x + dx, y + dy), 255)
    if desfocado:
        imagem = imagem.filter(ImageFilter.GaussianBlur(radius=4))
    buffer = io.BytesIO()
    imagem.save(buffer, format="PNG")
    return buffer.getvalue()


def test_medir_distingue_nitida_de_borrada() -> None:
    nitida = medir(_imagem_bytes(desfocado=False))
    borrada = medir(_imagem_bytes(desfocado=True))
    assert nitida.nitidez > borrada.nitidez


def test_repetidas_deixam_so_uma() -> None:
    fotos = [
        _foto("a", duplicata_id="dup1", favorita=False),
        _foto("b", duplicata_id="dup1", favorita=True),
    ]
    q = {
        "a": Qualidade(nitidez=0.8, exposicao=0.8, dhash=0),
        "b": Qualidade(nitidez=0.8, exposicao=0.8, dhash=0),
    }
    tipos = {f.id: Tipo.LUGAR for f in fotos}
    resultado = escolher(fotos, q, tipos, set(), n=4, reservas=8)
    assert "a" not in resultado.escolhidas
    assert "a" not in resultado.reservas
    assert "b" in resultado.escolhidas


def test_varia_os_tipos() -> None:
    fotos = [
        _foto(f"g{i}", pessoas=("p1", "p2", "p3")) for i in range(10)
    ] + [
        _foto("r1", pessoas=("p1",)),
        _foto("l1", pessoas=()),
        _foto("d1", pessoas=()),
    ]
    q: dict[str, Qualidade] = {}
    for f in fotos[:10]:
        q[f.id] = Qualidade(nitidez=0.9, exposicao=0.9, dhash=0)
    q["r1"] = Qualidade(nitidez=0.9, exposicao=0.9, dhash=0xFFFFFFFFFFFFFFFF)
    q["l1"] = Qualidade(nitidez=0.9, exposicao=0.9, dhash=0xAAAAAAAAAAAAAAAA)
    q["d1"] = Qualidade(nitidez=0.9, exposicao=0.9, dhash=0x5555555555555555)
    tipos: dict[str, Tipo] = {}
    for f in fotos[:10]:
        tipos[f.id] = Tipo.GRUPO
    tipos["r1"] = Tipo.RETRATO
    tipos["l1"] = Tipo.LUGAR
    tipos["d1"] = Tipo.DETALHE
    resultado = escolher(fotos, q, tipos, set(), n=4, reservas=8)
    tipos_escolhidas = {tipos[i] for i in resultado.escolhidas}
    assert tipos_escolhidas == {Tipo.GRUPO, Tipo.RETRATO, Tipo.LUGAR, Tipo.DETALHE}


def test_favorita_borrada_continua() -> None:
    fotos = [
        _foto("favorita", favorita=True, largura=1000, altura=1000),
        _foto("comum", favorita=False, largura=1000, altura=1000),
    ]
    q = {
        "favorita": Qualidade(nitidez=0.05, exposicao=0.4, dhash=0),
        "comum": Qualidade(nitidez=0.9, exposicao=0.9, dhash=100),
    }
    tipos = {f.id: Tipo.LUGAR for f in fotos}
    resultado = escolher(fotos, q, tipos, set(), n=4, reservas=8)
    assert "favorita" in resultado.escolhidas


def test_favorita_pequena_sai() -> None:
    fotos = [
        _foto("favorita", favorita=True, largura=100, altura=100),
        _foto("comum", favorita=False, largura=1000, altura=1000),
    ]
    q = {
        "favorita": Qualidade(nitidez=0.9, exposicao=0.9, dhash=0),
        "comum": Qualidade(nitidez=0.9, exposicao=0.9, dhash=100),
    }
    tipos = {f.id: Tipo.LUGAR for f in fotos}
    resultado = escolher(fotos, q, tipos, set(), n=4, reservas=8)
    assert "favorita" not in resultado.escolhidas
    assert "comum" in resultado.escolhidas


def test_menos_de_quatro_boas_nao_completa() -> None:
    fotos = [
        _foto("boa1", favorita=False, largura=1000, altura=1000),
        _foto("boa2", favorita=False, largura=1000, altura=1000),
    ] + [
        _foto(f"borrada{i}", favorita=False, largura=1000, altura=1000)
        for i in range(5)
    ]
    q: dict[str, Qualidade] = {
        "boa1": Qualidade(nitidez=0.9, exposicao=0.9, dhash=0),
        "boa2": Qualidade(nitidez=0.9, exposicao=0.9, dhash=0xFFFFFFFFFFFFFFFF),
    }
    for i in range(5):
        q[f"borrada{i}"] = Qualidade(nitidez=0.01, exposicao=0.1, dhash=100 + i)
    tipos = {f.id: Tipo.LUGAR for f in fotos}
    resultado = escolher(fotos, q, tipos, set(), n=4, reservas=8)
    assert len(resultado.escolhidas) == 2
    assert "boa1" in resultado.escolhidas
    assert "boa2" in resultado.escolhidas


def test_classificar_grupo_retrato_lugar_detalhe() -> None:
    assert (
        classificar(_foto("g", pessoas=("p1", "p2", "p3")), [], [])
        == Tipo.GRUPO
    )
    assert (
        classificar(_foto("r", pessoas=("p1",)), [], []) == Tipo.RETRATO
    )
    assert (
        classificar(_foto("r2", pessoas=("p1", "p2")), [], [])
        == Tipo.RETRATO
    )
    assert (
        classificar(_foto("l", pessoas=()), ["l"], []) == Tipo.LUGAR
    )
    assert (
        classificar(_foto("d", pessoas=()), [], ["d"]) == Tipo.DETALHE
    )
    assert (
        classificar(_foto("x", pessoas=()), [], []) == Tipo.LUGAR
    )


def test_objeto_perde_para_gente_do_mesmo_instante() -> None:
    hora = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto(f"p{i}", quando=hora, pessoas=("p1",)) for i in range(4)] + [_foto("lata", quando=hora)]
    codigos = [0x0, 0xFFFFFFFFFFFFFFFF, 0xAAAAAAAAAAAAAAAA, 0x5555555555555555, 0x00000000FFFFFFFF]
    q = {f.id: Qualidade(0.9, 0.9, c) for f, c in zip(fotos, codigos, strict=True)}
    tipos = {f.id: Tipo.RETRATO if f.pessoas else Tipo.DETALHE for f in fotos}
    assert "lata" not in escolher(fotos, q, tipos, set()).escolhidas


def test_pose_parecida_perde_para_foto_diferente() -> None:
    fotos = [_foto(i, pessoas=("p1",)) for i in ("a", "a_parecida", "b")]
    q = {
        "a": Qualidade(1.0, 1.0, 0x0),
        "a_parecida": Qualidade(0.9, 1.0, 0x7FFF),  # 15 bits de distância
        "b": Qualidade(0.5, 0.9, 0xFFFFFFFFFFFFFFFF),
    }
    tipos = {f.id: Tipo.RETRATO for f in fotos}
    assert escolher(fotos, q, tipos, set(), n=2).escolhidas == ("a", "b")
