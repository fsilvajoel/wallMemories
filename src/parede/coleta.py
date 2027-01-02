from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime

from .banco import Banco
from .immich import Immich
from .tipos import Foto

_PADRAO_WHATSAPP = re.compile(
    r"^IMG-(\d{4})(\d{2})(\d{2})-WA\d+\.[A-Za-z0-9]+$", re.IGNORECASE
)
_PADRAO_DATA_HORA = re.compile(
    r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\.[A-Za-z0-9]+$", re.IGNORECASE
)

_ANO_MINIMO = 1990


def data_do_nome(nome_arquivo: str) -> datetime | None:
    """Extrai a data do nome do arquivo (WhatsApp ou câmera), se for válida.

    Aceita apenas anos de 1990 até o ano atual; mês, dia ou hora inválidos
    devolvem None.
    """

    def valida(
        ano: int, mes: int, dia: int, hora: int, minuto: int, segundo: int
    ) -> datetime | None:
        if not _ANO_MINIMO <= ano <= date.today().year:
            return None
        try:
            return datetime(ano, mes, dia, hora, minuto, segundo)
        except ValueError:
            return None

    correspondencia = _PADRAO_WHATSAPP.match(nome_arquivo)
    if correspondencia is not None:
        ano, mes, dia = (int(grupo) for grupo in correspondencia.groups())
        return valida(ano, mes, dia, 12, 0, 0)

    correspondencia = _PADRAO_DATA_HORA.match(nome_arquivo)
    if correspondencia is not None:
        valores = [int(grupo) for grupo in correspondencia.groups()]
        return valida(*valores)

    return None


def eh_print(foto: Foto) -> bool:
    """True se o nome indicar captura de tela, ou .png sem câmera."""
    nome = foto.nome_arquivo.lower()
    if "screenshot" in nome or "captura" in nome or "print" in nome:
        return True
    return bool(nome.endswith(".png") and not foto.camera)


@dataclass(frozen=True)
class ResumoColeta:
    total: int
    prints: int
    sem_data: int


def coletar(
    immich: Immich,
    banco: Banco,
    avisar: Callable[[int], None] | None = None,
) -> ResumoColeta:
    """Copia as fotos do Immich para o banco com a data mais confiável.

    Todas as páginas são lidas antes de gravar, de modo que um erro no meio
    da leitura não remove nada do banco.
    `avisar` e chamado com a quantidade de fotos lidas a cada 200 fotos e no fim.
    """
    fotos_imich = list(immich.fotos())
    total = len(fotos_imich)
    prints = 0
    sem_data = 0
    atualizadas: list[Foto] = []
    for lidas, foto in enumerate(fotos_imich, start=1):
        if eh_print(foto):
            prints += 1
        quando = foto.quando
        if quando is None:
            recuperada = data_do_nome(foto.nome_arquivo)
            if recuperada is None:
                sem_data += 1
            quando = recuperada
        if quando is not foto.quando:
            foto = replace(foto, quando=quando)
        atualizadas.append(foto)
        if avisar is not None and lidas % 200 == 0:
            avisar(lidas)
    banco.salvar_fotos(atualizadas)
    banco.salvar_pessoas(immich.pessoas())
    if avisar is not None:
        avisar(total)
    return ResumoColeta(total=total, prints=prints, sem_data=sem_data)
