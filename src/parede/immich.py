from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

import httpx

from .tipos import Conta, Foto, Pessoa, Rosto


class ErroImmich(RuntimeError):
    """Erro na chamada da API do Immich (sem vazar a chave)."""


class Immich:
    """Cliente da API oficial do Immich 4.0.1."""

    _TAMANHO_PAGINA = 1000
    _TAMANHO_LOTE = 500
    _TIMEOUT_SEGUNDOS = 60.0

    def __init__(self, conta: Conta, transporte: httpx.BaseTransport | None = None) -> None:
        self._conta = conta
        self._cliente = httpx.Client(
            base_url=str(conta.url).rstrip("/") + "/api",
            headers={"x-api-key": conta.chave},
            transport=transporte,
            timeout=self._TIMEOUT_SEGUNDOS,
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
        dados = cast("dict[str, object]", resposta.json())
        id_usuario = dados.get("id")
        if not isinstance(id_usuario, str):
            raise ErroImmich("Resposta inesperada de /users/me")
        return id_usuario

    def minhas_permissoes(self) -> set[str]:
        """Devolve o conjunto de permissões da chave atual via GET /api-keys/me."""
        resposta = self._cliente.get("/api-keys/me")
        self._verificar(resposta)
        dados = cast("dict[str, object]", resposta.json())
        permissoes = dados.get("permissions")
        if not isinstance(permissoes, list):
            return set()
        return {p for p in permissoes if isinstance(p, str)}

    def _pagina_post(
        self, caminho: str, corpo: dict[str, object]
    ) -> Iterator[dict[str, object]]:
        """Itera os itens de `assets.items`, paginando com `page` até `nextPage` ser nulo."""
        proxima_pagina: str | None = None
        while True:
            if proxima_pagina is not None:
                corpo["page"] = int(proxima_pagina)
            resposta = self._cliente.post(caminho, json=corpo)
            self._verificar(resposta)
            pagina = cast("dict[str, object]", resposta.json())
            assets = pagina.get("assets")
            assets = assets if isinstance(assets, dict) else {}
            itens = assets.get("items")
            if isinstance(itens, list):
                for item in itens:
                    if isinstance(item, dict):
                        yield item
            proximo = assets.get("nextPage")
            proxima_pagina = proximo if isinstance(proximo, str) else None
            if proxima_pagina is None:
                return

    def fotos(self) -> Iterator[Foto]:
        dono = self.meu_id()
        corpo: dict[str, object] = {
            "type": "IMAGE",
            "withExif": True,
            "withPeople": True,
            "size": self._TAMANHO_PAGINA,
        }
        for item in self._pagina_post("/search/metadata", corpo):
            if item.get("ownerId") != dono:
                continue
            if item.get("isTrashed") is True:
                continue
            if item.get("isOffline") is True:
                continue
            yield self._monta_foto(item)

    def pessoas(self) -> list[Pessoa]:
        lista: list[Pessoa] = []
        pagina_num = 1
        while True:
            params: dict[str, str] = {
                "page": str(pagina_num),
                "size": str(self._TAMANHO_PAGINA),
            }
            resposta = self._cliente.get("/people", params=params)
            self._verificar(resposta)
            dados = cast("dict[str, object]", resposta.json())
            itens = dados.get("people")
            itens = itens if isinstance(itens, list) else []
            for item in itens:
                if not isinstance(item, dict):
                    continue
                if item.get("isHidden") is True:
                    continue
                nome = item.get("name")
                if not isinstance(nome, str) or not nome.strip():
                    continue
                nascimento: date | None = None
                bruto_nascimento = item.get("birthDate")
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
            proxima = dados.get("hasNextPage")
            if proxima is not True:
                break
            pagina_num += 1
        return lista

    def rostos(self, foto_id: str) -> list[Rosto]:
        resposta = self._cliente.get("/faces", params={"id": foto_id})
        self._verificar(resposta)
        dados = resposta.json()
        itens = dados if isinstance(dados, list) else []
        saida: list[Rosto] = []
        for item in itens:
            if not isinstance(item, dict):
                continue
            largura = item.get("imageWidth")
            altura = item.get("imageHeight")
            if isinstance(largura, int | float) and isinstance(altura, int | float):
                total_x = float(largura)
                total_y = float(altura)
                if total_x == 0 or total_y == 0:
                    total_x, total_y = 1.0, 1.0
            else:
                total_x, total_y = 1.0, 1.0
            saida.append(
                Rosto(
                    x1=self._fracao(item.get("boundingBoxX1"), total_x),
                    y1=self._fracao(item.get("boundingBoxY1"), total_y),
                    x2=self._fracao(item.get("boundingBoxX2"), total_x),
                    y2=self._fracao(item.get("boundingBoxY2"), total_y),
                )
            )
        return saida

    @staticmethod
    def _fracao(valor: object, total: float) -> float:
        if not isinstance(valor, int | float):
            return 0.0
        try:
            resultado = float(valor) / total
        except (TypeError, ValueError):
            return 0.0
        return min(1.0, max(0.0, resultado))

    def buscar(self, texto: str, de: datetime, ate: datetime) -> list[str]:
        corpo: dict[str, object] = {
            "query": texto,
            "type": "IMAGE",
            "takenAfter": self._com_z(de),
            "takenBefore": self._com_z(ate),
            "size": self._TAMANHO_PAGINA,
        }
        encontrados: list[str] = []
        for item in self._pagina_post("/search/smart", corpo):
            valor = item.get("id")
            if isinstance(valor, str):
                encontrados.append(valor)
        return encontrados

    def _com_z(self, momento: datetime) -> str:
        if momento.tzinfo is None:
            return momento.isoformat() + "Z"
        return momento.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def previa(self, foto_id: str) -> bytes:
        resposta = self._cliente.get(
            f"/assets/{foto_id}/thumbnail", params={"size": "preview"}
        )
        self._verificar(resposta)
        return resposta.content

    def baixar_original(self, foto_id: str, destino: Path) -> None:
        with self._cliente.stream("GET", f"/assets/{foto_id}/original") as resposta:
            self._verificar(resposta)
            destino_pai = destino.parent
            if str(destino_pai):
                destino_pai.mkdir(parents=True, exist_ok=True)
            temporario = destino.with_name(destino.name + ".tmp")
            try:
                with temporario.open("wb") as arquivo:
                    for bloco in resposta.iter_bytes():
                        arquivo.write(bloco)
            except BaseException:
                temporario.unlink(missing_ok=True)
                raise
        temporario.replace(destino)

    def achar_album(self, nome: str) -> str | None:
        resposta = self._cliente.get(
            "/albums", params={"name": nome, "isOwned": "true"}
        )
        self._verificar(resposta)
        dados = resposta.json()
        itens = dados if isinstance(dados, list) else []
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
        corpo: dict[str, object] = {"albumIds": [album_id], "size": self._TAMANHO_PAGINA}
        encontrados: set[str] = set()
        for item in self._pagina_post("/search/metadata", corpo):
            valor = item.get("id")
            if isinstance(valor, str):
                encontrados.add(valor)
        return encontrados

    def adicionar_ao_album(self, album_id: str, ids: list[str]) -> None:
        for inicial in range(0, len(ids), self._TAMANHO_LOTE):
            lote = ids[inicial : inicial + self._TAMANHO_LOTE]
            resposta = self._cliente.put(
                f"/albums/{album_id}/assets", json={"ids": lote}
            )
            self._verificar(resposta)
            dados = resposta.json()
            itens = dados if isinstance(dados, list) else []
            for item in itens:
                if not isinstance(item, dict):
                    continue
                if item.get("success") is True:
                    continue
                if item.get("error") == "duplicate":
                    continue
                raise ErroImmich(f"Falha ao adicionar ao álbum {album_id}")

    def _hora_local(self, texto: str) -> datetime | None:
        try:
            dt = datetime.fromisoformat(texto)
        except ValueError:
            return None
        return dt.replace(tzinfo=None)

    def _monta_foto(self, item: dict[str, object]) -> Foto:
        exif = item.get("exifInfo")
        exif = exif if isinstance(exif, dict) else {}
        make = exif.get("make")
        model = exif.get("model")
        time_zone = exif.get("timeZone")
        local = item.get("localDateTime")
        quando: datetime | None = None
        if isinstance(local, str) and (make or model or time_zone):
            quando = self._hora_local(local)

        latitude = exif.get("latitude")
        longitude = exif.get("longitude")
        cidade = exif.get("city")
        estado = exif.get("state")
        pais = exif.get("country")

        camera: str | None = None
        partes = [
            str(make) if isinstance(make, str) else "",
            str(model) if isinstance(model, str) else "",
        ]
        texto = " ".join(partes).strip()
        if texto:
            camera = texto

        largura = item.get("width")
        altura = item.get("height")
        nome_arquivo = item.get("originalFileName")
        if not isinstance(nome_arquivo, str) or not nome_arquivo:
            nome_arquivo = "sem-nome"
        favorita = item.get("isFavorite")
        duplicata_id = item.get("duplicateId")
        checksum = item.get("checksum")
        if not isinstance(checksum, str):
            checksum = ""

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
            favorita=bool(favorita),
            lat=float(latitude) if isinstance(latitude, int | float) else None,
            lon=float(longitude) if isinstance(longitude, int | float) else None,
            cidade=_texto_opcional(cidade),
            estado=_texto_opcional(estado),
            pais=_texto_opcional(pais),
            camera=camera,
            duplicata_id=duplicata_id if isinstance(duplicata_id, str) else None,
            checksum=checksum,
            pessoas=tuple(pessoas_ids),
        )


def _texto_opcional(valor: object) -> str | None:
    return valor if isinstance(valor, str) and valor else None
