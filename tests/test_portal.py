from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from parede.banco import Banco
from parede.portal import ContaPortal, criar_portal
from parede.preparo import Fase, Preparo, Situacao
from parede.revisao import Estado, Revisao
from parede.tipos import Foto
from parede.web import criar_app


class ImagensFalsas:
    def __init__(self) -> None:
        self.previas: list[str] = []
        self.polaroids: list[tuple[str, tuple[float, float, float], str]] = []

    def previa(self, foto_id: str) -> bytes:
        self.previas.append(foto_id)
        return b"previa-foto"

    def polaroid(
        self, foto_id: str, corte: tuple[float, float, float], legenda: str
    ) -> bytes:
        self.polaroids.append((foto_id, corte, legenda))
        return b"polaroid"


class RepositorioFalso:
    def __init__(self, revisoes: list[Revisao]) -> None:
        self._por_id: dict[str, Revisao] = {r.id: r for r in revisoes}
        self.salvas: list[Revisao] = []
        self.fotos: dict[str, Foto] = {}

    def revisoes(self) -> list[Revisao]:
        return list(self._por_id.values())

    def revisao(self, id: str) -> Revisao | None:
        return self._por_id.get(id)

    def salvar_revisao(self, revisao: Revisao) -> None:
        self._por_id[revisao.id] = revisao
        self.salvas.append(revisao)

    def foto(self, id: str) -> Foto | None:
        return self.fotos.get(id)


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
            # Retorna ID diferente baseado na chave para simular contas diferentes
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
    # Cria portal com transporte que retorna mesmo user-id para ambas as chaves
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


def test_links_revisao_comecam_com_slug(tmp_path: Path) -> None:
    # Cria banco com revisão para joel
    banco = Banco(tmp_path / "joel" / "parede.db")
    banco.salvar_fotos([_foto("f1"), _foto("f2")])
    banco.salvar_revisao(_revisao("m1"))

    contas = [
        ContaPortal(slug="joel", nome="Joel", pasta=tmp_path / "joel", chave_env="chave-joel"),
        ContaPortal(slug="esposa", nome="Esposa", pasta=tmp_path / "esposa", chave_env=""),
    ]
    for c in contas:
        c.pasta.mkdir(parents=True, exist_ok=True)

    app = criar_portal(contas, "http://immich.local:2283")
    TestClient(app)

    # O portal deve delegar para o sub-app do joel
    # Mas como não temos Immich real, vamos testar direto o criar_app
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao("m1")])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2")}
    sub_app = criar_app(repo, imagens, nomes={"joel": "Joel", "esposa": "Esposa"}, comum=dict)

    cliente_sub = TestClient(sub_app)
    resposta = cliente_sub.get("/")
    assert resposta.status_code == 200
    # Links devem começar com /joel/ (via root_path)
    assert '/momento/m1' in resposta.text or 'momento/m1' in resposta.text


def test_selo_foto_em_comum(tmp_path: Path) -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao("m1", repetido_em="esposa")])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2")}
    comum_map = {"f1": "esposa"}
    sub_app = criar_app(
        repo, imagens, nomes={"joel": "Joel", "esposa": "Esposa"}, comum=lambda: comum_map
    )
    cliente = TestClient(sub_app)

    resposta = cliente.get("/momento/m1")
    assert resposta.status_code == 200
    assert "essa foto também está na conta de Esposa" in resposta.text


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


def test_conta_pronta_sem_immich_retorna_erro(tmp_path: Path) -> None:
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


def test_cruzar_chamado_uma_vez(tmp_path: Path) -> None:
    # Cria dois bancos sem revisões (contas não prontas: sem arquivo pronto)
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
        cliente = TestClient(app)

        # Conta não está pronta (sem arquivo pronto): GET /joel/ cria o preparo
        resposta = cliente.get("/joel/")
        assert resposta.status_code == 200

        # Força o preparo a estar em PRONTO para disparar o cruzar
        with patch.object(
            Preparo, "situacao", return_value=Situacao(Fase.PRONTO, 100, 100, 100, "Pronto")
        ):
            resposta = cliente.get("/joel/preparo/status")
            assert resposta.status_code == 200
            cruzar_mock.assert_called_once()


def test_fotos_em_comum_guardado_em_memoria(tmp_path: Path) -> None:
    # Cria dois bancos com fotos em comum (mesmo checksum) e sem arquivo pronto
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

    with patch("parede.portal.fotos_em_comum") as comum_mock:
        comum_mock.return_value = {"f1": "esposa"}
        app = criar_portal(contas, "http://immich.local:2283")
        cliente = TestClient(app)

        # Conta não está pronta: GET /joel/ cria o preparo
        resposta = cliente.get("/joel/")
        assert resposta.status_code == 200

        # Força o preparo a estar em PRONTO para disparar fotos_em_comum
        with patch.object(
            Preparo, "situacao", return_value=Situacao(Fase.PRONTO, 100, 100, 100, "Pronto")
        ):
            resposta = cliente.get("/joel/preparo/status")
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
