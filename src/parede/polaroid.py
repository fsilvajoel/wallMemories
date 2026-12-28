from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from PIL.Image import Resampling
from pillow_heif import register_heif_opener

from .tipos import Foto, Rosto

LARGURA_PAPEL = 1039
ALTURA_PAPEL = 1264
TAMANHO_IMAGEM = 933
MARGEM = 53
DPI = 300
QUALIDADE_JPEG = 95
LADO_PADRAO = 0.85
FONTE_CAMINHO = Path(__file__).resolve().parent / "fontes" / "Caveat.ttf"
MESES = ("jan", "fev", "mar", "abr", "mai", "jun",
         "jul", "ago", "set", "out", "nov", "dez")


@dataclass(frozen=True)
class Corte:
    x: float
    y: float
    lado: float


def corte_padrao(largura: int, altura: int, rostos: list[Rosto]) -> Corte:
    lado_px = LADO_PADRAO * min(largura, altura)

    if not rostos:
        x = (largura - lado_px) / (2 * largura)
        y = (altura - lado_px) / (2 * altura)
        return Corte(x=x, y=y, lado=LADO_PADRAO)

    min_x = min(r.x1 for r in rostos)
    min_y = min(r.y1 for r in rostos)
    max_x = max(r.x2 for r in rostos)
    max_y = max(r.y2 for r in rostos)

    largura_rosto_px = (max_x - min_x) * largura
    altura_rosto_px = (max_y - min_y) * altura

    if largura_rosto_px <= lado_px and altura_rosto_px <= lado_px:
        cx = (min_x + max_x) / 2 * largura
        cy = (min_y + max_y) / 2 * altura
    else:
        maior = max(rostos, key=lambda r: (r.x2 - r.x1) * (r.y2 - r.y1))
        cx = (maior.x1 + maior.x2) / 2 * largura
        cy = (maior.y1 + maior.y2) / 2 * altura

    x = (cx - lado_px / 2) / largura
    y = (cy - lado_px / 2) / altura
    x_max = 1.0 - lado_px / largura
    y_max = 1.0 - lado_px / altura
    x = max(0.0, min(x_max, x))
    y = max(0.0, min(y_max, y))
    return Corte(x=x, y=y, lado=LADO_PADRAO)


def local_sugerido(foto: Foto, vizinhas: list[Foto]) -> str | None:
    if foto.cidade:
        return foto.cidade
    if not foto.quando:
        return None
    melhor: str | None = None
    melhor_dif: float | None = None
    for vizinha in vizinhas:
        if not vizinha.cidade or not vizinha.quando:
            continue
        dif = abs((vizinha.quando - foto.quando).total_seconds())
        if dif <= 3 * 3600 and (melhor_dif is None or dif < melhor_dif):
            melhor = vizinha.cidade
            melhor_dif = dif
    return melhor


def legenda(foto: Foto, local: str | None) -> str:
    partes: list[str] = []
    if local:
        partes.append(local)
    if foto.quando:
        mes = MESES[foto.quando.month - 1]
        partes.append(f"{foto.quando.day} {mes} {foto.quando.year}")
    if not partes:
        return ""
    return " · ".join(partes)


def _medir_texto(texto: str, fonte: ImageFont.FreeTypeFont) -> tuple[float, float]:
    temporaria = Image.new("RGB", (1, 1))
    desenho = ImageDraw.Draw(temporaria)
    bbox = desenho.textbbox((0, 0), texto, font=fonte)
    return float(bbox[2] - bbox[0]), float(bbox[3] - bbox[1])


def _tamanho_fonte_para_texto(texto: str, largura_max: float, altura_max: float) -> int:
    linhas = texto.split("\n")[:2]
    tamanho = 60
    while tamanho > 12:
        fonte = ImageFont.truetype(str(FONTE_CAMINHO), tamanho)
        maior_largura = max(_medir_texto(linha, fonte)[0] for linha in linhas)
        altura_total = sum(_medir_texto(linha, fonte)[1] for linha in linhas)
        altura_total += 12 * (len(linhas) - 1)
        if maior_largura <= largura_max and altura_total <= altura_max:
            return tamanho
        tamanho -= 2
    return 12


def montar(imagem: Path, corte: Corte, texto: str, destino: Path) -> None:
    register_heif_opener(thumbnails=False)

    img = ImageOps.exif_transpose(Image.open(imagem))

    if img.mode == "RGBA":
        fundo = Image.new("RGB", img.size, (255, 255, 255))
        fundo.paste(img, mask=img.split()[3])
        img = fundo
    elif img.mode == "P":
        img = img.convert("RGBA")
        fundo = Image.new("RGB", img.size, (255, 255, 255))
        fundo.paste(img, mask=img.split()[3])
        img = fundo
    elif img.mode != "RGB":
        img = img.convert("RGB")

    largura, altura = img.size
    lado_px = corte.lado * min(largura, altura)
    left = int(corte.x * largura)
    top = int(corte.y * altura)
    right = left + int(lado_px)
    bottom = top + int(lado_px)

    lado_int = int(lado_px)
    left = max(0, min(left, largura - lado_int))
    top = max(0, min(top, altura - lado_int))
    right = left + lado_int
    bottom = top + lado_int

    img = img.crop((left, top, right, bottom))
    img = img.resize((TAMANHO_IMAGEM, TAMANHO_IMAGEM), Resampling.LANCZOS)

    canvas = Image.new("RGB", (LARGURA_PAPEL, ALTURA_PAPEL), (255, 255, 255))
    canvas.paste(img, (MARGEM, MARGEM))

    if texto:
        largura_texto = float(TAMANHO_IMAGEM)
        altura_disponivel = float(ALTURA_PAPEL - (MARGEM + TAMANHO_IMAGEM))
        tamanho = _tamanho_fonte_para_texto(texto, largura_texto, altura_disponivel)
        fonte = ImageFont.truetype(str(FONTE_CAMINHO), tamanho)
        desenho = ImageDraw.Draw(canvas)
        linhas = texto.split("\n")[:2]
        y_atual: float = float(MARGEM + TAMANHO_IMAGEM + 30)
        for linha in linhas:
            largura_linha, altura_linha = _medir_texto(linha, fonte)
            x = MARGEM + (largura_texto - largura_linha) / 2
            desenho.text((x, y_atual), linha, font=fonte, fill=(0, 0, 0))
            y_atual += altura_linha + 12

    destino.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destino, "JPEG", quality=QUALIDADE_JPEG, dpi=(DPI, DPI), exif=b"")
