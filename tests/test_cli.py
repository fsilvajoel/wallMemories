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
    assert chamada["sem_album"] == True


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


def test_revisar_sobe_portal_porta_8090(monkeypatch, tmp_path: Path) -> None:
    # revisar sobe o portal na porta 8090, --conta é opcional e ignorado
    monkeypatch.setattr("parede.config.ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text(
        "IMMICH_URL=http://immich.local:2283\nIMMICH_KEY_JOEL=chave-joel\nIMMICH_KEY_ESPOSA=chave-esposa\n",
        encoding="utf-8",
    )
    portas: list[int] = []
    monkeypatch.setattr("uvicorn.run", lambda _app, host, port: portas.append(port))
    # Sem --conta deve funcionar
    assert main(["revisar"]) == 0
    assert portas == [8090]

    # Com --conta também deve funcionar (e ser ignorado)
    portas.clear()
    assert main(["revisar", "--conta", "joel"]) == 0
    assert portas == [8090]

    portas.clear()
    assert main(["revisar", "--conta", "esposa"]) == 0
    assert portas == [8090]


def test_analisar_chama_cruzar_no_fim(monkeypatch, tmp_path: Path) -> None:
    # analisar deve chamar cruzar no fim
    monkeypatch.setattr("parede.config.ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text(
        "IMMICH_URL=http://immich.local:2283\nIMMICH_KEY_JOEL=chave-joel\nIMMICH_KEY_ESPOSA=chave-esposa\n",
        encoding="utf-8",
    )

    # Mock do analisar
    def falso_analisar(immich, banco, datas, outros, avisar=None, avisar_escolha=None):
        return 1

    # Mock do cruzar
    cruzou = {"vezes": 0}
    def falso_cruzar(bancos):
        cruzou["vezes"] += 1
        return 2

    monkeypatch.setattr("parede.cli.analisar", falso_analisar)
    monkeypatch.setattr("parede.cli.cruzar", falso_cruzar)
    monkeypatch.setattr("parede.cli.carregar_conta", lambda nome: JOEL)
    monkeypatch.setattr("parede.cli.carregar_datas", lambda conta: [])
    # Retorna um banco para a outra conta para que len(todos_bancos) >= 2
    banco_falso = Banco(tmp_path / "parede.db")
    monkeypatch.setattr("parede.cli._outros_bancos", lambda nome: {"esposa": banco_falso})

    assert main(["analisar", "--conta", "joel"]) == 0
    assert cruzou["vezes"] == 1
