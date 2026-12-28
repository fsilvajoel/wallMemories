from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .analise import ImagensImmich, analisar
from .banco import Banco
from .coleta import coletar
from .config import carregar_conta, carregar_datas
from .entrega import entregar
from .immich import Immich
from .web import criar_app

RAIZ = Path(__file__).resolve().parent.parent.parent
_CONTAS = ("joel", "esposa")
# Uma porta por conta: as duas páginas ficam no ar ao mesmo tempo, sem se misturar.
_PORTAS = {"joel": 8090, "esposa": 8091}


def _outros_bancos(conta_nome: str) -> dict[str, Banco]:
    """Bancos das outras contas que ja existem em disco, sem criar o novo."""
    outros: dict[str, Banco] = {}
    for nome in _CONTAS:
        if nome == conta_nome:
            continue
        caminho = RAIZ / "dados" / nome / "parede.db"
        if caminho.is_file():
            outros[nome] = Banco(caminho)
    return outros


def _progresso(feitas: int, total: int) -> None:
    if feitas % 100 == 0 or feitas == total:
        print(f"medindo fotos: {feitas}/{total}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parede", description="Parede de memorias")
    sub = parser.add_subparsers(dest="comando", required=True)

    def adicionar(nome: str) -> argparse.ArgumentParser:
        p = sub.add_parser(nome, help=f"executa o comando {nome}")
        p.add_argument("--conta", required=True, help="conta: joel ou esposa")
        return p

    adicionar("coletar")
    adicionar("analisar")
    adicionar("revisar")

    p_entregar = sub.add_parser("entregar", help="entrega momentos aprovados")
    p_entregar.add_argument("--conta", required=True, help="conta: joel ou esposa")
    p_entregar.add_argument("--album", default="Parede", help="nome do album no Immich")
    p_entregar.add_argument(
        "--sem-album", action="store_true", help="so gera pastas, sem criar nem popular album"
    )
    p_entregar.add_argument(
        "--mesmo-sem-local",
        action="store_true",
        help="entrega mesmo quando ha foto aprovada sem local",
    )

    args = parser.parse_args(argv)

    try:
        conta = carregar_conta(args.conta)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    immich = Immich(conta)
    banco = Banco(conta.pasta / "parede.db")

    if args.comando == "coletar":
        resumo_coleta = coletar(immich, banco)
        print(
            f"coletar: {resumo_coleta.total} fotos, {resumo_coleta.prints} prints, {resumo_coleta.sem_data} sem data"
        )
        return 0

    if args.comando == "analisar":
        datas = carregar_datas(conta)
        outros = _outros_bancos(args.conta)
        n = analisar(immich, banco, datas, outros, avisar=_progresso)
        print(f"analisar: {n} revisoes salvas")
        return 0

    if args.comando == "revisar":
        app = criar_app(banco, ImagensImmich(immich, banco, conta))
        porta = _PORTAS[conta.nome]
        print(f"revisar: http://0.0.0.0:{porta}/")
        import uvicorn

        uvicorn.run(app, host="0.0.0.0", port=porta)
        return 0

    if args.comando == "entregar":
        resumo = entregar(
            immich,
            banco,
            conta.pasta / "entrega",
            args.album,
            mesmo_sem_local=args.mesmo_sem_local,
            sem_album=args.sem_album,
        )
        print(f"entregar: {resumo.fotos} fotos, {resumo.polaroids} polaroids")
        if resumo.sobras_no_album:
            print(f"sobras no album: {len(resumo.sobras_no_album)} foto(s)")
        if resumo.repetidos:
            print(f"repetido em outra conta (aviso): {', '.join(resumo.repetidos)}")
        if resumo.falhas:
            print(f"falhas: {len(resumo.falhas)}", file=sys.stderr)
            for falha in resumo.falhas:
                print(f"  - {falha}", file=sys.stderr)
            return 1
        return 0

    parser.error(f"comando desconhecido: {args.comando!r}")
    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())

