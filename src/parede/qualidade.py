from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps


@dataclass(frozen=True)
class Qualidade:
    nitidez: float
    exposicao: float
    dhash: int


def _variancia_laplacian(array: np.ndarray) -> float:
    """Variância do Laplaciano calculada via array slicing (kernel 3x3)."""
    resultado = np.zeros_like(array, dtype=np.float64)
    resultado[1:-1, 1:-1] = (
        array[:-2, 1:-1]
        + array[1:-1, :-2]
        - 4.0 * array[1:-1, 1:-1]
        + array[1:-1, 2:]
        + array[2:, 1:-1]
    )
    return float(np.var(resultado))


def _dhash_64(array: np.ndarray) -> int:
    """dHash de 64 bits: redimensiona para 9x8 e compara pixels adjacentes na horizontal."""
    imagem = Image.fromarray(array.astype(np.uint8))
    pequena = imagem.resize((9, 8), Image.Resampling.LANCZOS)
    pixels = np.asarray(pequena, dtype=np.uint8)
    valor = 0
    for linha in range(8):
        for coluna in range(8):
            valor <<= 1
            if pixels[linha, coluna] > pixels[linha, coluna + 1]:
                valor |= 1
    return valor


def medir(previa: bytes) -> Qualidade:
    """Mede nitidez, exposição e dHash de uma prévia de imagem.

    A prévia é transposta pelo EXIF, convertida em cinza e redimensionada para
    lado maior de no máximo 1024 px antes dos cálculos.
    """
    imagem: Image.Image = Image.open(io.BytesIO(previa))
    imagem = ImageOps.exif_transpose(imagem)
    imagem = imagem.convert("L")
    largura, altura = imagem.size
    lado_maior = max(largura, altura)
    if lado_maior > 1024:
        escala = 1024.0 / lado_maior
        imagem = imagem.resize(
            (int(largura * escala), int(altura * escala)),
            Image.Resampling.LANCZOS,
        )
    array = np.asarray(imagem, dtype=np.float64)
    nitidez = min(_variancia_laplacian(array) / 500.0, 1.0)
    total = array.size
    fora = int(np.count_nonzero((array < 10) | (array > 245)))
    exposicao = 1.0 - float(fora) / float(total)
    dhash = _dhash_64(array.astype(np.uint8))
    return Qualidade(nitidez=nitidez, exposicao=exposicao, dhash=dhash)
