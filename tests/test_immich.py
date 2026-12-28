import json
from datetime import datetime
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


def test_fotos_segue_cursor_ate_o_fim() -> None:
    dono = "dono-1"
    asset_a = {"id": "f1", "fileName": "a.jpg", "ownerId": dono}
    asset_b = {"id": "f2", "fileName": "b.jpg", "ownerId": dono}
    corpos: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            corpo = json.loads(request.content or b"{}")
            corpos.append(corpo)
            if "cursor" in corpo:
                return httpx.Response(200, json={"assets": [asset_b], "nextCursor": None})
            return httpx.Response(200, json={"assets": [asset_a], "nextCursor": "cursor-2"})
        return httpx.Response(404)

    obtidas = list(_imich(httpx.MockTransport(handler)).fotos())

    assert [f.id for f in obtidas] == ["f1", "f2"]
    assert corpos[0] == {
        "type": "IMAGE",
        "withExif": True,
        "withPeople": True,
        "size": 1000,
    }
    assert corpos[1]["cursor"] == "cursor-2"
    assert obtidas[0].quando is None


def test_fotos_ignora_outro_dono_e_lixeira() -> None:
    dono = "dono-1"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            return httpx.Response(
                200,
                json={
                    "assets": [
                        {"id": "f1", "fileName": "a.jpg", "ownerId": dono},
                        {"id": "f2", "fileName": "b.jpg", "ownerId": "outro"},
                        {"id": "f3", "fileName": "c.jpg", "ownerId": dono, "isTrashed": True},
                    ],
                    "nextCursor": None,
                },
            )
        return httpx.Response(404)

    assert [f.id for f in list(_imich(httpx.MockTransport(handler)).fotos())] == ["f1"]


def test_quando_usa_hora_local_e_none_sem_exif() -> None:
    dono = "dono-1"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": dono})
        if request.method == "POST" and request.url.path == "/api/search/metadata":
            return httpx.Response(
                200,
                json={
                    "assets": [
                        {
                            "id": "f1",
                            "fileName": "com-exif.jpg",
                            "ownerId": dono,
                            "exifInfo": {"dateTimeOriginal": "2023-01-14T09:00:00"},
                            "localDateTime": "2023-01-14T09:00:00",
                        },
                        {
                            "id": "f2",
                            "fileName": "sem-exif.jpg",
                            "ownerId": dono,
                            "exifInfo": {"dateTimeOriginal": None},
                            "localDateTime": "2023-01-14T10:00:00",
                        },
                    ],
                    "nextCursor": None,
                },
            )
        return httpx.Response(404)

    obtidas = {f.id: f for f in list(_imich(httpx.MockTransport(handler)).fotos())}
    assert obtidas["f1"].quando == datetime(2023, 1, 14, 9, 0)
    assert obtidas["f1"].quando.tzinfo is None
    assert obtidas["f2"].quando is None


def test_rostos_viram_fracoes() -> None:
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
                        "x1": 100,
                        "y1": 100,
                        "x2": 300,
                        "y2": 300,
                        "imageWidth": 1000,
                        "imageHeight": 1000,
                    }
                ],
            )
        return httpx.Response(404)

    assert _imich(httpx.MockTransport(handler)).rostos("foto-1") == [
        Rosto(x1=0.1, y1=0.1, x2=0.3, y2=0.3)
    ]


def test_erro_401_diz_qual_variavel_conferir() -> None:
    chave = "chave-sintetica-joel"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    imich = _imich(httpx.MockTransport(handler))
    with pytest.raises(ErroImmich) as exc:
        imich.meu_id()
    mensagem = str(exc.value)
    assert "IMMICH_KEY_JOEL" in mensagem
    assert chave not in mensagem
