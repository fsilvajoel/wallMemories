from __future__ import annotations

import tomllib
from pathlib import Path

from .chaves import carregar_chave
from .tipos import Conta, DataEspecial

RAIZ = Path(__file__).resolve().parent.parent.parent
ENV_PATH = RAIZ / ".env"

_CONTAS_VALIDAS = ("joel", "esposa")


def variaveis_env() -> dict[str, str]:
    variaveis: dict[str, str] = {}
    if not ENV_PATH.is_file():
        return variaveis
    for linha in ENV_PATH.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        variaveis[chave.strip()] = valor.strip().strip('"').strip("'")
    return variaveis


def carregar_conta(nome: str) -> Conta:
    if nome not in _CONTAS_VALIDAS:
        raise ValueError(f"conta desconhecida: {nome!r}; esperada 'joel' ou 'esposa'")
    env = variaveis_env()
    url = env.get("IMMICH_URL", "")
    chave = env.get(f"IMMICH_KEY_{nome.upper()}", "")
    if not chave:
        chave_do_arquivo = carregar_chave(RAIZ / "dados" / nome)
        if chave_do_arquivo is not None:
            chave = chave_do_arquivo
    if not chave:
        raise ValueError(f"IMMICH_KEY_{nome.upper()} não preenchida no .env")
    return Conta(nome=nome, url=url, chave=chave, pasta=RAIZ / "dados" / nome)


def carregar_datas(conta: Conta) -> list[DataEspecial]:
    caminho = conta.pasta / "datas.toml"
    if not caminho.is_file():
        return []
    with caminho.open("rb") as arquivo:
        dados = tomllib.load(arquivo)
    saida: list[DataEspecial] = []
    for item in dados.get("datas", []):
        ano = item.get("ano")
        saida.append(
            DataEspecial(
                nome=str(item["nome"]),
                dia=int(item["dia"]),
                mes=int(item["mes"]),
                ano=None if ano is None else int(ano),
            )
        )
    return saida


def nome_exibido(conta: str) -> str:
    """Nome para exibir da conta: NOME_JOEL/NOME_ESPOSA do .env, com padrao."""
    env = variaveis_env()
    valor = env.get(f"NOME_{conta.upper()}", "").strip()
    if valor:
        return valor
    return {"joel": "Joel", "esposa": "Esposa"}.get(conta, conta)
