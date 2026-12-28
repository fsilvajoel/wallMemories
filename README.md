# Parede de memórias

Programa de linha de comando em Python 3.13 que acha momentos importantes em
fotos de uma conta do [Immich], permite revisá-las pelo celular e gera
Polaroids para impressão. Tudo é feito localmente: apenas o cliente do Immich
fala com a rede, e somente para ler as fotos da sua conta.

O programa funciona em quatro etapas:

1. `coletar` — espelha as fotos (e pessoas) do Immich em um SQLite por conta,
   recuperando a data mais confiável (EXIF ou nome do arquivo).
2. `analisar` — detecta momentos importantes, mede a qualidade de cada foto e
   cria uma revisão com as 4 escolhidas e até 8 reservas de cada momento.
3. `revisar` — sobe uma página web na rede local (porta 8090 para `joel`, 8091 para `esposa`) para revisar,
   editar legendas, ajustar cortes, aprovar ou descartar momentos pelo celular.
4. `entregar` — baixa os originais aprovados, gera as Polaroids (JPEG 95, 300
   dpi) e publica as fotos em um álbum do Immich.

Os textos visíveis usam português com acentos e o código é tipado com
`mypy --strict`.

## Chave do Immich

Crie uma chave de API na sua conta do Immich com exatamente estas nove
permissões (não conceda mais do que o necessário):

- `user.read`
- `asset.read`
- `asset.view`
- `asset.download`
- `person.read`
- `face.read`
- `album.read`
- `album.create`
- `albumAsset.create`

Nunca leia `.env` nem dados reais em testes: os testes usam apenas dados
sintéticos com nomes inventados.

## Arquivo `.env`

Crie um `.env` na raiz do repositório (exemplo em `.env.example`):

```
IMMICH_URL=http://immich.local:2283
IMMICH_KEY_JOEL=sua-chave-sintetica-aqui
IMMICH_KEY_ESPOSA=sua-chave-sintetica-aqui
```

A chave nunca aparece em mensagens de erro, logs nem no `repr` da conta.

## Arquivo `datas.toml`

Datas especiais podem ser informadas em `dados/<conta>/datas.toml` (ausente =
sem datas especiais). Exemplo inventado:

```toml
[[datas]]
nome = "Dia da mudança"
dia = 14
mes = 1
ano = 2020  # opcional: sem o ano, vale para todos

[[datas]]
nome = "Natal"
dia = 25
mes = 12
```

## Os quatro comandos

```
uv run parede coletar --conta joel
uv run parede analisar --conta joel
uv run parede revisar --conta joel
uv run parede entregar --conta joel
```

Repita para a segunda conta (`--conta esposa`), com a chave dela criada
independentemente. O comando `entregar` aceita `--album <nome>` (padrão
`Parede`), `--sem-album` (gera apenas as pastas, sem tocar no álbum) e
`--mesmo-sem-local` (entrega mesmo quando há foto aprovada sem local).

Saída da entrega em `dados/<conta>/entrega/originais/` e
`dados/<conta>/entrega/polaroids/`, com nomes `AAAA-MM-DD_titulo_N_id.ext`.

## O que o programa nunca faz

- Nunca chama a rota `DELETE` do Immich nem altera ou remove mídia existente.
- Nunca lê `.env` nem `dados/` em testes (somente dados sintéticos).
- Nunca baixa a rede fora do Immich da sua conta local.
- Nunca remove fotos do álbum: fotos que saíram da seleção permanecem nele e
  são apenas listadas como "sobras".

[Immich]: https://immich.app
