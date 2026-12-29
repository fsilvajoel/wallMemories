from __future__ import annotations

import os
from pathlib import Path

import httpx

PERMISSOES: tuple[str, ...] = (
    "user.read",
    "asset.read",
    "asset.view",
    "asset.download",
    "person.read",
    "face.read",
    "album.read",
    "album.create",
    "albumAsset.create",
)


class ErroChave(ValueError):
    """Erro na validação ou armazenamento da chave do Immich (sem vazar a chave)."""


def carregar_chave(pasta: Path) -> str | None:
    """Lê a chave armazenada em pasta/chave, ou None se não existir."""
    caminho = pasta / "chave"
    if not caminho.is_file():
        return None
    return caminho.read_text(encoding="utf-8").strip()


def salvar_chave(pasta: Path, chave: str) -> None:
    """Grava a chave em pasta/chave com permissão 0600, via temp + renomeação."""
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / "chave"
    temporario = caminho.with_name(caminho.name + ".tmp")
    try:
        fd = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            arquivo.write(chave)
        temporario.replace(caminho)
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise


def validar_chave(
    url: str,
    chave: str,
    donos_existentes: set[str],
    transporte: httpx.BaseTransport | None = None,
) -> str:
    """Valida a chave contra o Immich e devolve o id do usuário.

    Recusa com ErroChave (sem nunca incluir a chave na mensagem) quando:
    - a chave está vazia;
    - contém espaço ou quebra de linha no meio;
    - o Immich responde 401;
    - falta alguma permissão necessária;
    - a chave tem permissão "all" ou alguma permissão terminada em ".delete";
    - o usuário já é dono de outra conta.
    """
    chave = chave.strip()
    if not chave:
        raise ErroChave("chave vazia")
    if " " in chave or "\n" in chave or "\r" in chave:
        raise ErroChave("chave com espaço ou quebra de linha no meio")

    base = url.rstrip("/") + "/api"
    with httpx.Client(
        base_url=base, headers={"x-api-key": chave}, transport=transporte
    ) as cliente:
        resposta = cliente.get("/api-keys/me")
        if resposta.status_code == 401:
            raise ErroChave("chave inválida: o Immich respondeu 401")
        if resposta.status_code >= 400:
            raise ErroChave(f"Erro {resposta.status_code} na API do Immich")
        dados = resposta.json()
        if not isinstance(dados, dict):
            raise ErroChave("Resposta inesperada de /api-keys/me")
        permissoes = dados.get("permissions")
        if not isinstance(permissoes, list):
            raise ErroChave("Resposta inesperada de /api-keys/me")
        if "all" in permissoes:
            raise ErroChave("chave com permissão 'all' não é permitida")
        deletes = [p for p in permissoes if isinstance(p, str) and p.endswith(".delete")]
        if deletes:
            raise ErroChave(f"permissão '{deletes[0]}' não é permitida")
        faltando = [p for p in PERMISSOES if p not in permissoes]
        if faltando:
            raise ErroChave(f"permissões ausentes: {', '.join(faltando)}")

        resposta_usuario = cliente.get("/users/me")
        if resposta_usuario.status_code == 401:
            raise ErroChave("chave inválida: o Immich respondeu 401")
        if resposta_usuario.status_code >= 400:
            raise ErroChave(f"Erro {resposta_usuario.status_code} na API do Immich")
        dados_usuario = resposta_usuario.json()
        if not isinstance(dados_usuario, dict):
            raise ErroChave("Resposta inesperada de /users/me")
        id_usuario = dados_usuario.get("id")
        if not isinstance(id_usuario, str):
            raise ErroChave("Resposta inesperada de /users/me")
        if id_usuario in donos_existentes:
            raise ErroChave(
                "essa chave é de outra conta; entre no Immich com o seu próprio login"
            )
        return id_usuario
