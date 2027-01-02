from __future__ import annotations

import threading
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from parede.analise import analisar
from parede.coleta import coletar
from parede.preparo import (
    Fase,
    Preparo,
    Situacao,
    _percentual,
    pronto,
    tarefa_de_preparo,
)
from parede.qualidade import Qualidade
from parede.tipos import Foto


def _foto(
    id: str,
    *,
    quando: datetime | None = None,
    favorita: bool = False,
) -> Foto:
    return Foto(
        id=id,
        nome_arquivo=f"{id}.jpg",
        quando=quando,
        largura=1000,
        altura=1000,
        favorita=favorita,
        lat=None,
        lon=None,
        cidade=None,
        estado=None,
        pais=None,
        camera=None,
        duplicata_id=None,
        checksum="soma",
        pessoas=("p1",),
    )


def _imagem_png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (8, 8), (120, 120, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


class ImagemFalsa:
    def __init__(self, fotos: list[Foto]) -> None:
        self._fotos = list(fotos)
        self.previas_pedidas: list[str] = []

    def fotos(self):
        return iter(list(self._fotos))

    def pessoas(self) -> list:
        return []

    def previa(self, foto_id: str) -> bytes:
        self.previas_pedidas.append(foto_id)
        return _imagem_png()

    def buscar(self, texto: str, de: datetime, ate: datetime) -> list[str]:
        return []

    def rostos(self, foto_id: str) -> list:
        return []


class BancoFalso:
    def __init__(self, fotos: list[Foto] | None = None) -> None:
        self._fotos = list(fotos or [])
        self._qualidades: dict[str, Qualidade] = {}
        self._revisoes: list = []
        self.salvas_fotos: list[list[Foto]] = []
        self.salvas_pessoas: list = []

    def salvar_fotos(self, fotos: list[Foto]) -> None:
        self.salvas_fotos.append(list(fotos))
        self._fotos = list(fotos)

    def salvar_pessoas(self, pessoas: list) -> None:
        self.salvas_pessoas.append(list(pessoas))
        self._pessoas = list(pessoas)

    def fotos(self) -> list[Foto]:
        return list(self._fotos)

    def pessoas(self) -> list:
        return list(getattr(self, "_pessoas", []))

    def qualidades(self) -> dict[str, Qualidade]:
        return dict(self._qualidades)

    def salvar_qualidade(self, foto_id: str, qualidade: Qualidade) -> None:
        self._qualidades[foto_id] = qualidade

    def revisoes(self) -> list:
        return list(self._revisoes)

    def excluir_revisao(self, id: str) -> None:
        self._revisoes = [r for r in self._revisoes if r.id != id]

    def salvar_revisao(self, revisao) -> None:
        self._revisoes.append(revisao)


# ---------- Fase e Situacao ----------


def test_fase_valores() -> None:
    assert Fase.PARADO == "parado"
    assert Fase.LENDO == "lendo"
    assert Fase.MEDINDO == "medindo"
    assert Fase.ESCOLHENDO == "escolhendo"
    assert Fase.PRONTO == "pronto"
    assert Fase.ERRO == "erro"


def test_situacao_campos() -> None:
    situacao = Situacao(Fase.LENDO, 3, 10, 3, "Lendo suas fotos")
    assert situacao.fase == Fase.LENDO
    assert situacao.feitas == 3
    assert situacao.total == 10
    assert situacao.percentual == 3
    assert situacao.mensagem == "Lendo suas fotos"
    with pytest.raises(AttributeError):
        situacao.fase = Fase.PRONTO  # type: ignore[misc]


# ---------- percentual ----------


def test_percentual_por_fase() -> None:
    assert _percentual(Fase.LENDO, 0, 0, 0) == 2  # total desconhecido
    assert _percentual(Fase.LENDO, 5, 10, 0) == 5
    assert _percentual(Fase.MEDINDO, 0, 100, 10) == 10
    assert _percentual(Fase.MEDINDO, 100, 100, 10) == 80
    assert _percentual(Fase.ESCOLHENDO, 0, 10, 80) == 80
    assert _percentual(Fase.ESCOLHENDO, 10, 10, 80) == 99
    assert _percentual(Fase.PRONTO, 0, 0, 99) == 100
    assert _percentual(Fase.ERRO, 0, 0, 80) == 80  # nunca diminui


# ---------- Preparo ----------


def _tarefa_progresso(avisar) -> None:
    avisar(Fase.LENDO, 2, 4)
    avisar(Fase.MEDINDO, 30, 100)
    avisar(Fase.ESCOLHENDO, 90, 100)


def _tarefa_erro(avisar) -> None:
    avisar(Fase.LENDO, 2, 4)
    raise RuntimeError("falha com /caminho/arquivo e chave-secreta")


def test_preparo_iniciar_roda_em_thread_e_chega_pronto(tmp_path: Path) -> None:
    preparo = Preparo(tmp_path, _tarefa_progresso)
    preparo.iniciar()
    preparo.aguardar(5)
    situacao = preparo.situacao()
    assert situacao.fase == Fase.PRONTO
    assert situacao.percentual == 100
    assert (tmp_path / "pronto").is_file()
    assert not (tmp_path / "preparando").is_file()


def test_preparo_erro_mantem_preparando_e_fase_erro(tmp_path: Path) -> None:
    preparo = Preparo(tmp_path, _tarefa_erro)
    preparo.iniciar()
    preparo.aguardar(5)
    situacao = preparo.situacao()
    assert situacao.fase == Fase.ERRO
    assert (tmp_path / "preparando").is_file()
    assert not (tmp_path / "pronto").is_file()
    assert len(situacao.mensagem) < 40
    assert "chave-secreta" not in situacao.mensagem
    assert "/caminho/arquivo" not in situacao.mensagem


def test_preparo_iniciar_duplicado_nao_cria_outra_thread(tmp_path: Path) -> None:
    evento = threading.Event()

    def tarefa(avisar) -> None:
        evento.wait(5)

    preparo = Preparo(tmp_path, tarefa)
    preparo.iniciar()
    primeiro = preparo._thread
    preparo.iniciar()
    segundo = preparo._thread
    assert primeiro is not None
    assert primeiro is segundo
    evento.set()
    preparo.aguardar(5)


def test_preparo_depois_de_erro_roda_de_novo(tmp_path: Path) -> None:
    estado: dict[str, int] = {"chamadas": 0}

    def tarefa(avisar) -> None:
        estado["chamadas"] += 1
        if estado["chamadas"] == 1:
            raise RuntimeError("falha")
        avisar(Fase.LENDO, 1, 1)

    preparo = Preparo(tmp_path, tarefa)
    preparo.iniciar()
    preparo.aguardar(5)
    assert preparo.situacao().fase == Fase.ERRO

    preparo.iniciar()
    preparo.aguardar(5)
    assert preparo.situacao().fase == Fase.PRONTO


# ---------- pronto ----------


def test_pronto(tmp_path: Path) -> None:
    assert pronto(tmp_path, False) is False
    assert pronto(tmp_path, True) is True
    (tmp_path / "preparando").touch()
    assert pronto(tmp_path, True) is False
    assert pronto(tmp_path, False) is False
    (tmp_path / "pronto").touch()
    assert pronto(tmp_path, False) is True


# ---------- coletar avisa ----------


def test_coleta_avisa_a_cada_200_e_no_fim(tmp_path: Path) -> None:
    fotos = [_foto(f"f{i:04d}") for i in range(250)]
    imich = ImagemFalsa(fotos)
    banco = BancoFalso()
    chamadas: list[int] = []
    coletar(imich, banco, avisar=chamadas.append)
    assert chamadas == [200, 250]

    chamadas2: list[int] = []
    coletar(ImagemFalsa([_foto("a"), _foto("b")]), BancoFalso(), avisar=chamadas2.append)
    assert chamadas2 == [2]


# ---------- analisar avisa ----------


def _qualidade() -> Qualidade:
    return Qualidade(nitidez=0.5, exposicao=0.8, dhash=123)


def test_analise_avisa_escolha_cada_momento() -> None:
    quando = datetime(2023, 6, 15, 12, 0)
    fotos = [
        _foto("m0", quando=quando, favorita=True),
        _foto("m1", quando=quando, favorita=True),
        _foto("m2", quando=quando, favorita=True),
    ]
    banco = BancoFalso(fotos)
    for f in fotos:
        banco.salvar_qualidade(f.id, _qualidade())
    imich = ImagemFalsa(fotos)
    escolhidas: list[tuple[int, int]] = []

    def anotar_escolha(feitas: int, total: int) -> None:
        escolhidas.append((feitas, total))

    analisar(imich, banco, [], {}, avisar_escolha=anotar_escolha)
    assert escolhidas == [(1, 1)]
    assert len(banco._revisoes) == 1


def test_analise_avisa_medicao() -> None:
    quando = datetime(2023, 6, 15, 12, 0)
    fotos = [_foto(f"f{i}", quando=quando, favorita=True) for i in range(3)]
    banco = BancoFalso(fotos)
    banco.salvar_qualidade(fotos[0].id, _qualidade())
    banco.salvar_qualidade(fotos[1].id, _qualidade())
    # f2 sem qualidade: sera medido
    imich = ImagemFalsa(fotos)
    medidos: list[tuple[int, int]] = []
    escolhidas: list[tuple[int, int]] = []

    def anotar_medicao(feitas: int, total: int) -> None:
        medidos.append((feitas, total))

    def anotar_escolha(feitas: int, total: int) -> None:
        escolhidas.append((feitas, total))

    analisar(
        imich,
        banco,
        [],
        {},
        avisar=anotar_medicao,
        avisar_escolha=anotar_escolha,
    )
    assert medidos == [(1, 1)]
    assert escolhidas == [(1, 1)]
    assert imich.previas_pedidas == [fotos[2].id]
    assert fotos[2].id in banco.qualidades()


# ---------- tarefa_de_preparo ----------


def test_tarefa_de_preparo_ponte_coleta_analisar(tmp_path: Path) -> None:
    quando = datetime(2023, 6, 15, 12, 0)
    fotos = [_foto(f"f{i}", quando=quando, favorita=True) for i in range(3)]
    imich = ImagemFalsa(fotos)
    banco = BancoFalso()
    for f in fotos:
        banco.salvar_qualidade(f.id, _qualidade())

    chamadas: list[tuple[Fase, int, int]] = []

    def avisar(fase: Fase, feitas: int, total: int) -> None:
        chamadas.append((fase, feitas, total))

    tarefa = tarefa_de_preparo(imich, banco, [], {})
    tarefa(avisar)

    assert banco.salvas_fotos
    assert banco._revisoes
    assert (Fase.LENDO, 3, 3) in chamadas
    assert (Fase.ESCOLHENDO, 1, 1) in chamadas
