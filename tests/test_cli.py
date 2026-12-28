from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from parede.banco import Banco
from parede.cli import main
from parede.entrega import ResumoEntrega
from parede.revisao import Estado, Revisao
from parede.tipos import Conta, Foto

JOEL = Conta(
    nome="joel",
    url="http://immich.local:2283",
    chave="chave-sintetica-joel",
    pasta=Path("dados/joel"),
)


def _foto(id_foto: str, *, quando=None, nome_arquivo=None, largura=2000, altura=1500) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=nome_arquivo or f"{id_foto}.jpg",
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=False,
        lat=None,
        lon=None,
        cidade=None,
        estado=None,
        pais=None,
        camera="Camera",
        duplicata_id=None,
        checksum="soma",
        pessoas=(),
    )


def _revisao(id: str, *, estado=Estado.APROVADO, escolhidas=("f1",)) -> Revisao:
    quando = datetime(2023, 1, 14, 10, 0)
    return Revisao(
        id=id,
        titulo="Viagem",
        inicio=quando,
        fim=quando,
        motivos=("viagem",),
        nota=3.0,
        total_fotos=1,
        estado=estado,
        editado=False,
        escolhidas=escolhidas,
        reservas=(),
        legendas={"f1": "Legenda"},
        cortes={"f1": (0.0, 0.0, 1.0)},
        sem_local=(),
        repetido_em=None,
    )


def _banco(tmp_path: Path, revisoes, fotos) -> Banco:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos(fotos)
    for revisao in revisoes:
        banco.salvar_revisao(revisao)
    return banco


def test_conta_desconhecida(monkeypatch, tmp_path: Path) -> None:
    # Qualquer conta fora de joel/esposa gera mensagem clara e codigo 2.
    env = tmp_path / ".env"
    env.write_text("IMMICH_URL=http://immich.local:2283\nIMMICH_KEY_VIZINHA=x\n", encoding="utf-8")
    monkeypatch.setattr("parede.config.ENV_PATH", env)
    codigo = main(["entregar", "--conta", "vizinha"])
    assert codigo == 2


def test_conta_sem_chave_retorna_codigo_2(monkeypatch, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("IMMICH_URL=http://immich.local:2283\n", encoding="utf-8")
    monkeypatch.setattr("parede.config.ENV_PATH", env)
    codigo = main(["coletar", "--conta", "esposa"])
    assert codigo == 2


def test_entregar_passa_opcoes_para_entrega(monkeypatch, tmp_path: Path) -> None:
    chamada = {}

    def falso_entregar(immich, banco, pasta, album="Parede", *, mesmo_sem_local=False, sem_album=False):
        chamada["album"] = album
        chamada["mesmo_sem_local"] = mesmo_sem_local
        chamada["sem_album"] = sem_album
        return ResumoEntrega(2, 2, [], [])

    monkeypatch.setattr("parede.cli.entregar", falso_entregar)
    monkeypatch.setattr("parede.cli.carregar_conta", lambda nome: JOEL)
    monkeypatch.setattr(
        "parede.cli.Banco", lambda caminho: _banco(tmp_path, [_revisao("m1")], [_foto("f1")])
    )

    codigo = main(
        ["entregar", "--conta", "joel", "--album", "Feriado", "--mesmo-sem-local", "--sem-album"]
    )

    assert codigo == 0
    assert chamada["album"] == "Feriado"
    assert chamada["mesmo_sem_local"] is True
    assert chamada["sem_album"] is True


def test_entregar_com_falha_retorna_codigo_1(monkeypatch) -> None:
    def falso_entregar(immich, banco, pasta, album="Parede", *, mesmo_sem_local=False, sem_album=False):
        return ResumoEntrega(1, 1, [], ["foto f1 falhou"])

    monkeypatch.setattr("parede.cli.entregar", falso_entregar)
    monkeypatch.setattr("parede.cli.carregar_conta", lambda nome: JOEL)
    monkeypatch.setattr("parede.cli.Banco", lambda caminho: None)

    codigo = main(["entregar", "--conta", "joel"])
    assert codigo == 1


def test_entregar_sem_falhas_retorna_codigo_0(monkeypatch) -> None:
    def falso_entregar(immich, banco, pasta, album="Parede", *, mesmo_sem_local=False, sem_album=False):
        return ResumoEntrega(1, 1, [], [])

    monkeypatch.setattr("parede.cli.entregar", falso_entregar)
    monkeypatch.setattr("parede.cli.carregar_conta", lambda nome: JOEL)
    monkeypatch.setattr("parede.cli.Banco", lambda caminho: None)

    codigo = main(["entregar", "--conta", "joel"])
    assert codigo == 0


def test_comando_inexistente_erro() -> None:
    with pytest.raises(SystemExit):
        main(["comando-inexistente", "--conta", "joel"])


@pytest.mark.parametrize(("nome", "porta"), [("joel", 8090), ("esposa", 8091)])
def test_revisar_usa_uma_porta_por_conta(
    nome: str, porta: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conta = Conta(nome=nome, url="http://immich.local:2283", chave="sintetica", pasta=tmp_path / nome)
    monkeypatch.setattr("parede.cli.carregar_conta", lambda _: conta)
    portas: list[int] = []
    monkeypatch.setattr("uvicorn.run", lambda _app, host, port: portas.append(port))
    assert main(["revisar", "--conta", nome]) == 0
    assert portas == [porta]
    assert (tmp_path / nome / "parede.db").is_file()
