from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from math import asin, cos, log2, radians, sin, sqrt
from typing import cast

from .tipos import DataEspecial, Foto, Pessoa

# --- Limiares de detecção (calibrar com dados reais) ---
DISTANCIA_VIAGEM_KM = 80.0
INTERVALO_VIAGEM_H = 36
MINIMO_VIAGEM = 8
CELULA_GRAU = 0.1
PICO_MIN_FOTOS = 15
PICO_MULT_MEDIANA = 3
DIA_MIN_MOTIVO = 3
FAVORITAS_MIN = 2
HORA_VIRADA = 4
RAIO_TERRA_KM = 6371.0


class Motivo(StrEnum):
    VIAGEM = "viagem"
    DATA = "dia"
    ANIVERSARIO = "aniversario"
    FERIADO = "feriado"
    PICO = "pico"
    FAVORITAS = "favoritas"


@dataclass(frozen=True)
class Momento:
    id: str
    titulo: str
    inicio: datetime
    fim: datetime
    motivos: tuple[Motivo, ...]
    nota: float
    fotos: tuple[str, ...]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância entre dois pontos na Terra pela fórmula de haversine."""
    phi1 = radians(lat1)
    phi2 = radians(lat2)
    d_phi = radians(lat2 - lat1)
    d_lambda = radians(lon2 - lon1)
    a = sin(d_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(d_lambda / 2) ** 2
    return 2 * RAIO_TERRA_KM * asin(sqrt(a))


def casa_por_ano(fotos: list[Foto]) -> dict[int, tuple[float, float]]:
    """Centro médio (lat, lon) da célula de 0,1° com mais dias distintos por ano.

    Ano sem GPS herda o ano anterior; se não houver, o seguinte.
    """
    anos_com_fotos: set[int] = set()
    com_gps: dict[int, list[Foto]] = {}
    for foto in fotos:
        if foto.quando is None:
            continue
        anos_com_fotos.add(foto.quando.year)
        if foto.lat is not None and foto.lon is not None:
            com_gps.setdefault(foto.quando.year, []).append(foto)

    resultado: dict[int, tuple[float, float]] = {}
    for ano, grupo in com_gps.items():
        celulas: dict[tuple[int, int], list[Foto]] = {}
        for foto in grupo:
            assert foto.lat is not None and foto.lon is not None
            chave = (int(foto.lat // CELULA_GRAU), int(foto.lon // CELULA_GRAU))
            celulas.setdefault(chave, []).append(foto)
        melhor_chave: tuple[int, int] | None = None
        melhores_dias = -1
        for chave, membros in celulas.items():
            assert all(m.quando is not None for m in membros)
            dias_distintos = {m.quando.date() for m in membros if m.quando is not None}
            if len(dias_distintos) > melhores_dias:
                melhores_dias = len(dias_distintos)
                melhor_chave = chave
        if melhor_chave is None:
            continue
        membros = celulas[melhor_chave]
        assert all(m.lat is not None and m.lon is not None for m in membros)
        lat_media = sum(cast(float, m.lat) for m in membros) / len(membros)
        lon_media = sum(cast(float, m.lon) for m in membros) / len(membros)
        resultado[ano] = (lat_media, lon_media)

    anos_com_resultado = sorted(resultado)
    for ano in sorted(anos_com_fotos):
        if ano in resultado:
            continue
        anterior = max((a for a in anos_com_resultado if a < ano), default=None)
        if anterior is not None:
            resultado[ano] = resultado[anterior]
        else:
            seguinte = min((a for a in anos_com_resultado if a > ano), default=None)
            if seguinte is not None:
                resultado[ano] = resultado[seguinte]
    return resultado


def _dia_local(quando: datetime) -> date:
    """Data local considerando virada às 4h da manhã."""
    if quando.hour < HORA_VIRADA:
        return quando.date() - timedelta(days=1)
    return quando.date()


def _pessoas_frequentes(fotos: list[Foto], pessoas: list[Pessoa]) -> list[str]:
    """IDs das 10 pessoas que aparecem em mais dias distintos na conta."""
    dias_por_pessoa: dict[str, set[date]] = {p.id: set() for p in pessoas}
    for foto in fotos:
        if foto.quando is None:
            continue
        d = foto.quando.date()
        for pid in foto.pessoas:
            if pid in dias_por_pessoa:
                dias_por_pessoa[pid].add(d)
    ordenados = sorted(
        dias_por_pessoa.items(), key=lambda item: (-len(item[1]), item[0])
    )
    return [pid for pid, _ in ordenados[:10]]


def _cidade_mais_frequente(fotos: list[Foto]) -> str | None:
    contagem: dict[str, int] = {}
    for foto in fotos:
        if foto.cidade:
            contagem[foto.cidade] = contagem.get(foto.cidade, 0) + 1
    if not contagem:
        return None
    return max(contagem, key=lambda c: (contagem[c], c))


def _datas_no_dia(dia: date, datas: list[DataEspecial]) -> list[DataEspecial]:
    return [
        d
        for d in datas
        if d.dia == dia.day and d.mes == dia.month and (d.ano is None or d.ano == dia.year)
    ]


def _eh_bissexto(ano: int) -> bool:
    return ano % 4 == 0 and (ano % 100 != 0 or ano % 400 == 0)


def _dia_aniversario(nascimento: date, ano: int) -> int:
    """Dia do aniversário em `ano`; 29/02 vira 28/02 em anos não bissextos."""
    if nascimento.month == 2 and nascimento.day == 29 and not _eh_bissexto(ano):
        return 28
    return nascimento.day


def _aniversariantes_no_dia(dia: date, pessoas: list[Pessoa]) -> list[Pessoa]:
    return [
        p
        for p in pessoas
        if p.nascimento is not None
        and p.nascimento.month == dia.month
        and _dia_aniversario(p.nascimento, dia.year) == dia.day
    ]


def _eh_feriado(dia: date) -> bool:
    return (dia.month, dia.day) in ((12, 24), (12, 25), (12, 31), (1, 1))


def _tipo_feriado(dia: date) -> str:
    if (dia.month, dia.day) in ((12, 24), (12, 25)):
        return "Natal"
    return "Ano Novo"


def _titulo_momento(
    motivos: tuple[Motivo, ...],
    dia: date,
    datas: list[DataEspecial],
    pessoas: list[Pessoa],
    fotos: list[Foto],
) -> str:
    if Motivo.ANIVERSARIO in motivos:
        aniversariantes = _aniversariantes_no_dia(dia, pessoas)
        if aniversariantes:
            return f"Aniversário de {aniversariantes[0].nome}"
    if Motivo.DATA in motivos:
        datas_dia = _datas_no_dia(dia, datas)
        if datas_dia:
            return datas_dia[0].nome
    if Motivo.FERIADO in motivos:
        return _tipo_feriado(dia)
    if Motivo.VIAGEM in motivos:
        cidade = _cidade_mais_frequente(fotos)
        if cidade:
            return f"Viagem: {cidade}"
    cidade = _cidade_mais_frequente(fotos)
    if cidade:
        return cidade
    return dia.isoformat()


def detectar(
    fotos: list[Foto], pessoas: list[Pessoa], datas: list[DataEspecial]
) -> list[Momento]:
    """Detecta momentos importantes a partir de fotos já filtradas (sem prints).

    Não importa coleta.py; a lista de entrada deve já estar sem prints.
    Fotos com quando=None são ignoradas.
    """
    validas = [f for f in fotos if f.quando is not None]
    if not validas:
        return []

    casas = casa_por_ano(validas)
    pessoas_top = _pessoas_frequentes(validas, pessoas)

    # --- Viagens ---
    por_tempo = sorted(validas, key=lambda f: cast(datetime, f.quando))
    longe: list[Foto] = []
    for foto in por_tempo:
        if foto.lat is None or foto.lon is None:
            continue
        casa = casas.get(cast(datetime, foto.quando).year)
        if casa is None:
            continue
        if _haversine_km(foto.lat, foto.lon, casa[0], casa[1]) > DISTANCIA_VIAGEM_KM:
            longe.append(foto)

    cadeias: list[list[Foto]] = []
    atual: list[Foto] = []
    for foto in longe:
        if not atual:
            atual = [foto]
        elif foto.quando is not None and atual[-1].quando is not None and (
            foto.quando - atual[-1].quando
        ).total_seconds() <= INTERVALO_VIAGEM_H * 3600:
            atual.append(foto)
        else:
            cadeias.append(atual)
            atual = [foto]
    if atual:
        cadeias.append(atual)

    viagens: list[tuple[datetime, datetime, list[Foto]]] = []
    ids_viagem: set[str] = set()
    for cadeia in cadeias:
        if len(cadeia) < MINIMO_VIAGEM:
            continue
        inicio = cast(datetime, cadeia[0].quando)
        fim = cast(datetime, cadeia[-1].quando)
        membros = list(cadeia)
        for f in membros:
            ids_viagem.add(f.id)
        viagens.append((inicio, fim, membros))

    # Fotos sem GPS dentro do período de uma viagem entram na viagem
    for foto in por_tempo:
        if foto.id in ids_viagem:
            continue
        if foto.lat is not None or foto.lon is not None:
            continue
        for inicio, fim, membros in viagens:
            if inicio <= cast(datetime, foto.quando) <= fim:
                ids_viagem.add(foto.id)
                membros.append(foto)

    # --- Resto agrupado por dia (virada às 4h) ---
    resto = [f for f in validas if f.id not in ids_viagem]
    dias: dict[date, list[Foto]] = {}
    for foto in resto:
        dias.setdefault(_dia_local(cast(datetime, foto.quando)), []).append(foto)

    # Mediana de fotos por dia (apenas dias com foto, fora viagens)
    contagens_dia = sorted(len(grupo) for grupo in dias.values())
    if contagens_dia:
        meio = len(contagens_dia) // 2
        if len(contagens_dia) % 2 == 1:
            mediana = float(contagens_dia[meio])
        else:
            mediana = (contagens_dia[meio - 1] + contagens_dia[meio]) / 2.0
    else:
        mediana = 0.0

    momentos: list[Momento] = []

    # --- Dias como momentos ---
    for dia, grupo in sorted(dias.items()):
        n = len(grupo)
        favoritas = sum(1 for f in grupo if f.favorita)
        motivos: list[Motivo] = []

        if n >= PICO_MIN_FOTOS and n >= PICO_MULT_MEDIANA * mediana:
            motivos.append(Motivo.PICO)

        if n >= DIA_MIN_MOTIVO and _eh_feriado(dia):
            motivos.append(Motivo.FERIADO)

        if n >= DIA_MIN_MOTIVO and _datas_no_dia(dia, datas):
            motivos.append(Motivo.DATA)

        if n >= DIA_MIN_MOTIVO and _aniversariantes_no_dia(dia, pessoas):
            motivos.append(Motivo.ANIVERSARIO)

        if favoritas >= FAVORITAS_MIN:
            motivos.append(Motivo.FAVORITAS)

        if not motivos:
            continue

        nota = log2(n)
        nota += 4 * (1 if Motivo.DATA in motivos else 0)
        nota += 3 * (1 if Motivo.ANIVERSARIO in motivos else 0)
        nota += 1 * (1 if Motivo.FERIADO in motivos else 0)
        nota += min(favoritas, 5)
        pessoas_momento = {pid for f in grupo for pid in f.pessoas}
        freq_no_momento = sum(1 for pid in pessoas_top if pid in pessoas_momento)
        nota += 0.5 * min(freq_no_momento, 6)

        titulo = _titulo_momento(tuple(motivos), dia, datas, pessoas, grupo)
        momentos.append(
            Momento(
                id=f"{dia.isoformat()}-dia",
                titulo=titulo,
                inicio=min(cast(datetime, f.quando) for f in grupo),
                fim=max(cast(datetime, f.quando) for f in grupo),
                motivos=tuple(motivos),
                nota=nota,
                fotos=tuple(f.id for f in grupo),
            )
        )

    # --- Viagens como momentos ---
    for inicio, fim, membros in viagens:
        n = len(membros)
        favoritas = sum(1 for f in membros if f.favorita)
        motivos_v: list[Motivo] = [Motivo.VIAGEM]

        nota = log2(n)
        nota += 3  # VIAGEM
        nota += min(favoritas, 5)
        if favoritas >= FAVORITAS_MIN:
            motivos_v.append(Motivo.FAVORITAS)

        dia_inicio = inicio.date()
        if _datas_no_dia(dia_inicio, datas):
            motivos_v.append(Motivo.DATA)
            nota += 4
        if _aniversariantes_no_dia(dia_inicio, pessoas):
            motivos_v.append(Motivo.ANIVERSARIO)
            nota += 3
        if _eh_feriado(dia_inicio):
            motivos_v.append(Motivo.FERIADO)
            nota += 1

        pessoas_momento = {pid for f in membros for pid in f.pessoas}
        freq_no_momento = sum(1 for pid in pessoas_top if pid in pessoas_momento)
        nota += 0.5 * min(freq_no_momento, 6)

        titulo = _titulo_momento(tuple(motivos_v), dia_inicio, datas, pessoas, membros)
        momentos.append(
            Momento(
                id=f"{inicio.date().isoformat()}-viagem",
                titulo=titulo,
                inicio=inicio,
                fim=fim,
                motivos=tuple(motivos_v),
                nota=nota,
                fotos=tuple(f.id for f in membros),
            )
        )

    # Ordem decrescente por nota; desempate estável por id
    momentos.sort(key=lambda m: (-m.nota, m.id))
    return momentos
