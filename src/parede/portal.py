from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analise import ImagensImmich
from .banco import Banco
from .chaves import ErroChave, carregar_chave, salvar_chave, validar_chave
from .cruzamento import cruzar, fotos_em_comum
from .preparo import Fase, Preparo, pronto, tarefa_de_preparo
from .tipos import Conta, DataEspecial
from .web import criar_app

_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(_DIR / "templates"))


@dataclass(frozen=True)
class ContaPortal:
    slug: str
    nome: str
    pasta: Path
    chave_env: str


def criar_portal(
    contas: list[ContaPortal],
    immich_url: str,
    transporte: httpx.BaseTransport | None = None,
) -> FastAPI:
    app = FastAPI()

    # Monta estáticos na raiz
    app.mount("/static", StaticFiles(directory=str(_DIR / "static")), name="static")
    app.mount("/fontes", StaticFiles(directory=str(_DIR / "fontes")), name="fontes")

    # Estado por conta
    preparos: dict[str, Preparo] = {}
    chaves: dict[str, str] = {}
    id_usuarios: dict[str, str] = {}
    bancos: dict[str, Banco] = {}
    imagens_cache: dict[str, ImagensImmich] = {}
    comum_cache: dict[str, dict[str, str]] = {}
    estado_cruzou: dict[str, bool] = {"ja_cruzou": False}

    def _get_chave(conta: ContaPortal) -> str | None:
        """Retorna a chave da conta: chave_env ou arquivo."""
        if conta.chave_env:
            return conta.chave_env
        # Se já salvou via POST, usa a salva
        if conta.slug in chaves:
            return chaves[conta.slug]
        return carregar_chave(conta.pasta)

    def _conta_tem_chave(conta: ContaPortal) -> bool:
        return _get_chave(conta) is not None

    def _conta_pronta(conta: ContaPortal) -> bool:
        if not _conta_tem_chave(conta):
            return False
        banco_path = conta.pasta / "parede.db"
        tem_revisoes = banco_path.is_file()
        if tem_revisoes:
            try:
                banco = Banco(banco_path)
                tem_revisoes = len(list(banco.revisoes())) > 0
            except OSError:
                tem_revisoes = False
        return pronto(conta.pasta, tem_revisoes)

    def _situacao_texto(conta: ContaPortal) -> str:
        if not _conta_tem_chave(conta):
            return "sem chave"
        if _conta_pronta(conta):
            return "pronta"
        return "preparando"

    def _outros_ids(conta_slug: str) -> set[str]:
        return {id_usuarios[s] for s in id_usuarios if s != conta_slug}

    def _get_banco(conta: ContaPortal) -> Banco:
        if conta.slug not in bancos:
            bancos[conta.slug] = Banco(conta.pasta / "parede.db")
        return bancos[conta.slug]

    def _criar_app_conta(conta: ContaPortal) -> FastAPI:
        banco = _get_banco(conta)
        from .immich import Immich

        chave = _get_chave(conta)
        if chave is None:
            raise RuntimeError("conta sem chave")
        conta_obj = Conta(
            nome=conta.slug,
            url=immich_url,
            chave=chave,
            pasta=conta.pasta,
        )
        immich = Immich(conta_obj)
        imagens = ImagensImmich(immich, banco, conta_obj)

        # Nomes para exibição
        nomes_dict = {c.slug: c.nome for c in contas}

        def comum_fn() -> dict[str, str]:
            return comum_cache.get(conta.slug, {})

        return criar_app(banco, imagens, nomes=nomes_dict, comum=comum_fn)

    # Sub-apps por conta
    sub_apps: dict[str, FastAPI] = {}

    def _get_sub_app(conta: ContaPortal) -> FastAPI:
        if conta.slug not in sub_apps:
            sub_apps[conta.slug] = _criar_app_conta(conta)
        return sub_apps[conta.slug]

    @app.get("/")
    async def raiz(request: Request) -> HTMLResponse:
        itens = []
        for conta in contas:
            itens.append(
                {
                    "slug": conta.slug,
                    "nome": conta.nome,
                    "situacao": _situacao_texto(conta),
                }
            )
        return templates.TemplateResponse(
            request=request,
            name="escolha.html",
            context={"itens": itens},
        )

    @app.get("/{slug}")
    async def slug_sem_barra(slug: str) -> Response:
        return RedirectResponse(url=f"/{slug}/", status_code=307)

    @app.get("/{slug}/")
    async def conta_raiz(request: Request, slug: str) -> Response:
        conta = next((c for c in contas if c.slug == slug), None)
        if conta is None:
            return JSONResponse({"erro": "conta não encontrada"}, status_code=404)

        if not _conta_tem_chave(conta):
            # Mostra tela de chave
            return templates.TemplateResponse(
                request=request,
                name="chave.html",
                context={
                    "nome": conta.nome,
                    "base": f"/{slug}",
                    "immich_url": immich_url,
                },
            )

        if not _conta_pronta(conta):
            # Mostra tela de preparo
            if slug not in preparos:
                banco = _get_banco(conta)
                outros_bancos = {
                    c.slug: _get_banco(c)
                    for c in contas
                    if c.slug != slug and _conta_tem_chave(c)
                }
                datas: list[DataEspecial] = []  # datas são carregadas no preparo real
                from .immich import Immich

                chave = _get_chave(conta)
                if chave is None:
                    return JSONResponse({"erro": "conta sem chave"}, status_code=500)
                conta_obj = Conta(
                    nome=conta.slug,
                    url=immich_url,
                    chave=chave,
                    pasta=conta.pasta,
                )
                immich = Immich(conta_obj)
                tarefa = tarefa_de_preparo(immich, banco, datas, outros_bancos)
                preparos[slug] = Preparo(conta.pasta, tarefa)
            if preparos[slug].situacao().fase == Fase.PARADO:
                preparos[slug].iniciar()
            return templates.TemplateResponse(
                request=request,
                name="preparo.html",
                context={"nome": conta.nome, "base": f"/{slug}"},
            )

        # Conta pronta - delega para o sub-app com reescrita de caminho
        try:
            sub_app = _get_sub_app(conta)
            scope = dict(request.scope)
            scope["path"] = "/"
            scope["root_path"] = f"/{slug}"
            scope["router"] = sub_app.router
            return await sub_app(scope, request.receive, request._send)  # type: ignore
        except RuntimeError:
            # Se falhar ao criar/delegar para sub-app, mostra erro
            return JSONResponse(
                {"erro": "erro ao acessar conta pronta"}, status_code=500
            )

    @app.post("/{slug}/chave")
    async def salvar_chave_conta(request: Request, slug: str) -> Response:
        if request.headers.get("X-Parede") != "1":
            return JSONResponse(
                {"erro": "cabeçalho X-Parede obrigatório"}, status_code=403
            )

        conta = next((c for c in contas if c.slug == slug), None)
        if conta is None:
            return JSONResponse({"erro": "conta não encontrada"}, status_code=404)

        if _conta_tem_chave(conta):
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

        donos = _outros_ids(slug)
        try:
            id_usuario = validar_chave(immich_url, chave, donos, transporte)
        except ErroChave as exc:
            return JSONResponse({"erro": str(exc)}, status_code=400)
        except httpx.RequestError:
            return JSONResponse({"erro": "falha de rede ao validar chave"}, status_code=502)

        # Salva a chave
        salvar_chave(conta.pasta, chave)
        chaves[slug] = chave
        id_usuarios[slug] = id_usuario

        # Limpa cache de comum para esta conta
        comum_cache.pop(slug, None)

        return JSONResponse({"ok": True})

    @app.get("/{slug}/preparo/status")
    async def preparo_status(slug: str) -> Response:
        conta = next((c for c in contas if c.slug == slug), None)
        if conta is None:
            return JSONResponse({"erro": "conta não encontrada"}, status_code=404)

        if slug not in preparos:
            return JSONResponse(
                {"fase": "parado", "feitas": 0, "total": 0, "percentual": 0, "mensagem": "Parado"}
            )

        situacao = preparos[slug].situacao()
        if situacao.fase == Fase.PRONTO:
            # Chama cruzar com bancos existentes (uma vez na criação do portal)
            if not estado_cruzou["ja_cruzou"]:
                bancos_existentes = {
                    c.slug: _get_banco(c)
                    for c in contas
                    if _conta_tem_chave(c) and (c.pasta / "parede.db").is_file()
                }
                if len(bancos_existentes) >= 2:
                    cruzar(bancos_existentes)
                estado_cruzou["ja_cruzou"] = True

            # Atualiza comum_cache para esta conta
            bancos_para_comum = {
                c.slug: _get_banco(c)
                for c in contas
                if _conta_tem_chave(c) and (c.pasta / "parede.db").is_file()
            }
            if slug in bancos_para_comum:
                comum_cache[slug] = fotos_em_comum(bancos_para_comum, slug)

            # Invalida sub-app para ser recriado
            sub_apps.pop(slug, None)
            imagens_cache.pop(slug, None)

        return JSONResponse(
            {
                "fase": situacao.fase.value,
                "feitas": situacao.feitas,
                "total": situacao.total,
                "percentual": situacao.percentual,
                "mensagem": situacao.mensagem,
            }
        )

    @app.post("/{slug}/preparo/iniciar")
    async def preparo_iniciar(request: Request, slug: str) -> Response:
        if request.headers.get("X-Parede") != "1":
            return JSONResponse(
                {"erro": "cabeçalho X-Parede obrigatório"}, status_code=403
            )

        conta = next((c for c in contas if c.slug == slug), None)
        if conta is None:
            return JSONResponse({"erro": "conta não encontrada"}, status_code=404)

        if slug in preparos:
            preparos[slug].iniciar()
        return JSONResponse({"ok": True})

    @app.api_route(
        "/{slug}/{caminho:path}",
        methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
    )
    async def conta_caminho(request: Request, slug: str, caminho: str) -> Response:
        conta = next((c for c in contas if c.slug == slug), None)
        if conta is None:
            return JSONResponse({"erro": "conta não encontrada"}, status_code=404)
        if not _conta_pronta(conta):
            return RedirectResponse(url=f"/{slug}/", status_code=307)
        sub_app = _get_sub_app(conta)
        scope = dict(request.scope)
        scope["path"] = "/" + caminho
        scope["root_path"] = f"/{slug}"
        scope["router"] = sub_app.router
        return await sub_app(scope, request.receive, request._send)  # type: ignore

    # Middleware para redirecionar rotas de conta não pronta
    @app.middleware("http")
    async def redirecionar_se_nao_pronta(
        request: Request, chamar: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        for conta in contas:
            prefix = f"/{conta.slug}/"
            if path.startswith(prefix) and path != prefix and path != f"/{conta.slug}/preparo/status" and path != f"/{conta.slug}/preparo/iniciar" and path != f"/{conta.slug}/chave":
                if not _conta_pronta(conta):
                    return RedirectResponse(url=f"/{conta.slug}/", status_code=307)
                break
        return await chamar(request)

    return app
