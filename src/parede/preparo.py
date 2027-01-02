from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .analise import analisar
from .banco import Banco
from .coleta import coletar
from .immich import Immich
from .tipos import DataEspecial


class Fase(StrEnum):
    PARADO = "parado"
    LENDO = "lendo"
    MEDINDO = "medindo"
    ESCOLHENDO = "escolhendo"
    PRONTO = "pronto"
    ERRO = "erro"


Avisar = Callable[[Fase, int, int], None]


@dataclass(frozen=True)
class Situacao:
    fase: Fase
    feitas: int
    total: int
    percentual: int
    mensagem: str


_MENSAGENS: dict[Fase, str] = {
    Fase.PARADO: "Parado",
    Fase.LENDO: "Lendo suas fotos",
    Fase.MEDINDO: "Avaliando as fotos",
    Fase.ESCOLHENDO: "Escolhendo as melhores",
    Fase.PRONTO: "Pronto",
    Fase.ERRO: "Erro no preparo",
}


def _percentual(fase: Fase, feitas: int, total: int, anterior: int) -> int:
    """Calcula o percentual da fase sem nunca diminuir dentro de uma execucao."""
    if fase == Fase.PRONTO:
        valor = 100
    elif fase == Fase.LENDO:
        if total <= 0:
            valor = 2  # total desconhecido
        else:
            valor = min(10, max(0, round(feitas * 10 / total)))
    elif fase == Fase.MEDINDO:
        if total <= 0:
            valor = 10
        else:
            valor = min(80, max(10, 10 + round(feitas * 70 / total)))
    elif fase == Fase.ESCOLHENDO:
        if total <= 0:
            valor = 99
        else:
            valor = min(99, max(80, 80 + round(feitas * 19 / total)))
    elif fase == Fase.ERRO:
        return anterior
    else:  # Fase.PARADO
        valor = 0
    return max(valor, anterior)


class Preparo:
    """Executa uma tarefa de preparo em thread separada, expondo o progresso."""

    def __init__(self, pasta: Path, tarefa: Callable[[Avisar], None]) -> None:
        self._pasta = pasta
        self._tarefa = tarefa
        self._lock = threading.Lock()
        self._situacao = Situacao(Fase.PARADO, 0, 0, 0, _MENSAGENS[Fase.PARADO])
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        """Inicia a tarefa em uma thread. Nao cria outra se ja estiver rodando."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._situacao = Situacao(
                Fase.PARADO, 0, 0, 0, _MENSAGENS[Fase.PARADO]
            )
            self._thread = threading.Thread(target=self._rodar, name="preparo", daemon=True)
            self._thread.start()

    def situacao(self) -> Situacao:
        with self._lock:
            return self._situacao

    def aguardar(self, segundos: float) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout=segundos)

    def _atualizar(
        self, fase: Fase, feitas: int, total: int, mensagem: str | None = None
    ) -> None:
        with self._lock:
            anterior = self._situacao.percentual
            if mensagem is None:
                mensagem = _MENSAGENS[fase]
            self._situacao = Situacao(
                fase, feitas, total, _percentual(fase, feitas, total, anterior), mensagem
            )

    def _rodar(self) -> None:
        pasta_preparando = self._pasta / "preparando"
        pasta_pronto = self._pasta / "pronto"
        try:
            pasta_preparando.touch(exist_ok=True)

            def avisar(fase: Fase, feitas: int, total: int) -> None:
                self._atualizar(fase, feitas, total)

            self._tarefa(avisar)
            self._atualizar(Fase.PRONTO, 100, 100)
        except Exception:  # noqa: BLE001 - falha na tarefa vai para o estado ERRO
            situacao = self.situacao()
            self._atualizar(Fase.ERRO, situacao.feitas, situacao.total)
        else:
            pasta_preparando.unlink(missing_ok=True)
            pasta_pronto.touch(exist_ok=True)


def pronto(pasta: Path, tem_revisoes: bool) -> bool:
    """True se o preparo ja terminou (pronto) ou ja existe revisao e nao esta preparando."""
    return (pasta / "pronto").is_file() or (
        not (pasta / "preparando").is_file() and tem_revisoes
    )


def tarefa_de_preparo(
    immich: Immich,
    banco: Banco,
    datas: list[DataEspecial],
    outros: dict[str, Banco],
) -> Callable[[Avisar], None]:
    """Construi a tarefa que coleta e analisa repassando o progresso para avisar."""

    def tarefa(avisar: Avisar) -> None:
        ultimo_coleta: dict[str, int] = {"feitas": 0}

        def avisar_coleta(feitas: int) -> None:
            ultimo_coleta["feitas"] = max(ultimo_coleta["feitas"], feitas)
            # Total ainda desconhecido enquanto le: percentual fica em 2.
            avisar(Fase.LENDO, feitas, 0)

        coletar(immich, banco, avisar=avisar_coleta)
        total_coleta = ultimo_coleta["feitas"]
        if total_coleta > 0:
            avisar(Fase.LENDO, total_coleta, total_coleta)

        def avisar_medicao(feitas: int, total: int) -> None:
            avisar(Fase.MEDINDO, feitas, total)

        def avisar_escolha(feitas: int, total: int) -> None:
            avisar(Fase.ESCOLHENDO, feitas, total)

        analisar(
            immich,
            banco,
            datas,
            outros,
            avisar=avisar_medicao,
            avisar_escolha=avisar_escolha,
        )

    return tarefa
