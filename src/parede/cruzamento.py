from __future__ import annotations

from .banco import Banco
from .momentos import _cidade_mais_frequente
from .qualidade import Qualidade
from .revisao import Revisao
from .tipos import Foto


def _hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _mesmas(
    foto_a: Foto,
    foto_b: Foto,
    qualidades_a: dict[str, Qualidade],
    qualidades_b: dict[str, Qualidade],
) -> bool:
    """Duas fotos são a mesma se têm checksum igual e não vazio, ou diferem em até 2 s
    e a distância de Hamming do dhash é no máximo 10."""
    if foto_a.checksum and foto_a.checksum == foto_b.checksum:
        return True
    if foto_a.quando is None or foto_b.quando is None:
        return False
    if abs((foto_a.quando - foto_b.quando).total_seconds()) > 2:
        return False
    qa = qualidades_a.get(foto_a.id)
    qb = qualidades_b.get(foto_b.id)
    if qa is None or qb is None:
        return False
    return _hamming(qa.dhash, qb.dhash) <= 10


def _fotos_da_revisao(revisao: Revisao, fotos: dict[str, Foto]) -> list[Foto]:
    return [fotos[fid] for fid in (*revisao.escolhidas, *revisao.reservas) if fid in fotos]


def _deve_marcar_com(
    revisao: Revisao,
    fotos_revisao: list[Foto],
    qualidades_revisao: dict[str, Qualidade],
    revisoes_outra: list[Revisao],
    fotos_outra: dict[str, Foto],
    qualidades_outra: dict[str, Qualidade],
) -> bool:
    for outra in revisoes_outra:
        fotos_outra_rev = _fotos_da_revisao(outra, fotos_outra)
        if not fotos_outra_rev:
            continue
        # Condição 1: alguma foto escolhida ou reserva é a mesma
        if any(
            _mesmas(fa, fb, qualidades_revisao, qualidades_outra)
            for fa in fotos_revisao
            for fb in fotos_outra_rev
        ):
            return True
        # Condição 2: período cruza e cidade mais frequente igual e não nula
        cidade_a = _cidade_mais_frequente(fotos_revisao)
        cidade_b = _cidade_mais_frequente(fotos_outra_rev)
        if (
            cidade_a is not None
            and cidade_a == cidade_b
            and revisao.inicio <= outra.fim
            and outra.inicio <= revisao.fim
        ):
            return True
    return False


def cruzar(bancos: dict[str, Banco]) -> int:
    """Marca revisões repetidas entre contas. Retorna quantas ficaram marcadas."""
    if len(bancos) < 2:
        return 0

    nomes = list(bancos.keys())
    fotos_por_conta: dict[str, dict[str, Foto]] = {}
    qualidades_por_conta: dict[str, dict[str, Qualidade]] = {}
    revisoes_por_conta: dict[str, list[Revisao]] = {}

    for nome in nomes:
        banco = bancos[nome]
        fotos_por_conta[nome] = {f.id: f for f in banco.fotos()}
        qualidades_por_conta[nome] = banco.qualidades()
        revisoes_por_conta[nome] = banco.revisoes()

    desejadas: dict[str, dict[str, str | None]] = {}

    for nome_a in nomes:
        desejadas[nome_a] = {}
        for rev_a in revisoes_por_conta[nome_a]:
            fotos_a = _fotos_da_revisao(rev_a, fotos_por_conta[nome_a])
            marca: str | None = None
            for nome_b in nomes:
                if nome_a == nome_b or marca is not None:
                    continue
                if _deve_marcar_com(
                    rev_a,
                    fotos_a,
                    qualidades_por_conta[nome_a],
                    revisoes_por_conta[nome_b],
                    fotos_por_conta[nome_b],
                    qualidades_por_conta[nome_b],
                ):
                    marca = nome_b
            desejadas[nome_a][rev_a.id] = marca

    total = 0
    for nome in nomes:
        banco = bancos[nome]
        for rev in revisoes_por_conta[nome]:
            alvo = desejadas[nome][rev.id]
            if alvo != rev.repetido_em:
                banco.marcar_repetido(rev.id, alvo)
            if alvo is not None:
                total += 1

    return total


def fotos_em_comum(bancos: dict[str, Banco], conta: str) -> dict[str, str]:
    """Devolve {id da foto na conta: nome da outra conta} para fotos que também existem nela."""
    if conta not in bancos or len(bancos) < 2:
        return {}

    fotos_conta = {f.id: f for f in bancos[conta].fotos()}
    qualidades_conta = bancos[conta].qualidades()

    resultado: dict[str, str] = {}

    for outro_nome, outro_banco in bancos.items():
        if outro_nome == conta:
            continue
        fotos_outra = {f.id: f for f in outro_banco.fotos()}
        qualidades_outra = outro_banco.qualidades()

        for foto_id, foto in fotos_conta.items():
            if foto_id in resultado:
                continue
            for outra_foto in fotos_outra.values():
                if _mesmas(foto, outra_foto, qualidades_conta, qualidades_outra):
                    resultado[foto_id] = outro_nome
                    break

    return resultado
