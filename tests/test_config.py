from pathlib import Path

import pytest

from parede.config import carregar_conta, carregar_datas
from parede.tipos import Conta, DataEspecial


def _grava_env(tmp_path: Path, conteudo: str) -> Path:
    caminho = tmp_path / ".env"
    caminho.write_text(conteudo, encoding="utf-8")
    return caminho


def test_carregar_conta_joel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env = _grava_env(
        tmp_path, "IMMICH_URL=http://immich.local:2283\nIMMICH_KEY_JOEL=chave-sintetica-joel\n"
    )
    monkeypatch.setattr("parede.config.ENV_PATH", env)
    conta = carregar_conta("joel")
    assert conta == Conta(
        nome="joel",
        url="http://immich.local:2283",
        chave="chave-sintetica-joel",
        pasta=Path(__file__).resolve().parent.parent / "dados" / "joel",
    )


def test_carregar_conta_somente_joel_e_esposa(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = _grava_env(tmp_path, "IMMICH_KEY_JOEL=chave-sintetica-joel\n")
    monkeypatch.setattr("parede.config.ENV_PATH", env)
    with pytest.raises(ValueError) as exc:
        carregar_conta("vizinha")
    assert "joel" in str(exc.value)
    assert "esposa" in str(exc.value)


def test_carregar_conta_chave_vazia_erro_sem_vazar_chave(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = _grava_env(
        tmp_path,
        "IMMICH_URL=http://immich.local:2283\nIMMICH_KEY_JOEL=joel-secreto-sintetico\nIMMICH_KEY_ESPOSA=\n",
    )
    monkeypatch.setattr("parede.config.ENV_PATH", env)
    with pytest.raises(ValueError) as exc:
        carregar_conta("esposa")
    mensagem = str(exc.value)
    assert "IMMICH_KEY_ESPOSA" in mensagem
    assert "joel-secreto-sintetico" not in mensagem


def test_carregar_datas_arquivo_ausente_devolve_lista_vazia() -> None:
    conta = Conta(nome="joel", url="http://x", chave="k", pasta=Path("dados/nao-existe"))
    assert carregar_datas(conta) == []


def test_carregar_datas_arquivo_presente(tmp_path: Path) -> None:
    pasta = tmp_path / "dados" / "joel"
    pasta.mkdir(parents=True)
    (pasta / "datas.toml").write_text(
        '[[datas]]\nnome = "Natal"\ndia = 25\nmes = 12\nano = 2023\n', encoding="utf-8"
    )
    conta = Conta(nome="joel", url="http://x", chave="k", pasta=pasta)
    assert carregar_datas(conta) == [DataEspecial(nome="Natal", dia=25, mes=12, ano=2023)]
