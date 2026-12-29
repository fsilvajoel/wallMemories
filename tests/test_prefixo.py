from __future__ import annotations

from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from parede.revisao import Estado, Revisao
from parede.tipos import Foto
from parede.web import criar_app


class ImagensFalsas:
    """Imagens em memoria que gravam as chamadas para previa e polaroid."""

    def __init__(self) -> None:
        self.previas: list[str] = []
        self.polaroids: list[tuple[str, tuple[float, float, float], str]] = []

    def previa(self, foto_id: str) -> bytes:
        self.previas.append(foto_id)
        return b"previa-foto"

    def polaroid(self, foto_id: str, corte: tuple[float, float, float], legenda: str) -> bytes:
        self.polaroids.append((foto_id, corte, legenda))
        return b"polaroid"


class RepositorioFalso:
    """Repositorio em memoria que registra as revisoes salvas."""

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


def _foto(id: str, largura: int = 2000, altura: int = 1500) -> Foto:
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
        checksum="soma",
        pessoas=(),
    )


def _revisao(id: str = "m1") -> Revisao:
    return Revisao(
        id=id,
        titulo="Viagem",
        inicio=datetime(2023, 1, 14, 9, 0),
        fim=datetime(2023, 1, 14, 19, 0),
        motivos=("viagem",),
        nota=2.5,
        total_fotos=3,
        estado=Estado.NOVO,
        editado=False,
        escolhidas=("f1", "f2"),
        reservas=("r1",),
        legendas={"f1": "Praia", "f2": "Mar", "r1": "Por do sol"},
        cortes={"f1": (0.1, 0.2, 0.5), "f2": (0.0, 0.0, 1.0), "r1": (0.0, 0.0, 1.0)},
        sem_local=("f1",),
        repetido_em=None,
    )


def test_prefixo_data_base_e_links() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    sub = criar_app(repo, imagens)
    app = FastAPI()
    app.mount("/joel", sub)
    cliente = TestClient(app)

    resposta = cliente.get("/joel/")
    assert resposta.status_code == 200
    assert 'data-base="/joel"' in resposta.text
    assert '/joel/momento/m1' in resposta.text
    assert '/joel/foto/' in resposta.text

    resposta = cliente.get("/joel/momento/m1")
    assert resposta.status_code == 200
    assert '/joel/polaroid/' in resposta.text


def test_prefixo_post_estado() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    sub = criar_app(repo, imagens)
    app = FastAPI()
    app.mount("/joel", sub)
    cliente = TestClient(app)

    resposta = cliente.post(
        "/joel/momento/m1/estado",
        json={"estado": "aprovado"},
        headers={"X-Parede": "1"},
    )
    assert resposta.status_code == 200
    assert resposta.json()["estado"] == "aprovado"


def test_sem_prefixo_data_base_vazio() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = TestClient(criar_app(repo, imagens))

    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert 'data-base=""' in resposta.text
