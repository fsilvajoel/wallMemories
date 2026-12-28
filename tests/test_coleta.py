from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

from parede.banco import Banco
from parede.coleta import ResumoColeta, coletar, data_do_nome, eh_print
from parede.immich import ErroImmich, Immich
from parede.tipos import Conta, Foto

JOEL = Conta(
    nome="joel",
    url="http://immich.local:2283",
    chave="chave-sintetica-joel",
    pasta=Path("dados/joel"),
)


def _imich(transporte: httpx.BaseTransport) -> Immich:
    return Immich(JOEL, transporte=transporte)


def _resposta_pagina(itens: list[object], proxima: str | None) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "assets": {
                "count": len(itens),
                "nextCursor": None,
                "nextPage": proxima,
                "items": itens,
            }
        },
    )


def _item(
    id_foto: str,
    *,
    nome_arquivo: str = "foto.jpg",
    local_date_time: str | None = "2023-01-14T15:30:00.000Z",
    exif: dict[str, object] | None = None,
) -> dict[str, object]:
    item: dict[str, object] = {
        "id": id_foto,
        "ownerId": "dono-1",
        "type": "IMAGE",
        "originalFileName": nome_arquivo,
        "originalPath": f"/data/{nome_arquivo}",
        "checksum": "abc=",
        "duplicateId": None,
        "isFavorite": False,
        "isTrashed": False,
        "isOffline": False,
        "isArchived": False,
        "visibility": "timeline",
        "width": 800,
        "height": 600,
        "localDateTime": local_date_time,
        "people": [],
    }
    if exif is None:
        exif = {"timeZone": "UTC-3", "make": "Marca", "model": "Modelo"}
    item["exifInfo"] = exif
    return item


def _imich_com(itens: list[dict[str, object]], proxima: str | None = None) -> Immich:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "dono-1"})
        if request.url.path == "/api/people":
            return httpx.Response(200, json={"people": [], "hasNextPage": False})
        if request.url.path == "/api/search/metadata":
            return _resposta_pagina(itens, proxima)
        return httpx.Response(404)

    return _imich(httpx.MockTransport(handler))


def _foto(
    id_foto: str,
    *,
    nome_arquivo: str = "foto.jpg",
    quando: datetime | None = None,
    camera: str | None = None,
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=nome_arquivo,
        quando=quando,
        largura=800,
        altura=600,
        favorita=False,
        lat=None,
        lon=None,
        cidade=None,
        estado=None,
        pais=None,
        camera=camera,
        duplicata_id=None,
        checksum="abc",
        pessoas=(),
    )


def test_data_do_nome() -> None:
    assert data_do_nome("IMG-20230114-WA0001.jpg") == datetime(2023, 1, 14, 12, 0)
    assert data_do_nome("20230114_153000.jpg") == datetime(2023, 1, 14, 15, 30)
    assert data_do_nome("foto.jpg") is None
    assert data_do_nome("IMG-20231399-WA1.jpg") is None
    ano = date.today().year
    assert data_do_nome(f"IMG-{ano}0615-WA9.jpg") == datetime(ano, 6, 15, 12, 0)
    assert data_do_nome(f"IMG-{ano + 1}0615-WA9.jpg") is None
    assert data_do_nome("IMG-19890114-WA1.jpg") is None
    assert data_do_nome("20230114_250000.jpg") is None  # hora inválida
    assert data_do_nome("20230114_126000.jpg") is None  # minuto inválido


def test_eh_print() -> None:
    assert eh_print(_foto("p1", nome_arquivo="screenshot.png")) is True
    assert eh_print(_foto("p2", nome_arquivo="Captura de tela.jpg")) is True
    assert eh_print(_foto("p3", nome_arquivo="impressao.PRINT")) is True
    assert eh_print(_foto("p4", nome_arquivo="foto.png", camera=None)) is True
    assert eh_print(_foto("p5", nome_arquivo="foto.jpg")) is False
    assert eh_print(_foto("p6", nome_arquivo="foto.png", camera="iPhone")) is False


def test_sem_exif_e_sem_nome_fica_sem_data(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "parede.db")
    imich = _imich_com([_item("f1", nome_arquivo="foto.jpg", exif={})])
    resumo = coletar(imich, banco)
    assert resumo == ResumoColeta(total=1, prints=0, sem_data=1)
    (foto,) = banco.fotos()
    assert foto.id == "f1"
    assert foto.quando is None


def test_coletar_duas_vezes_nao_duplica(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "parede.db")
    itens = [
        _item("f1", nome_arquivo="IMG-20230114-WA0001.jpg"),
        _item("f2", nome_arquivo="20230114_153000.jpg"),
    ]
    imich = _imich_com(itens)
    primeiro = coletar(imich, banco)
    segundo = coletar(imich, banco)
    assert primeiro == ResumoColeta(total=2, prints=0, sem_data=0)
    assert segundo == primeiro
    assert [f.id for f in banco.fotos()] == ["f1", "f2"]


def test_foto_que_sumiu_do_immich_sai_do_banco(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "parede.db")
    coletar(_imich_com([_item("f1"), _item("f2")]), banco)
    assert [f.id for f in banco.fotos()] == ["f1", "f2"]
    coletar(_imich_com([_item("f1")]), banco)
    assert [f.id for f in banco.fotos()] == ["f1"]


def test_erro_no_meio_nao_apaga_nada(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos([_foto("f1"), _foto("f2")])
    contagem: list[int] = [0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "dono-1"})
        if request.url.path == "/api/search/metadata":
            contagem[0] += 1
            if contagem[0] == 1:
                return _resposta_pagina([_item("f1")], "2")
            return httpx.Response(500)
        return httpx.Response(404)

    imich = _imich(httpx.MockTransport(handler))
    with pytest.raises(ErroImmich):
        coletar(imich, banco)
    assert contagem[0] == 2
    assert [f.id for f in banco.fotos()] == ["f1", "f2"]


def test_banco_aceita_mais_de_uma_thread(tmp_path: Path) -> None:
    import threading

    banco = Banco(tmp_path / "parede.db")
    fotos = [_foto("f1"), _foto("f2")]

    def worker() -> None:
        for _ in range(10):
            banco.salvar_fotos(fotos)
            assert len(banco.fotos()) == 2

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
