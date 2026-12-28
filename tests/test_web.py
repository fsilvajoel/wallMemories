from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from parede.revisao import (
    CorteXYL,
    Estado,
    Revisao,
    ajustar_corte,
)
from parede.tipos import Foto
from parede.web import criar_app


class ImagensFalsas:
    """Imagens em memoria que gravam as chamadas para previo e polaroid."""

    def __init__(self) -> None:
        self.previas: list[str] = []
        self.polaroids: list[tuple[str, CorteXYL, str]] = []

    def previa(self, foto_id: str) -> bytes:
        self.previas.append(foto_id)
        return b"previa-foto"

    def polaroid(self, foto_id: str, corte: CorteXYL, legenda: str) -> bytes:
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


def _revisao(
    id: str = "m1",
    *,
    estado: Estado = Estado.NOVO,
    escolhidas: tuple[str, ...] = ("f1", "f2"),
    reservas: tuple[str, ...] = ("r1",),
    sem_local: tuple[str, ...] = ("f1",),
    cortes: dict[str, CorteXYL] | None = None,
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
        cortes=cortes if cortes is not None else {"f1": (0.1, 0.2, 0.5), "f2": (0.0, 0.0, 1.0), "r1": (0.0, 0.0, 1.0)},
        sem_local=sem_local,
        repetido_em=None,
    )


def _cliente(repo: RepositorioFalso, imagens: ImagensFalsas) -> TestClient:
    return TestClient(criar_app(repo, imagens))  # type: ignore[arg-type]


def _cabecalho() -> dict[str, str]:
    return {"X-Parede": "1"}


def test_trocar_foto() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    cliente = _cliente(repo, imagens)

    resposta = cliente.post("/momento/m1/trocar", json={"sai": "f1", "entra": "r1"}, headers=_cabecalho())
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["escolhidas"] == ["r1", "f2"]
    assert dados["reservas"] == ["f1"]
    assert dados["editado"] is True
    assert len(repo.salvas) == 1
    assert repo.salvas[0].editado is True


def test_tirar_e_incluir() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    cliente = _cliente(repo, imagens)

    resposta = cliente.post("/momento/m1/tirar", json={"foto_id": "f1"}, headers=_cabecalho())
    assert resposta.status_code == 200
    assert resposta.json()["escolhidas"] == ["f2"]
    assert resposta.json()["reservas"] == ["f1", "r1"]

    resposta = cliente.post("/momento/m1/incluir", json={"foto_id": "f1"}, headers=_cabecalho())
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["escolhidas"] == ["f2", "f1"]
    assert dados["reservas"] == ["r1"]
    assert dados["editado"] is True


def test_aprovar_e_descartar() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao(estado=Estado.NOVO)])
    cliente = _cliente(repo, imagens)

    resposta = cliente.post("/momento/m1/estado", json={"estado": "aprovado"}, headers=_cabecalho())
    assert resposta.status_code == 200
    assert resposta.json()["estado"] == "aprovado"

    resposta = cliente.post("/momento/m1/estado", json={"estado": "descartado"}, headers=_cabecalho())
    assert resposta.status_code == 200
    assert resposta.json()["estado"] == "descartado"


def test_editar_legenda_persiste_no_repositorio() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    resposta = cliente.post(
        "/momento/m1/legenda", json={"foto_id": "f2", "texto": "Novo texto"}, headers=_cabecalho()
    )
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["legendas"]["f2"] == "Novo texto"
    assert "f2" not in dados["sem_local"]
    assert dados["editado"] is True

    salva = repo.salvas[-1]
    assert salva.legendas["f2"] == "Novo texto"
    assert "f2" not in salva.sem_local
    assert salva.editado is True


def test_legenda_editada_aparece_na_previa() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    cliente.post(
        "/momento/m1/legenda", json={"foto_id": "f2", "texto": "Texto editado"}, headers=_cabecalho()
    )
    resposta = cliente.get("/polaroid/m1/f2")
    assert resposta.status_code == 200
    assert resposta.content == b"polaroid"
    assert imagens.polaroids[-1] == ("f2", (0.0, 0.0, 1.0), "Texto editado")


def test_legenda_com_html_sai_escapada() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    cliente.post(
        "/momento/m1/legenda", json={"foto_id": "f2", "texto": "<b>oi</b>"}, headers=_cabecalho()
    )
    resposta = cliente.get("/momento/m1")
    corpo = resposta.text
    assert "&lt;b&gt;oi&lt;/b&gt;" in corpo
    assert "<b>oi</b>" not in corpo


def test_sem_local_e_destacado_ate_editar() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    resposta = cliente.get("/momento/m1")
    assert resposta.status_code == 200
    assert "falta local" in resposta.text

    cliente.post(
        "/momento/m1/legenda", json={"foto_id": "f1", "texto": "Ja tem local"}, headers=_cabecalho()
    )
    resposta = cliente.get("/momento/m1")
    assert "falta local" not in resposta.text


def test_post_sem_cabecalho_da_403() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    resposta = cliente.post("/momento/m1/estado", json={"estado": "aprovado"})
    assert resposta.status_code == 403


def test_body_tem_data_momento() -> None:
    imagens = ImagensFalsas()
    revisao = _revisao(id="m2")
    repo = RepositorioFalso([revisao])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    cliente = _cliente(repo, imagens)

    resposta = cliente.get("/momento/m2")
    assert resposta.status_code == 200
    assert 'data-momento="m2"' in resposta.text


def test_img_tem_data_foto_id() -> None:
    imagens = ImagensFalsas()
    revisao = _revisao(id="m3")
    repo = RepositorioFalso([revisao])
    repo.fotos = {"f1": _foto("f1"), "f2": _foto("f2"), "r1": _foto("r1")}
    cliente = _cliente(repo, imagens)

    resposta = cliente.get("/momento/m3")
    assert resposta.status_code == 200
    corpo = resposta.text
    assert 'data-foto-id="f1"' in corpo
    assert 'data-foto-id="f2"' in corpo


def test_polaroid_tem_dados_de_corte_e_dimensoes() -> None:
    imagens = ImagensFalsas()
    revisao = _revisao(
        id="m4",
        cortes={"f1": (0.125, 0.25, 0.5), "f2": (0.0, 0.0, 1.0)},
    )
    repo = RepositorioFalso([revisao])
    repo.fotos = {
        "f1": _foto("f1", largura=4000, altura=3000),
        "f2": _foto("f2", largura=2000, altura=1500),
        "r1": _foto("r1"),
    }
    cliente = _cliente(repo, imagens)

    resposta = cliente.get("/momento/m4")
    assert resposta.status_code == 200
    corpo = resposta.text
    assert 'data-corte-x="0.125"' in corpo
    assert 'data-corte-y="0.25"' in corpo
    assert 'data-corte-lado="0.5"' in corpo
    assert 'data-largura="4000"' in corpo
    assert 'data-altura="3000"' in corpo


def test_foto_fora_das_revisoes_da_404() -> None:
    imagens = ImagensFalsas()
    repo = RepositorioFalso([_revisao()])
    cliente = _cliente(repo, imagens)

    assert cliente.get("/foto/desconhecida").status_code == 404
    assert cliente.get("/polaroid/m1/desconhecida").status_code == 404
    assert cliente.get("/polaroid/inexistente/f1").status_code == 404


def test_ajustar_corte_valida_limites_da_foto() -> None:
    revisao = _revisao()
    foto_grande = Foto(
        id="f1",
        nome_arquivo="f1.jpg",
        quando=datetime(2023, 1, 14, 10, 30),
        largura=4000,
        altura=3000,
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

    # (0.125, 0, 1): 0.125*4000 + 1*3000 = 3500 <= 4000; 0*3000 + 1*3000 = 3000 <= 3000 -> aceito
    r1 = ajustar_corte(revisao, foto_grande, (0.125, 0.0, 1.0))
    assert r1.cortes["f1"] == (0.125, 0.0, 1.0)
    assert r1.editado is True

    # (0.3, 0, 1): 0.3*4000 + 1*3000 = 4200 > 4000 -> recusado
    try:
        ajustar_corte(revisao, foto_grande, (0.3, 0.0, 1.0))
        assert False, "deveria ter lancado ValueError"
    except ValueError:
        pass


def test_aviso_de_resolucao() -> None:
    imagens = ImagensFalsas()
    revisao = _revisao(
        cortes={"f1": (0.1, 0.2, 0.5), "f2": (0.0, 0.0, 1.0), "r1": (0.0, 0.0, 1.0)}
    )
    repo = RepositorioFalso([revisao])
    repo.fotos = {"f1": _foto("f1", largura=600, altura=400), "f2": _foto("f2"), "r1": _foto("r1")}
    cliente = _cliente(repo, imagens)

    resposta = cliente.get("/momento/m1")
    assert resposta.status_code == 200
    corpo = resposta.text
    assert corpo.count("resolução baixa para impressão") == 1
