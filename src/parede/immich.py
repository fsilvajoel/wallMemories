from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

import httpx

from .tipos import Conta, Foto, Pessoa, Rosto


class ErroImmich(RuntimeError):
    """Erro na chamada da API do Immich (sem vazar a chave)."""


class Immich:
    """Cliente da API oficial do Immich 4.0.1."""

    def __init__(self, conta: Conta, transporte: httpx.BaseTransport | None = None) -> None:
        self._conta = conta
        self._cliente = httpx.Client(
            base_url=str(conta.url).rstrip("/") + "/api",
            headers={"x-api-key": conta.chave},
            transport=transporte,
        )

    def _variavel_chave(self) -> str:
        return f"IMMICH_KEY_{self._conta.nome.upper()}"

    def _verificar(self, resposta: httpx.Response) -> None:
        if resposta.status_code == 401:
            raise ErroImmich(
                f"Falha 401 no Immich para conta {self._conta.nome}: "
                f"verifique {self._variavel_chave()} no .env"
            )
        if resposta.status_code >= 400:
            raise ErroImmich(f"Erro {resposta.status_code} na API do Immich")

    def meu_id(self) -> str:
        resposta = self._cliente.get("/users/me")
        self._verificar(resposta)
        dados = resposta.json()
        if not isinstance(dados, dict):
            raise ErroImmich("Resposta inesperada de /users/me")
        id_usuario = dados.get("id")
        if not isinstance(id_usuario, str):
            raise ErroImmich("Resposta inesperada de /users/me")
        return id_usuario

    def fotos(self) -> Iterator[Foto]:
        dono = self.meu_id()
        cursor: str | None = None
        while True:
            corpo: dict[str, object] = {
                "type": "IMAGE",
                "withExif": True,
                "withPeople": True,
                "size": 1000,
            }
            if cursor is not None:
                corpo["cursor"] = cursor
            resposta = self._cliente.post("/search/metadata", json=corpo)
            self._verificar(resposta)
            dados = resposta.json()
            itens = dados.get("assets", []) if isinstance(dados, dict) else []
            for item in itens:
                if not isinstance(item, dict):
                    continue
                if item.get("ownerId") != dono:
                    continue
                if item.get("isTrashed") is True:
                    continue
                yield self._monta_foto(item)
            proximo = dados.get("nextCursor") if isinstance(dados, dict) else None
            cursor = proximo if isinstance(proximo, str) else None
            if cursor is None:
                break

    def pessoas(self) -> list[Pessoa]:
        lista: list[Pessoa] = []
        cursor: str | None = None
        while True:
            params: dict[str, str] = {}
            if cursor is not None:
                params["cursor"] = cursor
            resposta = self._cliente.get("/people", params=params)
            self._verificar(resposta)
            dados = resposta.json()
            if isinstance(dados, list):
                pagina: list[object] = dados
                proximo: str | None = None
            elif isinstance(dados, dict):
                pagina = dados.get("people", [])
                if not isinstance(pagina, list):
                    pagina = []
                bruto_proximo = dados.get("nextCursor")
                proximo = bruto_proximo if isinstance(bruto_proximo, str) else None
            else:
                pagina = []
                proximo = None
            for item in pagina:
                if not isinstance(item, dict):
                    continue
                if item.get("hidden") is True:
                    continue
                nome = item.get("name")
                if not isinstance(nome, str) or not nome.strip():
                    continue
                nascimento: date | None = None
                bruto_nascimento = item.get("birthday")
                if isinstance(bruto_nascimento, str):
                    try:
                        nascimento = date.fromisoformat(bruto_nascimento)
                    except ValueError:
                        nascimento = None
                lista.append(
                    Pessoa(
                        id=str(item["id"]),
                        nome=nome.strip(),
                        nascimento=nascimento,
                        favorita=bool(item.get("isFavorite")),
                    )
                )
            cursor = proximo
            if cursor is None:
                break
        return lista

    def rostos(self, foto_id: str) -> list[Rosto]:
        resposta = self._cliente.get("/faces", params={"id": foto_id})
        self._verificar(resposta)
        dados = resposta.json()
        if isinstance(dados, list):
            itens: list[object] = dados
        elif isinstance(dados, dict):
            itens = dados.get("faces", [])
            if not isinstance(itens, list):
                itens = []
        else:
            itens = []
        saida: list[Rosto] = []
        for item in itens:
            if not isinstance(item, dict):
                continue
            largura = item.get("imageWidth") or item.get("largura") or 1
            altura = item.get("imageHeight") or item.get("altura") or 1
            try:
                w = float(largura)
                h = float(altura)
            except (TypeError, ValueError):
                w, h = 1.0, 1.0
            if w == 0 or h == 0:
                w, h = 1.0, 1.0
            saida.append(
                Rosto(
                    x1=float(item["x1"]) / w,
                    y1=float(item["y1"]) / h,
                    x2=float(item["x2"]) / w,
                    y2=float(item["y2"]) / h,
                )
            )
        return saida

    def buscar(self, texto: str, de: datetime, ate: datetime) -> list[str]:
        resposta = self._cliente.post(
            "/search/smart",
            json={"text": texto, "after": de.isoformat(), "before": ate.isoformat()},
        )
        self._verificar(resposta)
        return self._extrair_ids(resposta.json())

    def previa(self, foto_id: str) -> bytes:
        resposta = self._cliente.get(f"/assets/{foto_id}/thumbnail", params={"size": "preview"})
        self._verificar(resposta)
        return resposta.content

    def baixar_original(self, foto_id: str, destino: Path) -> None:
        resposta = self._cliente.get(f"/assets/{foto_id}/original")
        self._verificar(resposta)
        destino.write_bytes(resposta.content)

    def achar_album(self, nome: str) -> str | None:
        resposta = self._cliente.get("/albums")
        self._verificar(resposta)
        dados = resposta.json()
        itens: list[object]
        if isinstance(dados, list):
            itens = dados
        elif isinstance(dados, dict):
            itens = dados.get("albums", [])
            if not isinstance(itens, list):
                itens = []
        else:
            itens = []
        for item in itens:
            if not isinstance(item, dict):
                continue
            if str(item.get("albumName") or "") == nome:
                valor = item.get("id")
                return str(valor) if valor is not None else None
        return None

    def criar_album(self, nome: str) -> str:
        resposta = self._cliente.post("/albums", json={"albumName": nome})
        self._verificar(resposta)
        return str(resposta.json()["id"])

    def ids_do_album(self, album_id: str) -> set[str]:
        resposta = self._cliente.post(
            "/search/metadata", json={"albumIds": [album_id], "type": "IMAGE"}
        )
        self._verificar(resposta)
        return set(self._extrair_ids(resposta.json()))

    def adicionar_ao_album(self, album_id: str, ids: list[str]) -> None:
        resposta = self._cliente.put(f"/albums/{album_id}/assets", json={"ids": ids})
        self._verificar(resposta)

    def _extrair_ids(self, dados: object) -> list[str]:
        if isinstance(dados, list):
            itens: list[object] = dados
        elif isinstance(dados, dict):
            itens = dados.get("assets", [])
            if not isinstance(itens, list):
                itens = []
        else:
            itens = []
        saida: list[str] = []
        for item in itens:
            if isinstance(item, dict):
                valor = item.get("id")
            else:
                valor = item
            if isinstance(valor, str):
                saida.append(valor)
            elif valor is not None:
                saida.append(str(valor))
        return saida

    def _hora_local(self, texto: str) -> datetime | None:
        try:
            dt = datetime.fromisoformat(texto)
        except ValueError:
            return None
        return dt.replace(tzinfo=None)

    def _monta_foto(self, item: dict[str, object]) -> Foto:
        exif = item.get("exifInfo")
        exif = exif if isinstance(exif, dict) else {}
        date_original = exif.get("dateTimeOriginal")
        local = item.get("localDateTime")
        quando = self._hora_local(local) if date_original is not None and isinstance(local, str) else None

        geo = exif.get("reverseGeocoding")
        geo = geo if isinstance(geo, dict) else {}

        gps = exif.get("gps")
        gps = gps if isinstance(gps, dict) else {}

        latitude = exif.get("gpsLatitude")
        if latitude is None:
            latitude = gps.get("latitude")
        longitude = exif.get("gpsLongitude")
        if longitude is None:
            longitude = gps.get("longitude")

        make = exif.get("make")
        modelo = exif.get("modelo") or exif.get("model")
        camera: str | None = None
        partes = [str(make) if isinstance(make, str) else "", str(modelo) if isinstance(modelo, str) else ""]
        texto = " ".join(partes).strip()
        if texto:
            camera = texto

        largura = exif.get("imageWidth") or item.get("width")
        altura = exif.get("imageHeight") or item.get("height")

        nome_arquivo = item.get("fileName")
        if not isinstance(nome_arquivo, str) or not nome_arquivo:
            caminho = item.get("originalPath")
            if isinstance(caminho, str) and caminho:
                nome_arquivo = Path(caminho).name
            else:
                nome_arquivo = "sem-nome"

        pessoas_ids: list[str] = []
        pessoas_item = item.get("people")
        if isinstance(pessoas_item, list):
            for pessoa in pessoas_item:
                if isinstance(pessoa, dict):
                    pid = pessoa.get("id")
                    if isinstance(pid, str):
                        pessoas_ids.append(pid)

        return Foto(
            id=str(item["id"]),
            nome_arquivo=nome_arquivo,
            quando=quando,
            largura=int(largura) if isinstance(largura, int | float) else 0,
            altura=int(altura) if isinstance(altura, int | float) else 0,
            favorita=bool(item.get("isFavorite")),
            lat=float(latitude) if isinstance(latitude, int | float) else None,
            lon=float(longitude) if isinstance(longitude, int | float) else None,
            cidade=_texto_opcional(geo.get("city")),
            estado=_texto_opcional(geo.get("state")),
            pais=_texto_opcional(geo.get("country")),
            camera=camera,
            duplicata_id=str(item["duplicateId"]) if isinstance(item.get("duplicateId"), str) else None,
            checksum=str(item.get("checksum") or ""),
            pessoas=tuple(pessoas_ids),
        )


def _texto_opcional(valor: object) -> str | None:
    return valor if isinstance(valor, str) and valor else None
