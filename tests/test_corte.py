"""A tela mede em pixels arredondados: sobra de fração não pode virar erro."""

import pytest
from test_portal import _foto, _revisao

from parede.revisao import ajustar_corte


@pytest.mark.parametrize(
    "corte",
    [(0.0, 0.12, 1.003), (0.2506, 0.0, 1.0), (-0.002, 0.0, 0.5), (0.0, 0.0, 1.0)],
)
def test_sobra_de_arredondamento_e_ajustada_para_dentro(corte: tuple[float, float, float]) -> None:
    foto = _foto("f1", largura=4000, altura=3000)
    x, y, lado = ajustar_corte(_revisao(), foto, corte).cortes["f1"]
    assert 0.0 < lado <= 1.0
    assert x >= 0.0 and y >= 0.0
    assert x * 4000 + lado * 3000 <= 4000.001
    assert y * 3000 + lado * 3000 <= 3000.001


@pytest.mark.parametrize("corte", [(0.3, 0.0, 1.0), (0.0, 0.0, 1.2), (-0.1, 0.0, 0.5), (0.0, 0.0, 0.0)])
def test_corte_muito_fora_continua_recusado(corte: tuple[float, float, float]) -> None:
    with pytest.raises(ValueError):
        ajustar_corte(_revisao(), _foto("f1", largura=4000, altura=3000), corte)
