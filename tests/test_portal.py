from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from parede.banco import Banco
from parede.portal import ContaPortal, criar_portal
from parede.revisao import Estado, Revisao
from parede.tipos import Foto


def _foto(id: str, largura: int = 2000, altura: int = 1500, checksum: str = "soma") -> Foto:
    return Foto(
        id=id,
        nome_arquivo=f"{id}.jpg",
        quando=datetime(2023, 1, 14, 10, 30),
        largura=largura,
        altura=altura,
        favorita=False,
        lat=None,
        lon=None,
        cidade=None,
        estado=None,
        pais=None,
        camera=None,
        duplicata_id=None,
        checksum=checksum,
        pessoas=(),
    )


def _revisao(
    id: str = "m1",
    *,
    estado: Estado = Estado.NOVO,
    escolhidas: tuple[str, ...] = ("f1", "f2"),
    reservas: tuple[str, ...] = ("r1",),
    sem_local: tuple[str, ...] = ("f1",),
    repetido_em: str | None = None,
) -> Revisao:
    return Revisao(
        id=id,
        titulo="Viagem",
        inicio=datetime(2023, 1, 14, 9, 0),
        fim=datetime(2023, 1, 14, 19, 0),
        motivos=("viagem",),
        nota=2.5,
        total_fotos=3,
        estado=estado,
        editado=False,
        escolhidas=escolhidas,
        reservas=reservas,
        legendas={"f1": "Praia", "f2": "Mar", "r1": "Por do sol"},
        cortes={"f1": (0.1, 0.2, 0.5), "f2": (0.0, 0.0, 1.0), "r1": (0.0, 0.0, 1.0)},
        sem_local=sem_local,
        repetido_em=repetido_em,
    )


def _handler_valido() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "name": "Parede",
                    "permissions": [
                        "user.read",
                        "asset.read",
                        "asset.view",
                        "asset.download",
                        "person.read",
                        "face.read",
                        "album.read",
                        "album.create",
                        "albumAsset.create",
                    ],
                },
            )
        if request.url.path == "/api/users/me":
            chave = request.headers.get("x-api-key", "")
            if "joel" in chave:
                return httpx.Response(200, json={"id": "user-joel", "name": "Joel"})
            if "esposa" in chave:
                return httpx.Response(200, json={"id": "user-esposa", "name": "Esposa"})
            return httpx.Response(200, json={"id": "user-outro", "name": "Outro"})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _handler_401() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    return httpx.MockTransport(handler)


def _handler_erro_rede() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RequestError("falha de rede")

    return httpx.MockTransport(handler)


def _cliente_portal(tmp_path: Path, transporte: httpx.BaseTransport | None = None) -> TestClient:
    contas = [
        ContaPortal(slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env=""),
        ContaPortal(slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env=""),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)
    app = criar_portal(contas, "http://immich.local:2283", transporte)
    return TestClient(app)


def test_dois_botoes_na_raiz(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path)
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert "Joel" in resposta.text
    assert "Esposa" in resposta.text
    assert "sem chave" in resposta.text


def test_chave_salva_e_preparo_ate_pronto(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_valido())

    # POST /joel/chave com chave válida
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-joel-sintetica"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 200
    assert resposta.json() == {"ok": True}

    # GET /joel/ deve mostrar preparo.html
    resposta = cliente.get("/joel/")
    assert resposta.status_code == 200
    assert "Preparo" in resposta.text

    # POST /joel/preparo/iniciar
    resposta = cliente.post(
        "/joel/preparo/iniciar", headers={"X-Parede": "1"}
    )
    assert resposta.status_code == 200

    # GET /joel/preparo/status deve retornar fase
    resposta = cliente.get("/joel/preparo/status")
    assert resposta.status_code == 200
    dados = resposta.json()
    assert "fase" in dados
    assert dados["fase"] in ("parado", "lendo", "medindo", "escolhendo", "pronto", "erro")


def test_chave_de_outra_conta_recusada(tmp_path: Path) -> None:
    def handler_mesmo_usuario(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "name": "Parede",
                    "permissions": [
                        "user.read",
                        "asset.read",
                        "asset.view",
                        "asset.download",
                        "person.read",
                        "face.read",
                        "album.read",
                        "album.create",
                        "albumAsset.create",
                    ],
                },
            )
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "user-joel", "name": "Joel"})
        return httpx.Response(404)

    cliente = _cliente_portal(tmp_path, httpx.MockTransport(handler_mesmo_usuario))

    # Primeira chave salva
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-joel-sintetica"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 200

    # Segunda chave com mesmo usuário deve ser recusada
    resposta = cliente.post(
        "/esposa/chave",
        json={"chave": "chave-esposa-sintetica"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 400
    assert "outra conta" in resposta.json()["erro"]


def test_chave_env_joel_recusa_mesma_chave_na_esposa(tmp_path: Path) -> None:
    # joel tem chave_env; colar essa mesma chave na esposa deve responder 400
    # e não criar o arquivo de chave da esposa.
    contas = [
        ContaPortal(
            slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env="chave-joel-env"
        ),
        ContaPortal(
            slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env=""
        ),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)
    app = criar_portal(contas, "http://immich.local:2283", _handler_valido())
    cliente = TestClient(app)

    resposta = cliente.post(
        "/esposa/chave",
        json={"chave": "chave-joel-env"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 400
    assert "outra conta" in resposta.json()["erro"]
    assert not (tmp_path / "esposa" / "chave").is_file()


def test_409_com_chave_existente(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_valido())

    # Salva chave primeira vez
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-joel-sintetica"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 200

    # Tenta salvar novamente
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "outra-chave"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 409
    assert "já tem chave" in resposta.json()["erro"]


def test_post_sem_x_parede_recusado(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_valido())

    # POST sem header X-Parede
    resposta = cliente.post("/joel/chave", json={"chave": "chave-joel-sintetica"})
    assert resposta.status_code == 403
    assert "X-Parede" in resposta.json()["erro"]

    # POST /joel/preparo/iniciar sem header
    resposta = cliente.post("/joel/preparo/iniciar")
    assert resposta.status_code == 403


def test_chave_invalida_401(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_401())
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-invalida"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 400
    assert "401" in resposta.json()["erro"]


def test_chave_erro_rede_502(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_erro_rede())
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-qualquer"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 502
    assert "rede" in resposta.json()["erro"]


def test_slug_sem_barra_redireciona(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path)
    resposta = cliente.get("/joel", follow_redirects=False)
    assert resposta.status_code == 307
    assert resposta.headers["location"] == "/joel/"


def test_conta_pronta_acessada_pelo_portal(tmp_path: Path) -> None:
    # Prepara banco e arquivo pronto
    banco = Banco(tmp_path / "joel" / "parede.db")
    banco.salvar_fotos([_foto("f1")])
    banco.salvar_revisao(_revisao("m1"))
    (tmp_path / "joel" / "pronto").touch()

    contas = [
        ContaPortal(slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env="chave-joel"),
        ContaPortal(slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env=""),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)

    app = criar_portal(contas, "http://immich.local:2283")
    cliente = TestClient(app)

    # Conta pronta consegue ser acessada pelo portal (lista lida do banco local)
    resposta = cliente.get("/joel/")
    assert resposta.status_code == 200


def test_cruzar_chamado_uma_vez_em_criar_portal(tmp_path: Path) -> None:
    # Cria dois bancos existentes
    banco_joel = Banco(tmp_path / "joel" / "parede.db")
    banco_esposa = Banco(tmp_path / "esposa" / "parede.db")
    banco_joel.salvar_fotos([_foto("f1", checksum="abc")])
    banco_esposa.salvar_fotos([_foto("e1", checksum="abc")])

    contas = [
        ContaPortal(slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env="chave-joel"),
        ContaPortal(slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env="chave-esposa"),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)

    with patch("parede.portal.cruzar") as cruzar_mock:
        cruzar_mock.return_value = 0
        app = criar_portal(contas, "http://immich.local:2283")
        TestClient(app)
        cruzar_mock.assert_called_once()


def test_fotos_em_comum_chamado_na_revisao(tmp_path: Path) -> None:
    # Conta joel pronta com banco e arquivo pronto
    banco = Banco(tmp_path / "joel" / "parede.db")
    banco.salvar_fotos([_foto("f1", checksum="abc")])
    banco.salvar_revisao(_revisao("m1"))
    (tmp_path / "joel" / "pronto").touch()

    contas = [
        ContaPortal(slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env="chave-joel"),
        ContaPortal(slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env="chave-esposa"),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)

    with patch("parede.portal.fotos_em_comum") as comum_mock:
        comum_mock.return_value = {"f1": "esposa"}
        app = criar_portal(contas, "http://immich.local:2283")
        cliente = TestClient(app)

        resposta = cliente.get("/joel/")
        assert resposta.status_code == 200
        comum_mock.assert_called_once()


def test_redireciona_rota_conta_nao_pronta(tmp_path: Path) -> None:
    # Conta sem chave: qualquer rota exceto /joel/, /joel/chave, /joel/preparo/* redireciona para /joel/
    cliente = _cliente_portal(tmp_path, _handler_valido())

    # Salva chave para joel
    cliente.post("/joel/chave", json={"chave": "chave-joel"}, headers={"X-Parede": "1"})

    # Ainda não está pronto (não tem arquivo pronto)
    # Qualquer rota como /joel/momento/x deve redirecionar para /joel/
    resposta = cliente.get("/joel/momento/m1", follow_redirects=False)
    assert resposta.status_code == 307
    assert resposta.headers["location"] == "/joel/"


def test_preparo_status_retorna_fase_parado_se_nao_iniciado(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_valido())
    cliente.post("/joel/chave", json={"chave": "chave-joel"}, headers={"X-Parede": "1"})

    resposta = cliente.get("/joel/preparo/status")
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["fase"] == "parado"


def _handler_preparo() -> httpx.MockTransport:
    """Imich falso que responde todas as rotas usadas pelo preparo."""
    import io

    from PIL import Image

    # Gera uma imagem JPEG sintética para thumbnails
    _img = Image.new("RGB", (100, 100), color=(128, 128, 128))
    _buf = io.BytesIO()
    _img.save(_buf, format="JPEG")
    _thumbnail_bytes = _buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/users/me":
            return httpx.Response(200, json={"id": "user-joel", "name": "Joel"})
        if path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "permissions": [
                        "user.read",
                        "asset.read",
                        "asset.view",
                        "asset.download",
                        "person.read",
                        "face.read",
                        "album.read",
                        "album.create",
                        "albumAsset.create",
                    ],
                },
            )
        if path == "/api/search/metadata":
            return httpx.Response(200, json={"assets": {"items": [], "nextPage": None}})
        if path == "/api/people":
            return httpx.Response(200, json={"people": [], "hasNextPage": False})
        if path == "/api/faces":
            return httpx.Response(200, json=[])
        if path == "/api/search/smart":
            return httpx.Response(200, json={"assets": {"items": [], "nextPage": None}})
        if path.startswith("/api/assets/") and path.endswith("/thumbnail"):
            return httpx.Response(200, content=_thumbnail_bytes)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_preparo_chega_a_pronto(tmp_path: Path) -> None:
    cliente = _cliente_portal(tmp_path, _handler_preparo())

    # Salva chave
    resposta = cliente.post(
        "/joel/chave",
        json={"chave": "chave-joel-sintetica"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 200

    # Inicia preparo
    resposta = cliente.post(
        "/joel/preparo/iniciar", headers={"X-Parede": "1"}
    )
    assert resposta.status_code == 200

    # Aguarda o arquivo pronto ser criado (preparo chegou ao fim)
    import time

    pronto_path = tmp_path / "joel" / "pronto"
    for _ in range(100):
        if pronto_path.is_file():
            break
        time.sleep(0.1)
    else:
        raise AssertionError("Preparo não chegou a pronto")

    assert pronto_path.is_file()
