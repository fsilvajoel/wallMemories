"""O caminho que o navegador faz: abrir a página inicia o preparo e a consulta chega a pronto."""

import time
from pathlib import Path

from test_portal import _cliente_portal, _handler_preparo


def test_abrir_a_pagina_inicia_o_preparo_e_status_chega_a_pronto(tmp_path: Path) -> None:
    with _cliente_portal(tmp_path, _handler_preparo()) as cliente:
        cliente.post("/joel/chave", json={"chave": "chave-sintetica"}, headers={"X-Parede": "1"})
        assert cliente.get("/joel/").status_code == 200  # sem POST em /preparo/iniciar

        fase = ""
        for _ in range(100):
            resposta = cliente.get("/joel/preparo/status", follow_redirects=False)
            assert resposta.status_code == 200
            fase = resposta.json()["fase"]
            if fase == "pronto":
                break
            time.sleep(0.05)
        assert fase == "pronto"

        # Continua respondendo depois de pronto: a tela pode consultar mais de uma vez.
        resposta = cliente.get("/joel/preparo/status", follow_redirects=False)
        assert resposta.status_code == 200 and resposta.json()["fase"] == "pronto"
