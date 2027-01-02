"""O que o navegador pede depois do preparo: links com o prefixo da conta e nova tentativa."""

import re
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from test_portal import _cliente_portal, _foto, _handler_preparo, _revisao

from parede.banco import Banco
from parede.portal import ContaPortal, criar_portal


def test_links_e_imagens_da_revisao_levam_o_prefixo_da_conta(tmp_path: Path) -> None:
    banco = Banco(tmp_path / "joel" / "parede.db")
    banco.salvar_fotos([_foto("f1"), _foto("f2"), _foto("r1")])
    banco.salvar_revisao(_revisao("m1"))
    conta = ContaPortal(slug="joel", nome="Um", pasta=tmp_path / "joel", chave_env="chave-sintetica")
    cliente = TestClient(criar_portal([conta], "http://immich.local:2283", _handler_preparo()))

    for pagina in ("/joel/", "/joel/momento/m1"):
        resposta = cliente.get(pagina)
        assert resposta.status_code == 200
        enderecos = re.findall(r'(?:href|src)="([^"]+)"', resposta.text)
        internos = [e.removeprefix("http://testserver") for e in enderecos]
        errados = [e for e in internos if e != "/" and not e.startswith(("/joel/", "/fontes/", "/static/"))]
        assert errados == [], pagina
        assert any(e.startswith("/joel/") for e in internos)


def test_tentar_de_novo_depois_de_erro(tmp_path: Path) -> None:
    normal = _handler_preparo()
    falhar = {"agora": True}

    def handler(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/api/search/metadata" and falhar["agora"]:
            return httpx.Response(500)
        return normal.handle_request(pedido)

    def esperar(cliente: TestClient, alvo: str) -> str:
        fase = ""
        for _ in range(100):
            fase = str(cliente.get("/joel/preparo/status").json()["fase"])
            if fase == alvo:
                break
            time.sleep(0.05)
        return fase

    cabecalho = {"X-Parede": "1"}
    with _cliente_portal(tmp_path, httpx.MockTransport(handler)) as cliente:
        cliente.post("/joel/chave", json={"chave": "chave-sintetica"}, headers=cabecalho)
        cliente.get("/joel/")
        assert esperar(cliente, "erro") == "erro"
        falhar["agora"] = False
        cliente.get("/joel/")  # recarregar a página não repete sozinho
        assert cliente.get("/joel/preparo/status").json()["fase"] == "erro"
        assert cliente.post("/joel/preparo/iniciar", headers=cabecalho).status_code == 200
        assert esperar(cliente, "pronto") == "pronto"
