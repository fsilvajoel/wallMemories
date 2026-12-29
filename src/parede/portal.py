from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analise import ImagensImmich
from .banco import Banco
from .chaves import ErroChave, carregar_chave, salvar_chave, validar_chave
from .config import carregar_datas
from .cruzamento import cruzar, fotos_em_comum
from .immich import ErroImmich, Immich
from .preparo import Fase, Preparo, pronto, tarefa_de_preparo
from .tipos import Conta
from .web import criar_app

_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(_DIR / "templates"))


@dataclass(frozen=True)
class ContaPortal:
    slug: str
    nome: str
    pasta: Path
    chave_env: str


class _EstadoConta:
    """Estado mutável compartilhado entre setup e revisão de uma conta."""

    def __init__(self, conta: ContaPortal) -> None:
        self.conta = conta
        self.preparo: Preparo | None = None
        self.banco: Banco | None = None
        self.id_usuario: str | None = None
        self.sub_app: FastAPI | None = None
        self.comum_cache: dict[str, str] = {}
        self.comum_calculado = False


class PaginaConta:
    """App ASGI por conta: alterna entre setup e revisão conforme o estado.

    É montada com app.mount("/" + slug, pagina) e não usa request._send
    nem rotas "/{slug}/..." no app principal. Repassa scope, receive, send
    ao app correto (setup ou revisão) conforme a chave e o estado de preparo.
    """

    def __init__(
        self,
        conta: ContaPortal,
        estado: _EstadoConta,
        immich_url: str,
        transporte: httpx.BaseTransport | None,
        contas: list[ContaPortal],
        estados: dict[str, _EstadoConta],
        nomes_dict: dict[str, str],
    ) -> None:
        self._conta = conta
        self._estado = estado
        self._immich_url = immich_url
        self._transporte = transporte
        self._contas = contas
        self._estados = estados
        self._nomes_dict = nomes_dict
        self._setup_app = self._criar_app_setup()

    def _tem_chave(self) -> str | None:
        """Retorna a chave efetiva: chave_env ou carregar_chave(pasta), consultada a cada pedido."""
        if self._conta.chave_env:
            return self._conta.chave_env
        return carregar_chave(self._conta.pasta)

    def _get_banco(self) -> Banco | None:
        if self._estado.banco is None:
            caminho = self._conta.pasta / "parede.db"
            if caminho.is_file():
                self._estado.banco = Banco(caminho)
        return self._estado.banco

    def _esta_pronta(self) -> bool:
        if self._tem_chave() is None:
            return False
        banco = self._get_banco()
        tem_revisoes = False
        if banco is not None:
            tem_revisoes = len(list(banco.revisoes())) > 0
        return pronto(self._conta.pasta, tem_revisoes)

    def _preparo_rodando(self) -> bool:
        p = self._estado.preparo
        if p is None:
            return False
        return p.situacao().fase not in (Fase.PARADO, Fase.PRONTO, Fase.ERRO)

    def _deve_usar_revisao(self) -> bool:
        """Concede revisão se: tem chave, está pronto e o preparo não está rodando."""
        if self._preparo_rodando():
            return False
        return self._esta_pronta()

    def _iniciar_preparo_se_parado(self, chave: str) -> None:
        """Cria o Preparo se ainda nao existe e inicia somente se a fase e parado."""
        if self._estado.preparo is None:
            banco = self._get_banco()
            if banco is None:
                caminho = self._conta.pasta / "parede.db"
                caminho.parent.mkdir(parents=True, exist_ok=True)
                self._estado.banco = Banco(caminho)
                banco = self._estado.banco

            outros: dict[str, Banco] = {}
            for outro in self._contas:
                if outro.slug == self._conta.slug:
                    continue
                bp = outro.pasta / "parede.db"
                if bp.is_file():
                    estado_outro = self._estados[outro.slug]
                    if estado_outro.banco is None:
                        estado_outro.banco = Banco(bp)
                    outros[outro.slug] = estado_outro.banco

            im = Immich(
                Conta(
                    nome=self._conta.slug,
                    url=self._immich_url,
                    chave=chave,
                    pasta=self._conta.pasta,
                ),
                transporte=self._transporte,
            )

            def tarefa_com_datas(
                avisar: Callable[[Fase, int, int], None],
            ) -> None:
                conta_obj = Conta(
                    nome=self._conta.slug,
                    url=self._immich_url,
                    chave=chave,
                    pasta=self._conta.pasta,
                )
                datas = carregar_datas(conta_obj)
                t = tarefa_de_preparo(im, banco, datas, outros)
                t(avisar)
                _após_preparo(self._contas, self._estados)

            self._estado.preparo = Preparo(self._conta.pasta, tarefa_com_datas)

        if self._estado.preparo.situacao().fase in (Fase.PARADO, Fase.ERRO):
            self._estado.preparo.iniciar()

    def _criar_app_setup(self) -> FastAPI:
        setup = FastAPI()

        @setup.get("/")
        async def setup_raiz(request: Request) -> Response:
            base = request.scope.get("root_path", "")
            chave = self._tem_chave()
            if chave is None:
                return templates.TemplateResponse(
                    request=request,
                    name="chave.html",
                    context={
                        "nome": self._conta.nome,
                        "base": base,
                        "immich_url": self._immich_url,
                    },
                )
            if self._esta_pronta():
                return RedirectResponse(url=base + "/", status_code=307)
            if self._estado.preparo is None or self._estado.preparo.situacao().fase == Fase.PARADO:
                self._iniciar_preparo_se_parado(chave)
            return templates.TemplateResponse(
                request=request,
                name="preparo.html",
                context={"nome": self._conta.nome, "base": base},
            )

        @setup.post("/chave")
        async def setup_chave(request: Request) -> Response:
            if request.headers.get("X-Parede") != "1":
                return JSONResponse(
                    {"erro": "cabeçalho X-Parede obrigatório"}, status_code=403
                )

            if self._tem_chave() is not None:
                return JSONResponse(
                    {"erro": "conta já tem chave"}, status_code=409
                )

            try:
                body = await request.json()
            except ValueError:
                return JSONResponse({"erro": "JSON inválido"}, status_code=400)

            chave = body.get("chave")
            if not isinstance(chave, str):
                return JSONResponse({"erro": "chave obrigatória"}, status_code=400)

            # donos_existentes: consultar meu_id() de TODAS as outras contas com chave,
            # inclusive as que vêm de chave_env ou de arquivo gravado antes.
            # Se uma consulta falhar, responde 502 e não salva.
            donos: set[str] = set()
            for outro in self._contas:
                if outro.slug == self._conta.slug:
                    continue
                outro_chave = outro.chave_env or carregar_chave(outro.pasta)
                if outro_chave is None:
                    # Conta sem chave; não conta como dono, mas continua o loop
                    continue
                try:
                    conta_obj = Conta(
                        nome=outro.slug,
                        url=self._immich_url,
                        chave=outro_chave,
                        pasta=outro.pasta,
                    )
                    immich_outro = Immich(conta_obj, transporte=self._transporte)
                    id_usuario = immich_outro.meu_id()
                    donos.add(id_usuario)
                except (ErroChave, httpx.RequestError, ErroImmich):
                    return JSONResponse(
                        {"erro": "falha ao consultar outras contas"}, status_code=502
                    )

            try:
                id_usuario = validar_chave(
                    self._immich_url, chave, donos, self._transporte
                )
            except ErroChave as exc:
                return JSONResponse({"erro": str(exc)}, status_code=400)
            except httpx.RequestError:
                return JSONResponse(
                    {"erro": "falha de rede ao validar chave"}, status_code=502
                )

            salvar_chave(self._conta.pasta, chave)
            self._estado.id_usuario = id_usuario
            self._estado.comum_cache = {}
            self._estado.comum_calculado = False
            self._estado.sub_app = None  # invalida sub-app para recriar com nova chave

            return JSONResponse({"ok": True})

        @setup.get("/preparo/status")
        async def setup_preparo_status() -> Response:
            if self._estado.preparo is None:
                return JSONResponse(
                    {
                        "fase": "parado",
                        "feitas": 0,
                        "total": 0,
                        "percentual": 0,
                        "mensagem": "Parado",
                    }
                )
            situacao = self._estado.preparo.situacao()
            return JSONResponse(
                {
                    "fase": situacao.fase.value,
                    "feitas": situacao.feitas,
                    "total": situacao.total,
                    "percentual": situacao.percentual,
                    "mensagem": situacao.mensagem,
                }
            )

        @setup.post("/preparo/iniciar")
        async def setup_preparo_iniciar(request: Request) -> Response:
            if request.headers.get("X-Parede") != "1":
                return JSONResponse(
                    {"erro": "cabeçalho X-Parede obrigatório"}, status_code=403
                )

            chave = self._tem_chave()
            if chave is None:
                return JSONResponse({"erro": "conta sem chave"}, status_code=400)

            self._iniciar_preparo_se_parado(chave)
            return JSONResponse({"ok": True})

        @setup.middleware("http")
        async def redirecionar_desconhecido(
            request: Request, chamar: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            resposta = await chamar(request)
            if resposta.status_code == 404:
                base = request.scope.get("root_path", "")
                return RedirectResponse(url=base + "/", status_code=307)
            return resposta

        return setup

    def _get_revisao_app(self) -> FastAPI:
        if self._estado.sub_app is None:
            chave = self._tem_chave()
            if chave is None:
                raise RuntimeError("conta sem chave")
            banco = self._get_banco()
            if banco is None:
                raise RuntimeError("banco não encontrado")
            conta_obj = Conta(
                nome=self._conta.slug,
                url=self._immich_url,
                chave=chave,
                pasta=self._conta.pasta,
            )
            im = Immich(conta_obj, transporte=self._transporte)
            imagens = ImagensImmich(im, banco, conta_obj)

            def comum_fn() -> dict[str, str]:
                """Calcula fotos_em_comum na primeira chamada e guarda por conta,
                assim a conta que já estava pronta também mostra o selo."""
                if not self._estado.comum_calculado:
                    bancos_existentes = _bancos_existentes(self._contas, self._estados)
                    if self._conta.slug in bancos_existentes:
                        self._estado.comum_cache = fotos_em_comum(
                            bancos_existentes, self._conta.slug
                        )
                    self._estado.comum_calculado = True
                return self._estado.comum_cache

            self._estado.sub_app = criar_app(
                banco, imagens, nomes=self._nomes_dict, comum=comum_fn
            )
        return self._estado.sub_app

    async def __call__(
        self,
        scope: MutableMapping[str, Any],
        receive: Callable[[], Awaitable[MutableMapping[str, Any]]],
        send: Callable[[MutableMapping[str, Any]], Awaitable[None]],
    ) -> None:
        scope = dict(scope)
        scope["app_root_path"] = scope.get("root_path", "")
        root_path = scope.get("root_path", "")
        caminho = scope["path"].removeprefix(root_path)
        # /preparo/status sempre e servido pelo app de setup, mesmo depois de pronto.
        if caminho == "/preparo/status" or not self._deve_usar_revisao():
            app = self._setup_app
        else:
            app = self._get_revisao_app()
        scope["router"] = app.router
        await app(scope, receive, send)


def _bancos_existentes(
    contas: list[ContaPortal], estados: dict[str, _EstadoConta]
) -> dict[str, Banco]:
    """Bancos de contas que já têm parede.db em disco, sem criar arquivo novo."""
    bancos: dict[str, Banco] = {}
    for c in contas:
        bp = c.pasta / "parede.db"
        if bp.is_file():
            estado = estados[c.slug]
            if estado.banco is None:
                estado.banco = Banco(bp)
            bancos[c.slug] = estado.banco
    return bancos


def _após_preparo(
    contas: list[ContaPortal], estados: dict[str, _EstadoConta]
) -> None:
    """Chamado ao final da tarefa de preparo: cruza bancos e limpa cache de comum."""
    bancos = _bancos_existentes(contas, estados)
    if len(bancos) >= 2:
        cruzar(bancos)
    for estado in estados.values():
        estado.comum_cache = {}
        estado.comum_calculado = False


def criar_portal(
    contas: list[ContaPortal],
    immich_url: str,
    transporte: httpx.BaseTransport | None = None,
) -> FastAPI:
    app = FastAPI()

    app.mount("/static", StaticFiles(directory=str(_DIR / "static")), name="static")
    app.mount("/fontes", StaticFiles(directory=str(_DIR / "fontes")), name="fontes")

    estados: dict[str, _EstadoConta] = {c.slug: _EstadoConta(c) for c in contas}
    nomes_dict = {c.slug: c.nome for c in contas}

    # cruzar uma vez em criar_portal quando há dois bancos
    bancos_iniciais = _bancos_existentes(contas, estados)
    if len(bancos_iniciais) >= 2:
        cruzar(bancos_iniciais)

    @app.get("/")
    async def raiz(request: Request) -> HTMLResponse:
        itens = []
        for conta in contas:
            chave = conta.chave_env or carregar_chave(conta.pasta)
            if chave is None:
                situacao = "sem chave"
            else:
                bp = conta.pasta / "parede.db"
                tem_revisoes = False
                if bp.is_file():
                    estado = estados[conta.slug]
                    banco = estado.banco
                    if banco is None:
                        banco = Banco(bp)
                        estado.banco = banco
                    tem_revisoes = len(list(banco.revisoes())) > 0
                if pronto(conta.pasta, tem_revisoes):
                    situacao = "pronta"
                else:
                    situacao = "preparando"
            itens.append({"slug": conta.slug, "nome": conta.nome, "situacao": situacao})
        return templates.TemplateResponse(
            request=request,
            name="escolha.html",
            context={"itens": itens},
        )

    @app.get("/{slug}")
    async def slug_sem_barra(slug: str) -> Response:
        return RedirectResponse(url=f"/{slug}/", status_code=307)

    for conta in contas:
        pagina = PaginaConta(
            conta,
            estados[conta.slug],
            immich_url,
            transporte,
            contas,
            estados,
            nomes_dict,
        )
        app.mount("/" + conta.slug, pagina)

    return app
