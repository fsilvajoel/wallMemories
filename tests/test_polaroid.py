from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image
from pillow_heif import register_heif_opener

from parede.polaroid import (
    ALTURA_PAPEL,
    LARGURA_PAPEL,
    Corte,
    corte_padrao,
    legenda,
    local_sugerido,
    montar,
)
from parede.tipos import Foto, Rosto


def _foto(
    id_foto: str = "f1",
    nome_arquivo: str = "foto.jpg",
    quando: datetime | None = None,
    largura: int = 1200,
    altura: int = 900,
    favorita: bool = False,
    lat: float | None = None,
    lon: float | None = None,
    cidade: str | None = None,
    estado: str | None = None,
    pais: str | None = None,
    camera: str | None = None,
    duplicata_id: str | None = None,
    checksum: str = "",
    pessoas: tuple[str, ...] = (),
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=nome_arquivo,
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=favorita,
        lat=lat,
        lon=lon,
        cidade=cidade,
        estado=estado,
        pais=pais,
        camera=camera,
        duplicata_id=duplicata_id,
        checksum=checksum,
        pessoas=pessoas,
    )


def _salvar_imagem(caminho: Path, tamanho: tuple[int, int] = (2000, 1500), cor: tuple[int, int, int] = (255, 128, 0)) -> None:
    img = Image.new("RGB", tamanho, cor)
    img.save(caminho, format="JPEG")


def test_tamanho_e_dpi(tmp_path: Path) -> None:
    imagem = tmp_path / "entrada.jpg"
    _salvar_imagem(imagem)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "Teste", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)
    assert resultado.info.get("dpi") == (300, 300)

    # Margem branca de 53 px no topo e nas laterais
    assert resultado.getpixel((26, 26)) == (255, 255, 255)
    r, g, b = resultado.getpixel((100, 100))
    assert r == 255
    assert abs(g - 128) <= 3
    assert b <= 3
    r, g, b = resultado.getpixel((900, 900))
    assert r == 255
    assert abs(g - 128) <= 3
    assert b <= 3
    assert resultado.getpixel((1013, 1013)) == (255, 255, 255)


def test_local_sugerido_com_cidade() -> None:
    foto = _foto(cidade="Praia do Forte, Bahia")
    assert local_sugerido(foto, []) == "Praia do Forte, Bahia"


def test_local_sugerido_vizinha_mais_proxima() -> None:
    foto = _foto(
        quando=datetime(2023, 1, 14, 15, 0),
        cidade=None,
    )
    vizinha_perto = _foto(
        quando=datetime(2023, 1, 14, 16, 0),
        cidade="Ilha de Itaparica",
    )
    vizinha_longe = _foto(
        quando=datetime(2023, 1, 14, 20, 0),
        cidade="Salvador",
    )
    assert local_sugerido(foto, [vizinha_longe, vizinha_perto]) == "Ilha de Itaparica"


def test_local_sugerido_sem_vizinha_devolve_none() -> None:
    foto = _foto(
        quando=datetime(2023, 1, 14, 15, 0),
        cidade=None,
    )
    assert local_sugerido(foto, []) is None


def test_legenda_com_local_e_data() -> None:
    foto = _foto(quando=datetime(2023, 1, 14))
    assert legenda(foto, "Praia do Forte, Bahia") == "Praia do Forte, Bahia · 14 jan 2023"


def test_legenda_sem_local() -> None:
    foto = _foto(quando=datetime(2023, 1, 14))
    assert legenda(foto, None) == "14 jan 2023"


def test_legenda_sem_data_e_sem_local_devolve_vazio() -> None:
    foto = _foto(quando=None)
    assert legenda(foto, None) == ""


def test_legenda_apenas_local_sem_data() -> None:
    foto = _foto(quando=None)
    assert legenda(foto, "Praia do Forte, Bahia") == "Praia do Forte, Bahia"


def test_corte_mantem_rostos_na_ponta() -> None:
    corte = corte_padrao(1200, 900, [Rosto(x1=0.85, y1=0.4, x2=0.95, y2=0.6)])
    lado_px = corte.lado * 900
    left = corte.x * 1200
    right = left + lado_px
    assert left <= 0.85 * 1200
    assert right >= 0.95 * 1200


def test_corte_sem_rostos_e_central() -> None:
    corte = corte_padrao(1200, 900, [])
    lado_px = corte.lado * 900
    x_esperado = (1200 - lado_px) / (2 * 1200)
    y_esperado = (900 - lado_px) / (2 * 900)
    assert abs(corte.x - x_esperado) < 0.001
    assert abs(corte.y - y_esperado) < 0.001


def test_corte_fora_dos_limites_e_ajustado() -> None:
    corte = corte_padrao(1000, 1000, [Rosto(x1=0.9, y1=0.9, x2=1.0, y2=1.0)])
    lado_px = corte.lado * 1000
    left = corte.x * 1000
    top = corte.y * 1000
    assert left >= 0
    assert top >= 0
    assert left + lado_px <= 1000
    assert top + lado_px <= 1000


def test_respeita_orientacao_exif(tmp_path: Path) -> None:
    imagem = tmp_path / "exif.jpg"
    img = Image.new("RGB", (300, 200), (0, 0, 255))
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(imagem, exif=exif)

    destino = tmp_path / "saida.jpg"
    corte = corte_padrao(300, 200, [])
    montar(imagem, corte, "Orientacao", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_legenda_longa_encolhe(tmp_path: Path) -> None:
    imagem = tmp_path / "entrada.jpg"
    _salvar_imagem(imagem)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    texto = "A" * 60
    montar(imagem, corte, texto, destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_heic_abre(tmp_path: Path) -> None:
    register_heif_opener()

    imagem_heic = tmp_path / "teste.heic"
    img = Image.new("RGB", (200, 200), (0, 255, 0))
    img.save(imagem_heic, format="HEIF", quality=90)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem_heic, corte, "Teste HEIC", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_converte_rgba_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "rgba.png"
    img = Image.new("RGBA", (200, 200), (255, 0, 0, 128))
    img.save(imagem, format="PNG")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_converte_p_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "palette.png"
    img = Image.new("P", (200, 200))
    img.putpalette([i for i in range(256)] * 3)
    img.save(imagem, format="PNG")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_converte_l_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "grayscale.png"
    img = Image.new("L", (200, 200), 128)
    img.save(imagem, format="PNG")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_converte_cmyk_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "cmyk.tiff"
    img = Image.new("CMYK", (200, 200), (0, 0, 0, 255))
    img.save(imagem, format="TIFF")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_nao_inclui_exif_na_saida(tmp_path: Path) -> None:
    imagem = tmp_path / "entrada.jpg"
    img = Image.new("RGB", (2000, 1500), (255, 128, 0))
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(imagem, exif=exif)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "", destino)

    resultado = Image.open(destino)
    assert "exif" not in resultado.info or not resultado.info.get("exif")


def test_local_sugerido_com_cidade_e_estado() -> None:
    foto = _foto(cidade="Praia do Forte", estado="Bahia")
    assert local_sugerido(foto, []) == "Praia do Forte, Bahia"


def test_local_sugerido_somente_cidade_sem_estado() -> None:
    foto = _foto(cidade="Praia do Forte", estado=None)
    assert local_sugerido(foto, []) == "Praia do Forte"


def test_local_sugerido_vizinha_com_cidade_e_estado() -> None:
    foto = _foto(
        quando=datetime(2023, 1, 14, 15, 0),
        cidade=None,
    )
    vizinha = _foto(
        quando=datetime(2023, 1, 14, 16, 0),
        cidade="Praia do Forte",
        estado="Bahia",
    )
    assert local_sugerido(foto, [vizinha]) == "Praia do Forte, Bahia"


def test_corte_padrao_sem_rosto_lado_um() -> None:
    corte = corte_padrao(4000, 3000, [])
    assert corte.x == 0.125
    assert corte.y == 0.0
    assert corte.lado == 1.0


def test_montar_faixa_final_de_30_px_branca_com_duas_linhas(tmp_path: Path) -> None:
    imagem = tmp_path / "entrada.jpg"
    _salvar_imagem(imagem)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    texto = "A" * 70 + "\n" + "B" * 70
    montar(imagem, corte, texto, destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)

    # A faixa final de 30 px deve ficar toda branca
    for y in range(ALTURA_PAPEL - 30, ALTURA_PAPEL):
        for x in range(0, LARGURA_PAPEL, 4):
            r, g, b = resultado.getpixel((x, y))
            assert r > 245 and g > 245 and b > 245


def test_montar_converte_la_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "la.png"
    img = Image.new("LA", (200, 200), (255, 0))
    img.save(imagem, format="PNG")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "Teste LA", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_converte_pa_para_rgb(tmp_path: Path) -> None:
    imagem = tmp_path / "pa.tiff"
    img = Image.new("PA", (200, 200), (1, 128))
    img.save(imagem, format="TIFF")

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "Teste PA", destino)

    resultado = Image.open(destino)
    assert resultado.size == (1039, 1264)


def test_montar_texto_em_cinza_quase_preto(tmp_path: Path) -> None:
    imagem = tmp_path / "entrada.jpg"
    _salvar_imagem(imagem)

    destino = tmp_path / "saida.jpg"
    corte = Corte(x=0.0, y=0.0, lado=1.0)
    montar(imagem, corte, "Oi", destino)

    resultado = Image.open(destino)
    pixels = resultado.load()
    achou = False
    for y in range(1040, 1230):
        for x in range(400, 700):
            r, g, b = pixels[x, y]
            if r < 100 and g < 100 and b < 100:
                achou = True
                break
        if achou:
            break
    assert achou
