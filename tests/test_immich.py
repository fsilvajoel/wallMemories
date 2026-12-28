import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

from parede.config import Conta
from parede.immich import ErroImmich, Immich
from parede.tipos import Rosto

JOEL = Conta(
    nome="joel",
    url="http://immich.local:2283",
    chave="chave-sintetica-joel",
    pasta=Path("dados/joel"),
)


def _imich(transporte: httpx.MockTransport) -> Immich:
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


def _asset(
    id_foto: str,
    *,
    dono: str = "dono-1",
    nome_arquivo: str = "foto.jpg",
    largura: int = 100,
    altura: int = 100,
    exif: dict[str, object] | None = None,
    local_date_time: str | None = "2023-01-14T15:30:00.000Z",
    trashed: bool = False,
    offline: bool = False,
    favorita: bool = True,
    pessoas: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    item: dict[str, object] = {
        "id": id_foto,
        "ownerId": dono,
        "type": "IMAGE",
        "originalFileName": nome_arquivo,
        "originalPath": f"/data/{nome_arquivo}",
        "checksum": "abc=",
        "duplicateId": None,
        "isFavorite": favorita,
        "isTrashed": trashed,
        "isOffline": offline,
        "isArchived": False,
        "visibility": "timeline",
        "width": largura,
        "height": altura,
        "localDateTime": local_date_time,
        "fileCreatedAt": "2023-01-14T18:30:00.000Z",
        "people": pessoas if pessoas is not None else [],
    }
    if exif is None:
        exif = {
            "dateTimeOriginal": "2023-01-14T18:30:00.000Z",
            "timeZone": "UTC-3",
            "make": "Marca",
            "model": "Modelo",
            "latitude": -10.5,
            "longitude": -40.5,
            "city": "Cidade Teste",
            "state": "Estado Teste",
            "country": "Brasil",
        }
    item["exifInfo"] = exif
    return item


def test_fotos_segue_paginas_ate_o_fim() -> None:
    dono = "dono-1"
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono, "name": "Teste"})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            corpos.append(json.loads(request.content or b"{}"))
            if "page" in corpos[-1]:
                return _resposta_pagina([_asset("f2", dono=dono)], None)
            return _resposta_pagina(
                [
                    _asset(
                        "f1",
                        dono=dono,
                        largura=3024,
                        altura=4032,
                        pessoas=[{"id": "p1", "name": "Pessoa Teste", "birthDate": None, "isHidden": False}],
                    )
                ],
                "2",
            )
        return httpx.Response(404)

    obtidas = list(_imich(httpx.MockTransport(handler)).fotos())

    assert [f.id for f in obtidas] == ["f1", "f2"]
    assert corpos[0] == {
        "type": "IMAGE",
        "withExif": True,
        "withPeople": True,
        "size": 1000,
    }
    assert corpos[1] == {
        "type": "IMAGE",
        "withExif": True,
        "withPeople": True,
        "size": 1000,
        "page": 2,
    }
    f1 = obtidas[0]
    assert f1.nome_arquivo == "foto.jpg"
    assert f1.largura == 3024
    assert f1.altura == 4032
    assert f1.lat == -10.5
    assert f1.lon == -40.5
    assert f1.cidade == "Cidade Teste"
    assert f1.estado == "Estado Teste"
    assert f1.pais == "Brasil"
    assert f1.camera == "Marca Modelo"
    assert f1.quando == datetime(2023, 1, 14, 15, 30)
    assert f1.quando.tzinfo is None
    assert f1.checksum == "abc="
    assert f1.duplicata_id is None
    assert f1.pessoas == ("p1",)


def test_fotos_ignora_outro_dono_lixeira_e_offline() -> None:
    dono = "dono-1"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            return _resposta_pagina(
                [
                    _asset("f1", dono=dono),
                    _asset("f2", dono="outro"),
                    _asset("f3", dono=dono, trashed=True),
                    _asset("f4", dono=dono, offline=True),
                ],
                None,
            )
        return httpx.Response(404)

    assert [f.id for f in list(_imich(httpx.MockTransport(handler)).fotos())] == ["f1"]


def test_quando_somente_com_make_modelo_ou_fuso() -> None:
    dono = "dono-1"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            return _resposta_pagina(
                [
                    _asset(
                        "f1",
                        dono=dono,
                        exif={
                            "dateTimeOriginal": "2023-01-14T18:30:00.000Z",
                            "timeZone": "UTC-3",
                            "make": "Marca",
                            "model": "Modelo",
                        },
                        local_date_time="2023-01-14T15:30:00.000Z",
                    ),
                    _asset(
                        "f2",
                        dono=dono,
                        exif={"dateTimeOriginal": "2023-01-14T18:30:00.000Z"},
                        local_date_time="2023-01-14T16:00:00.000Z",
                    ),
                    _asset("f3", dono=dono, exif={}, local_date_time=None),
                ],
                None,
            )
        return httpx.Response(404)

    obtidas = {f.id: f for f in list(_imich(httpx.MockTransport(handler)).fotos())}
    assert obtidas["f1"].quando == datetime(2023, 1, 14, 15, 30)
    assert obtidas["f1"].quando.tzinfo is None
    assert obtidas["f2"].quando is None
    assert obtidas["f3"].quando is None


def test_rostos_viram_fracoes_entre_zero_e_um() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if (
            request.method == "GET"
            and request.url.path == "/api/faces"
            and request.url.params.get("id") == "foto-1"
        ):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "r1",
                        "imageWidth": 1000,
                        "imageHeight": 500,
                        "boundingBoxX1": 100,
                        "boundingBoxX2": 300,
                        "boundingBoxY1": 100,
                        "boundingBoxY2": 200,
                        "person": None,
                    }
                ],
            )
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).rostos("foto-1") == [
        Rosto(x1=0.1, y1=0.2, x2=0.3, y2=0.4)
    ]


def test_rostos_limita_fracoes_a_zero_e_um() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/faces":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "r1",
                        "imageWidth": 100,
                        "imageHeight": 100,
                        "boundingBoxX1": -50,
                        "boundingBoxY1": -50,
                        "boundingBoxX2": 200,
                        "boundingBoxY2": 500,
                        "person": None,
                    }
                ],
            )
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).rostos("foto-1") == [
        Rosto(x1=0.0, y1=0.0, x2=1.0, y2=1.0)
    ]


def test_busca_envia_filtros_com_z_e_pagina() -> None:
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/search/smart":
            corpos.append(json.loads(request.content or b"{}"))
            if "page" in corpos[-1]:
                return _resposta_pagina([{"id": "f2"}], None)
            return _resposta_pagina([{"id": "f1"}], "2")
        return httpx.Response(404)

    de = datetime(2023, 1, 14)
    ate = datetime(2023, 1, 15)
    assert _imich(httpx.MockTransport(handler)).buscar("praia", de, ate) == ["f1", "f2"]
    assert corpos[0] == {
        "query": "praia",
        "type": "IMAGE",
        "takenAfter": "2023-01-14T00:00:00Z",
        "takenBefore": "2023-01-15T00:00:00Z",
        "size": 1000,
    }
    assert corpos[1]["page"] == 2


def test_pessoas_pagina_e_usa_nascimento_e_oculto() -> None:
    pedidos: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/people":
            pedidos.append(dict(request.url.params))
            if pedidos[-1].get("page") == "1":
                return httpx.Response(
                    200,
                    json={
                        "total": 2,
                        "hidden": 0,
                        "hasNextPage": True,
                        "people": [
                            {
                                "id": "p1",
                                "name": "Pessoa Teste",
                                "birthDate": "1990-05-20",
                                "isHidden": False,
                                "isFavorite": True,
                            },
                            {"id": "p2", "name": "", "birthDate": None, "isHidden": False, "isFavorite": False},
                            {
                                "id": "p3",
                                "name": None,
                                "birthDate": None,
                                "isHidden": True,
                                "isFavorite": False,
                            },
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "hidden": 0,
                    "hasNextPage": False,
                    "people": [
                        {
                            "id": "p4",
                            "name": "Outra",
                            "birthDate": "1980-01-01",
                            "isHidden": False,
                            "isFavorite": False,
                        }
                    ],
                },
            )
        return httpx.Response(404)

    resultado = _imich(httpx.MockTransport(handler)).pessoas()
    assert [p.id for p in resultado] == ["p1", "p4"]
    assert resultado[0].nascimento == date(1990, 5, 20)
    assert resultado[0].favorita is True
    assert pedidos[0] == {"page": "1", "size": "1000"}
    assert pedidos[1] == {"page": "2", "size": "1000"}


def test_ids_do_album_percorre_todas_as_paginas() -> None:
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            corpos.append(json.loads(request.content or b"{}"))
            if "page" in corpos[-1]:
                return _resposta_pagina([{"id": "f2"}], None)
            return _resposta_pagina([{"id": "f1"}], "2")
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).ids_do_album("al1") == {"f1", "f2"}
    assert corpos[0] == {"albumIds": ["al1"], "size": 1000}
    assert corpos[1] == {"albumIds": ["al1"], "size": 1000, "page": 2}


def test_achar_album_envia_nome_e_ativo() -> None:
    pedidos: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/albums":
            pedidos.append(dict(request.url.params))
            return httpx.Response(
                200,
                json=[{"id": "al1", "albumName": "Parede"}, {"id": "al2", "albumName": "Outro"}],
            )
        return httpx.Response(404)

    imich = _imich(httpx.MockTransport(handler))
    assert imich.achar_album("Parede") == "al1"
    assert imich.achar_album("Inexistente") is None
    assert pedidos == [
        {"name": "Parede", "isOwned": "true"},
        {"name": "Inexistente", "isOwned": "true"},
    ]


def test_criar_album_envia_nome() -> None:
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/albums":
            corpos.append(json.loads(request.content or b"{}"))
            return httpx.Response(200, json={"id": "al1", "albumName": "Parede"})
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).criar_album("Parede") == "al1"
    assert corpos == [{"albumName": "Parede"}]


def test_adicionar_ao_album_em_lotes_de_no_maximo_500() -> None:
    lotes: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and request.url.path == "/api/albums/al1/assets":
            corpo = json.loads(request.content or b"{}")
            lote = corpo["ids"]
            lotes.append(lote)
            return httpx.Response(
                200, json=[{"id": id_foto, "success": True} for id_foto in lote]
            )
        return httpx.Response(404)

    ids = [f"f{i}" for i in range(1200)]
    _imich(httpx.MockTransport(handler)).adicionar_ao_album("al1", ids)
    assert [len(lote) for lote in lotes] == [500, 500, 200]


def test_adicionar_ao_album_ignora_duplicata_mas_outro_erro_falha() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and request.url.path == "/api/albums/al1/assets":
            corpo = json.loads(request.content or b"{}")
            if "f2" in corpo["ids"]:
                return httpx.Response(
                    200,
                    json=[
                        {"id": "f1", "success": True},
                        {"id": "f2", "success": False, "error": "duplicate"},
                    ],
                )
            return httpx.Response(
                200, json=[{"id": "f3", "success": False, "error": "nao-encontrado"}]
            )
        return httpx.Response(404)

    imich = _imich(httpx.MockTransport(handler))
    imich.adicionar_ao_album("al1", ["f1", "f2"])
    with pytest.raises(ErroImmich):
        imich.adicionar_ao_album("al1", ["f3"])


def test_baixar_original_grava_via_stream_e_renomeia(tmp_path: Path) -> None:
    destino = tmp_path / "imagem.jpg"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/assets/foto-1/original":
            return httpx.Response(200, content=b"conteudo-da-foto")
        return httpx.Response(404)

    _imich(httpx.MockTransport(handler)).baixar_original("foto-1", destino)

    assert destino.read_bytes() == b"conteudo-da-foto"
    assert list(tmp_path.glob("*.tmp")) == []


def test_baixar_original_erro_nao_deixa_parcial(tmp_path: Path) -> None:
    destino = tmp_path / "imagem.jpg"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(ErroImmich):
        _imich(httpx.MockTransport(handler)).baixar_original("foto-1", destino)
    assert not destino.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_meu_id_devolve_id_da_conta() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/users/me"
        return httpx.Response(200, json={"id": "u1", "name": "Teste"})

    assert _imich(httpx.MockTransport(handler)).meu_id() == "u1"


def test_previa_devolve_bytes_da_miniatura() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/assets/foto-1/thumbnail":
            assert request.url.params.get("size") == "preview"
            return httpx.Response(200, content=b"mini")
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).previa("foto-1") == b"mini"


def test_erro_401_diz_qual_variavel_conferir() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    imich = _imich(httpx.MockTransport(handler))
    with pytest.raises(ErroImmich) as exc:
        imich.meu_id()
    mensagem = str(exc.value)
    assert "IMMICH_KEY_JOEL" in mensagem
    assert "chave-sintetica-joel" not in mensagem


def test_cliente_tem_timeout_de_60_segundos() -> None:
    imich = _imich(httpx.MockTransport(lambda request: httpx.Response(200, json={"id": "u1"})))
    timeout = imich._cliente.timeout
    assert timeout.connect == 60.0
    assert timeout.read == 60.0
    assert timeout.write == 60.0
    assert timeout.pool == 60.0
