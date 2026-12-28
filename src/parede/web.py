from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .revisao import (
    CorteXYL,
    Estado,
    Imagens,
    Repositorio,
    Revisao,
    ajustar_corte,
    editar_legenda,
    editar_titulo,
    incluir,
    mudar_estado,
    tirar,
    trocar,
)

_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(_DIR / "templates"))


def criar_app(repo: Repositorio, imagens: Imagens) -> FastAPI:
    app = FastAPI()

    app.mount("/static", StaticFiles(directory=str(_DIR / "static")), name="static")
    app.mount("/fontes", StaticFiles(directory=str(_DIR / "fontes")), name="fontes")

    @app.middleware("http")
    async def exigir_cabecalho(
        request: Request, chamar: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method == "POST" and request.headers.get("X-Parede") != "1":
            return JSONResponse(
                {"erro": "cabecalho X-Parede obrigatorio"}, status_code=403
            )
        return await chamar(request)

    @app.exception_handler(ValueError)
    @app.exception_handler(TypeError)
    async def tratar_erro_valor(request: Request, exc: ValueError | TypeError) -> JSONResponse:
        return JSONResponse({"erro": str(exc)}, status_code=400)

    @app.get("/")
    async def listar(request: Request) -> HTMLResponse:
        filtro = request.query_params.get("estado")
        revisoes = list(repo.revisoes())
        contagens: dict[str, int] = {estado.value: 0 for estado in Estado}
        for revisao in revisoes:
            contagens[revisao.estado.value] += 1
        if filtro is not None and filtro in contagens:
            revisoes = [revisao for revisao in revisoes if revisao.estado.value == filtro]
        else:
            filtro = None
        itens: list[dict[str, object]] = []
        for revisao in revisoes:
            capa = repo.foto(revisao.escolhidas[0]) if revisao.escolhidas else None
            itens.append(
                {"revisao": revisao, "capa": capa, "sem_local": bool(revisao.sem_local)}
            )
        return templates.TemplateResponse(
            request=request,
            name="lista.html",
            context={"itens": itens, "filtro": filtro, "contagens": contagens},
        )

    @app.get("/momento/{momento_id}")
    async def ver_momento(request: Request, momento_id: str) -> Response:
        revisao = repo.revisao(momento_id)
        if revisao is None:
            return JSONResponse(
                {"erro": "momento nao encontrado"}, status_code=404
            )
        ids = list(revisao.escolhidas)
        for foto_id in revisao.reservas:
            if foto_id not in ids:
                ids.append(foto_id)
        fotos: dict[str, object] = {}
        avisos: dict[str, bool] = {}
        for foto_id in ids:
            foto = repo.foto(foto_id)
            if foto is not None:
                fotos[foto_id] = foto
            corte = revisao.cortes.get(foto_id)
            avisos[foto_id] = (
                foto is not None
                and corte is not None
                and corte[2] * min(foto.largura, foto.altura) < 933
            )
        versoes = {foto_id: _versao_polaroid(revisao, foto_id) for foto_id in ids}
        todos = list(repo.revisoes())
        proximo: str | None = None
        for indice, item in enumerate(todos):
            if item.id == momento_id and indice + 1 < len(todos):
                proximo = todos[indice + 1].id
        return templates.TemplateResponse(
            request=request,
            name="momento.html",
            context={
                "revisao": revisao,
                "fotos": fotos,
                "versoes": versoes,
                "avisos": avisos,
                "proximo": proximo,
            },
        )

    @app.get("/foto/{foto_id}")
    async def ver_foto(foto_id: str) -> Response:
        if not _em_alguma_revisao(repo, foto_id):
            return JSONResponse(
                {"erro": "foto fora das revisoes"}, status_code=404
            )
        dados = imagens.previa(foto_id)
        return Response(
            content=dados,
            media_type="image/jpeg",
            headers={"Cache-Control": "private"},
        )

    @app.get("/polaroid/{momento_id}/{foto_id}")
    async def ver_polaroid(momento_id: str, foto_id: str) -> Response:
        revisao = repo.revisao(momento_id)
        if revisao is None or not _foto_da_revisao(revisao, foto_id):
            return JSONResponse(
                {"erro": "polaroid indisponivel"}, status_code=404
            )
        corte = revisao.cortes.get(foto_id, (0.0, 0.0, 1.0))
        legenda = revisao.legendas.get(foto_id, "")
        dados = imagens.polaroid(foto_id, corte, legenda)
        return Response(
            content=dados,
            media_type="image/jpeg",
            headers={"Cache-Control": "private"},
        )

    @app.post("/momento/{momento_id}/{acao}")
    async def momento_acao(
        request: Request, momento_id: str, acao: str
    ) -> JSONResponse:
        revisao = repo.revisao(momento_id)
        if revisao is None:
            return JSONResponse(
                {"erro": "momento nao encontrado"}, status_code=404
            )
        body: dict[str, object] = await request.json()
        if acao == "estado":
            revisao = mudar_estado(revisao, _estado(body))
        elif acao == "titulo":
            revisao = editar_titulo(revisao, _texto(body, "titulo"))
        elif acao == "trocar":
            revisao = trocar(revisao, _texto(body, "sai"), _texto(body, "entra"))
        elif acao == "tirar":
            revisao = tirar(revisao, _texto(body, "foto_id"))
        elif acao == "incluir":
            revisao = incluir(revisao, _texto(body, "foto_id"))
        elif acao == "legenda":
            revisao = editar_legenda(
                revisao, _texto(body, "foto_id"), _texto(body, "texto")
            )
        elif acao == "corte":
            revisao = ajustar_corte(revisao, _texto(body, "foto_id"), _corte(body))
        else:
            raise ValueError(f"acao desconhecida: {acao!r}")
        repo.salvar_revisao(revisao)
        return JSONResponse(_revisao_para_json(revisao))

    return app


def _em_alguma_revisao(repo: Repositorio, foto_id: str) -> bool:
    return any(
        foto_id in revisao.escolhidas or foto_id in revisao.reservas
        for revisao in repo.revisoes()
    )


def _foto_da_revisao(revisao: Revisao, foto_id: str) -> bool:
    return foto_id in revisao.escolhidas or foto_id in revisao.reservas


def _versao_polaroid(revisao: Revisao, foto_id: str) -> str:
    texto = revisao.legendas.get(foto_id, "")
    x, y, lado = revisao.cortes.get(foto_id, (0.0, 0.0, 1.0))
    return hashlib.sha1(f"{texto}|{x}|{y}|{lado}".encode()).hexdigest()[:8]


def _revisao_para_json(revisao: Revisao) -> dict[str, object]:
    versoes: dict[str, str] = {}
    for foto_id in (*revisao.escolhidas, *revisao.reservas):
        versoes[foto_id] = _versao_polaroid(revisao, foto_id)
    return {
        "id": revisao.id,
        "titulo": revisao.titulo,
        "inicio": revisao.inicio.isoformat(),
        "fim": revisao.fim.isoformat(),
        "motivos": list(revisao.motivos),
        "nota": revisao.nota,
        "total_fotos": revisao.total_fotos,
        "estado": revisao.estado.value,
        "editado": revisao.editado,
        "escolhidas": list(revisao.escolhidas),
        "reservas": list(revisao.reservas),
        "legendas": dict(revisao.legendas),
        "cortes": {foto_id: list(corte) for foto_id, corte in revisao.cortes.items()},
        "sem_local": list(revisao.sem_local),
        "repetido_em": revisao.repetido_em,
        "versoes": versoes,
    }


def _texto(body: dict[str, object], chave: str) -> str:
    valor = body.get(chave)
    if not isinstance(valor, str):
        raise TypeError(f"campo obrigatorio ausente ou de tipo invalido: {chave}")
    return valor


def _estado(body: dict[str, object]) -> Estado:
    try:
        return Estado(_texto(body, "estado"))
    except ValueError as exc:
        raise ValueError(f"estado invalido: {exc}") from exc


def _numero(valor: object, nome: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise TypeError(f"{nome} deve ser um numero")
    return float(valor)


def _corte(body: dict[str, object]) -> CorteXYL:
    bruto = body.get("corte")
    if not isinstance(bruto, list) or len(bruto) != 3:
        raise ValueError("corte invalido: esperado [x, y, lado]")
    return (_numero(bruto[0], "x"), _numero(bruto[1], "y"), _numero(bruto[2], "lado"))
