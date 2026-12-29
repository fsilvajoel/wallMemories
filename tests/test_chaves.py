from pathlib import Path

import httpx
import pytest

from parede.chaves import (
    PERMISSOES,
    ErroChave,
    carregar_chave,
    salvar_chave,
    validar_chave,
)


def test_permissoes_tem_nove_itens_esperados() -> None:
    assert PERMISSOES == (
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


def test_erro_chave_eh_valueerror() -> None:
    assert issubclass(ErroChave, ValueError)


def test_carregar_chave_arquivo_ausente_devolve_none(tmp_path: Path) -> None:
    assert carregar_chave(tmp_path) is None


def test_carregar_chave_arquivo_presente_devolve_conteudo(tmp_path: Path) -> None:
    (tmp_path / "chave").write_text("minha-chave-secreta-sintetica", encoding="utf-8")
    assert carregar_chave(tmp_path) == "minha-chave-secreta-sintetica"


def test_carregar_chave_remove_espacos_pontas(tmp_path: Path) -> None:
    (tmp_path / "chave").write_text("  chave-com-espacos  \n", encoding="utf-8")
    assert carregar_chave(tmp_path) == "chave-com-espacos"


def test_salvar_chave_grava_com_permissao_0600(tmp_path: Path) -> None:
    salvar_chave(tmp_path, "chave-sintetica-para-teste")
    caminho = tmp_path / "chave"
    assert caminho.read_text(encoding="utf-8") == "chave-sintetica-para-teste"
    modo = caminho.stat().st_mode & 0o777
    assert modo == 0o600


def test_salvar_chave_cria_pasta(tmp_path: Path) -> None:
    pasta = tmp_path / "sub" / "diretorio"
    salvar_chave(pasta, "chave-sintetica")
    assert (pasta / "chave").read_text(encoding="utf-8") == "chave-sintetica"


def test_salvar_chave_nao_deixa_temporario(tmp_path: Path) -> None:
    salvar_chave(tmp_path, "chave-sintetica")
    assert list(tmp_path.glob("*.tmp")) == []


def _cliente_validar(
    transporte: httpx.MockTransport,
) -> httpx.Client:
    return httpx.Client(transport=transporte)


def test_validar_chave_devolve_id_do_usuario() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            assert request.headers.get("x-api-key") == "chave-sintetica-valida"
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "name": "Parede",
                    "permissions": list(PERMISSOES),
                },
            )
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "u1", "name": "Teste"})
        return httpx.Response(404)

    assert (
        validar_chave(
            "http://immich.local:2283",
            "chave-sintetica-valida",
            set(),
            transporte=httpx.MockTransport(handler),
        )
        == "u1"
    )


def test_validar_chave_remove_espacos_pontas() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            assert request.headers.get("x-api-key") == "chave-limpa"
            return httpx.Response(
                200,
                json={"id": "k1", "name": "Parede", "permissions": list(PERMISSOES)},
            )
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "u1", "name": "Teste"})
        return httpx.Response(404)

    assert (
        validar_chave(
            "http://immich.local:2283",
            "  chave-limpa  \n",
            set(),
            transporte=httpx.MockTransport(handler),
        )
        == "u1"
    )


def test_validar_chave_chave_vazia() -> None:
    with pytest.raises(ErroChave) as exc:
        validar_chave("http://immich.local:2283", "   ", set())
    assert "chave vazia" in str(exc.value)
    assert "   " not in str(exc.value)


def test_validar_chave_com_espaco_no_meio() -> None:
    with pytest.raises(ErroChave) as exc:
        validar_chave("http://immich.local:2283", "abc def", set())
    assert "chave com espaço ou quebra de linha no meio" in str(exc.value)
    assert "abc def" not in str(exc.value)


def test_validar_chave_com_quebra_de_linha_no_meio() -> None:
    with pytest.raises(ErroChave) as exc:
        validar_chave("http://immich.local:2283", "abc\ndef", set())
    assert "chave com espaço ou quebra de linha no meio" in str(exc.value)
    assert "abc\ndef" not in str(exc.value)


def test_validar_chave_401() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "chave-invalida",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    assert "401" in str(exc.value)
    assert "chave-invalida" not in str(exc.value)


def test_validar_chave_permissao_all() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={"id": "k1", "name": "Parede", "permissions": ["all"]},
            )
        return httpx.Response(404)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "chave-com-all",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    assert "all" in str(exc.value)
    assert "chave-com-all" not in str(exc.value)


def test_validar_chave_permissao_delete() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "name": "Parede",
                    "permissions": list(PERMISSOES) + ["asset.delete"],
                },
            )
        return httpx.Response(404)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "chave-com-delete",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    mensagem = str(exc.value)
    assert "asset.delete" in mensagem
    assert "chave-com-delete" not in mensagem


def test_validar_chave_falta_permissao_lista_as_que_faltam() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={
                    "id": "k1",
                    "name": "Parede",
                    "permissions": ["user.read", "asset.read"],
                },
            )
        return httpx.Response(404)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "chave-sem-permissoes",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    mensagem = str(exc.value)
    assert "asset.view" in mensagem
    assert "chave-sem-permissoes" not in mensagem


def test_validar_chave_usuario_em_donos_existentes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={"id": "k1", "name": "Parede", "permissions": list(PERMISSOES)},
            )
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": "usuario-joel", "name": "Joel"})
        return httpx.Response(404)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "chave-de-outra-conta",
            {"usuario-joel"},
            transporte=httpx.MockTransport(handler),
        )
    assert (
        str(exc.value)
        == "essa chave é de outra conta; entre no Immich com o seu próprio login"
    )
    assert "chave-de-outra-conta" not in str(exc.value)


def test_validar_chave_mensagem_nao_contem_a_chave() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(401)
        return httpx.Response(404)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "minha-chave-super-secreta-sintetica",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    assert "minha-chave-super-secreta-sintetica" not in str(exc.value)


def test_validar_chave_erro_400() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(ErroChave) as exc:
        validar_chave(
            "http://immich.local:2283",
            "qualquer-chave",
            set(),
            transporte=httpx.MockTransport(handler),
        )
    assert "500" in str(exc.value)
