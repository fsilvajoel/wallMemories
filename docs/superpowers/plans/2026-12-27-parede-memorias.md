# Parede de memórias: plano de implementação

> **Execução:** skill `multi-model-agent-router` (padrão do Joel em `~/code`), uma tarefa = um pedido. Os passos usam `- [ ]`.

**Goal:** achar os momentos importantes de uma conta do Immich, sugerir 4 fotos de cada, deixar revisar pelo celular e entregar álbum, originais e Polaroids.

**Architecture:** programa de linha de comando em etapas (`coletar`, `analisar`, `revisar`, `entregar`), com um SQLite por conta. A detecção e a seleção são funções puras sobre tipos simples; só `immich.py` fala com a rede. A revisão é uma página web servida na rede local.

**Tech Stack:** Python 3.13, uv, httpx, Pillow, pillow-heif, numpy, FastAPI, Jinja2, uvicorn; pytest, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-12-27-parede-memorias-design.md`

## Global Constraints

- Formato da API: `docs/immich-api-4.0.1.md`, literal, sem nomes alternativos.
- Immich 4.0.1, só pela API oficial. Nunca chamar rota `DELETE`, nem alterar mídia.
- Permissões da chave: `user.read`, `asset.read`, `asset.view`, `asset.download`, `person.read`, `face.read`, `album.read`, `album.create`, `albumAsset.create`.
- `.env` e `dados/` fora do git. Nenhuma foto, nome, data ou local real em teste, commit ou pedido a worker (os modelos grátis podem guardar prompts): testes só com dados sintéticos.
- Nenhuma foto sai da rede local.
- Tipagem forte: `mypy --strict` limpo, sem `Any` solto.
- Dados por conta em `dados/<conta>/`; contas: `joel` e `esposa`.
- Polaroid a 300 dpi: papel 1039x1264 px (8,8x10,7 cm), imagem 933x933 px (7,9 cm).
- Validação de toda tarefa: `uv run pytest -q && uv run ruff check . && uv run mypy --strict src`.

## Review Focus

1. Foto sem data EXIF (WhatsApp, importação em massa): não pode criar um "momento" falso no dia da importação. (Tarefa 2)
2. Foto sem GPS: continua valendo para momentos; o local é sugerido pela foto vizinha ou destacado para preencher. (Tarefas 3, 5 e 6)
3. Mudança de casa ao longo dos anos: a cidade antiga não pode virar "viagem". (Tarefa 3)
4. Momento com menos de 4 fotos boas: entrega as que houver, sem completar com foto ruim. (Tarefa 4)
5. Rodar `analisar` de novo depois de revisar: as escolhas feitas à mão não podem se perder. (Tarefa 6)

## Estrutura

```
src/parede/tipos.py       tipos compartilhados
src/parede/config.py      leitura do .env e de datas.toml
src/parede/immich.py      cliente da API
src/parede/banco.py       SQLite por conta
src/parede/coleta.py      API -> banco, data confiável
src/parede/momentos.py    detecção e nota
src/parede/qualidade.py   nitidez, exposição, dHash
src/parede/selecao.py     4 escolhidas + reservas
src/parede/polaroid.py    moldura, corte e legenda
src/parede/web.py         revisão (templates/ ao lado)
src/parede/entrega.py     álbum e pastas
src/parede/cli.py         comandos
```

Ordem: 1 → (2, 3, 4, 5 e 6A em paralelo) → 6B → 7.

---

### Tarefa 1: base do projeto e cliente do Immich

**Files:** Create `pyproject.toml`, `.env.example`, `src/parede/{__init__,tipos,config,immich}.py`; Test `tests/test_immich.py`

**Interfaces, Produces:**

```python
@dataclass(frozen=True)
class Foto:
    id: str; nome_arquivo: str; quando: datetime | None  # hora local, sem fuso
    largura: int; altura: int; favorita: bool
    lat: float | None; lon: float | None
    cidade: str | None; estado: str | None; pais: str | None
    camera: str | None; duplicata_id: str | None; checksum: str
    pessoas: tuple[str, ...]          # ids

@dataclass(frozen=True)
class Pessoa: id: str; nome: str; nascimento: date | None; favorita: bool
@dataclass(frozen=True)
class Rosto: x1: float; y1: float; x2: float; y2: float   # frações 0..1 da imagem
@dataclass(frozen=True)
class DataEspecial: nome: str; dia: int; mes: int; ano: int | None
@dataclass(frozen=True)
class Conta: nome: str; url: str; chave: str; pasta: Path

def carregar_conta(nome: str) -> Conta            # config.py
def carregar_datas(conta: Conta) -> list[DataEspecial]  # dados/<conta>/datas.toml; ausente = []

class Immich:                                      # immich.py
    def __init__(self, conta: Conta, transporte: httpx.BaseTransport | None = None) -> None
    def meu_id(self) -> str
    def fotos(self) -> Iterator[Foto]
    def pessoas(self) -> list[Pessoa]              # só com nome e não ocultas
    def rostos(self, foto_id: str) -> list[Rosto]
    def buscar(self, texto: str, de: datetime, ate: datetime) -> list[str]
    def previa(self, foto_id: str) -> bytes
    def baixar_original(self, foto_id: str, destino: Path) -> None
    def achar_album(self, nome: str) -> str | None
    def criar_album(self, nome: str) -> str
    def ids_do_album(self, album_id: str) -> set[str]
    def adicionar_ao_album(self, album_id: str, ids: list[str]) -> None
```

Rotas: `GET /users/me`; `POST /search/metadata` com `type=IMAGE`, `withExif`, `withPeople`, `size=1000`, seguindo `nextPage`; `GET /people`; `GET /faces?id=`; `POST /search/smart`; `GET /assets/{id}/thumbnail?size=preview`; `GET /assets/{id}/original`; `GET|POST /albums`; `POST /search/metadata` com `albumIds`; `PUT /albums/{id}/assets`. Cabeçalho `x-api-key`. Variáveis: `IMMICH_URL`, `IMMICH_KEY_JOEL`, `IMMICH_KEY_ESPOSA`.

- [ ] Escrever testes com `httpx.MockTransport`:
  - `test_fotos_segue_paginas_ate_o_fim`: duas páginas, com `nextCursor` nulo nas duas, devolve as fotos das duas.
  - `test_fotos_ignora_outro_dono_e_lixeira`: `ownerId` diferente ou `isTrashed` não aparece.
  - `test_quando_usa_hora_local_e_none_sem_exif`: com `make`, `model` ou `timeZone`, `quando` vem de `localDateTime`; sem os três, `None`, mesmo com `dateTimeOriginal` preenchido (o Immich põe ali a data do arquivo).
  - `test_rostos_viram_fracoes`: caixa 100..300 em imagem de 1000 vira 0.1..0.3.
  - `test_erro_401_diz_qual_variavel_conferir`: a mensagem cita `IMMICH_KEY_JOEL` e não contém a chave.
- [ ] Rodar e ver falhar; implementar; rodar a validação; commit `feat: cliente do Immich e base do projeto`.

### Tarefa 2: coleta e data confiável

**Files:** Create `src/parede/{banco,coleta}.py`; Test `tests/test_coleta.py`

**Interfaces, Produces:**

```python
class Banco:
    def __init__(self, caminho: Path) -> None      # dados/<conta>/parede.db
    def salvar_fotos(self, fotos: Iterable[Foto]) -> None   # atualiza por id
    def fotos(self) -> list[Foto]
    def salvar_pessoas(self, pessoas: list[Pessoa]) -> None
    def pessoas(self) -> list[Pessoa]

def data_do_nome(nome_arquivo: str) -> datetime | None
def eh_print(foto: Foto) -> bool
def coletar(immich: Immich, banco: Banco) -> ResumoColeta   # total, prints, sem_data
```

- [ ] Testes:
  - `test_data_do_nome`: `IMG-20230114-WA0001.jpg` → 14/01/2023 12:00; `20230114_153000.jpg` → 15:30; `foto.jpg` → `None`; `IMG-20231399-WA1.jpg` → `None`.
  - `test_sem_exif_e_sem_nome_fica_sem_data`: `quando` segue `None` e conta em `sem_data`.
  - `test_eh_print`: nome com `screenshot`, `captura` ou `print` (sem diferenciar maiúsculas), ou `.png` sem câmera → `True`; JPG de câmera → `False`.
  - `test_coletar_duas_vezes_nao_duplica`.
  - `test_foto_que_sumiu_do_immich_sai_do_banco`.
- [ ] Ver falhar; implementar; validar; commit `feat: coleta das fotos com data confiável`.

### Tarefa 3: detecção de momentos

**Files:** Create `src/parede/momentos.py`; Test `tests/test_momentos.py`

**Interfaces, Consumes:** `Foto`, `Pessoa`, `DataEspecial`. **Produces:**

```python
class Motivo(StrEnum): VIAGEM; DATA; ANIVERSARIO; FERIADO; PICO; FAVORITAS
@dataclass(frozen=True)
class Momento:
    id: str            # estável: "<AAAA-MM-DD do início>-<viagem|dia>"
    titulo: str; inicio: datetime; fim: datetime
    motivos: tuple[Motivo, ...]; nota: float; fotos: tuple[str, ...]

def casa_por_ano(fotos: list[Foto]) -> dict[int, tuple[float, float]]
def detectar(fotos: list[Foto], pessoas: list[Pessoa], datas: list[DataEspecial]) -> list[Momento]
```

Regras (constantes no topo do arquivo, para calibrar com os dados reais):
- Ignorar prints e fotos com `quando=None`.
- Casa do ano: célula de 0,1 grau com mais **dias distintos** de foto no ano; ano sem GPS herda o anterior.
- Viagem: fotos a mais de 80 km da casa do ano, intervalo de até 36 h entre elas, mínimo de 8. Fotos sem GPS dentro do período entram na viagem.
- O resto é agrupado por dia, com virada às 4h da manhã.
- O dia vira momento com qualquer um: PICO (≥15 fotos e ≥3x a mediana dos dias com foto); DATA ou ANIVERSARIO (≥3 fotos; aniversário vem de `Pessoa.nascimento`); FERIADO (24, 25 e 31/12 e 01/01, ≥3 fotos); FAVORITAS (≥2).
- Nota: `log2(n) + 4*DATA + 3*ANIVERSARIO + 3*VIAGEM + 1*FERIADO + min(favoritas, 5) + 0,5*min(pessoas frequentes, 6)`. Pessoas frequentes: as 10 que aparecem em mais dias distintos na conta, tenham nome ou não. Ordem decrescente, sem limite de quantidade.
- Título: nome da data; ou "Aniversário de X"; ou "Viagem: cidade mais frequente"; ou "Natal"/"Ano Novo"; senão cidade mais frequente; sem cidade, a data.

- [ ] Testes, um por regra, com fotos geradas por uma função auxiliar `foto(...)`:
  - `test_viagem_de_tres_dias_vira_um_momento`
  - `test_mudanca_de_cidade_nao_vira_viagem`: casa A em 2020, casa B em 2021, nenhum motivo VIAGEM.
  - `test_festa_que_passa_da_meia_noite_e_um_momento`: fotos 22h e 2h.
  - `test_pico_e_dia_comum`: dia com 30 fotos entra, dia com 4 não.
  - `test_aniversario_da_pessoa_e_data_informada`: títulos e motivos exatos.
  - `test_foto_sem_gps_entra_em_dia_e_em_viagem`
  - `test_foto_sem_data_fica_fora`
  - `test_ordem_por_nota_e_id_estavel`
- [ ] Ver falhar; implementar; validar; commit `feat: detecção de momentos`.

### Tarefa 4: qualidade e escolha das 4

**Files:** Create `src/parede/{qualidade,selecao}.py`; Test `tests/test_selecao.py`

**Interfaces, Consumes:** `Foto`. **Produces:**

```python
@dataclass(frozen=True)
class Qualidade: nitidez: float; exposicao: float; dhash: int   # nitidez e exposição em 0..1
class Tipo(StrEnum): GRUPO; RETRATO; LUGAR; DETALHE
@dataclass(frozen=True)
class Escolha: escolhidas: tuple[str, ...]; reservas: tuple[str, ...]

def medir(previa: bytes) -> Qualidade
def classificar(foto: Foto, ordem_lugar: list[str], ordem_detalhe: list[str]) -> Tipo
def escolher(fotos: list[Foto], q: dict[str, Qualidade], tipos: dict[str, Tipo],
             importantes: set[str], n: int = 4, reservas: int = 8) -> Escolha
```

- `medir`: prévia em cinza com lado maior de 1024; nitidez = variância do Laplaciano dividida por 500, limitada a 1; exposição = 1 menos a fração de pixels abaixo de 10 ou acima de 245; dHash de 64 bits.
- `classificar`: 3 ou mais pessoas GRUPO; 1 ou 2 RETRATO; nenhuma: a lista em que aparece mais acima decide LUGAR ou DETALHE (empate ou ausente: LUGAR). As listas vêm de `Immich.buscar` com "paisagem ou lugar" e "detalhe de comida ou objeto", no período do momento.
- Eliminar: lado menor abaixo de 622 px (200 dpi), nitidez < 0,1, exposição < 0,5, prints. Favorita só é eliminada pela resolução.
- Repetidas (mesmo `duplicata_id` ou distância de dHash ≤ 10): fica a de maior nota.
- Nota: `3*favorita + 1*(pessoa importante) + nitidez + exposicao`. Importante = pessoa favorita no Immich ou entre as 10 que aparecem em mais dias, tenha nome ou não.
- Escolha gulosa: a cada passo, maior nota com -1,5 por foto já escolhida do mesmo tipo e -1 se estiver a menos de 10 min de uma escolhida.

- [ ] Testes:
  - `test_medir_distingue_nitida_de_borrada`: xadrez gerado e o mesmo com desfoque.
  - `test_repetidas_deixam_so_uma`
  - `test_varia_os_tipos`: 10 de grupo e 1 de cada outro tipo → os 4 tipos aparecem.
  - `test_favorita_borrada_continua` e `test_favorita_pequena_sai`
  - `test_menos_de_quatro_boas_nao_completa`: 2 boas e 5 borradas → 2 escolhidas.
- [ ] Ver falhar; implementar; validar; commit `feat: seleção das melhores fotos`.

### Tarefa 5: Polaroid

**Files:** Create `src/parede/polaroid.py`, `src/parede/fontes/` (fonte manuscrita de licença OFL, com o arquivo da licença); Test `tests/test_polaroid.py`

**Interfaces, Consumes:** `Foto`, `Rosto`. **Produces:**

```python
@dataclass(frozen=True)
class Corte: x: float; y: float; lado: float     # x, y do canto em frações; lado em fração do lado menor
def corte_padrao(largura: int, altura: int, rostos: list[Rosto]) -> Corte
def local_sugerido(foto: Foto, vizinhas: list[Foto]) -> str | None
def legenda(foto: Foto, local: str | None) -> str        # texto inicial, editável na revisão
def montar(imagem: Path, corte: Corte, texto: str, destino: Path) -> None  # JPEG 95, 300 dpi
```

- [ ] Testes:
  - `test_tamanho_e_dpi`: saída 1039x1264, dpi 300, imagem de 933 px com margem branca de 53 px no topo e nas laterais.
  - `test_local_sugerido`: com cidade, `"Praia do Forte, Bahia"`; sem cidade, o da foto vizinha mais próxima no tempo, até 3 h; sem vizinha, `None`.
  - `test_legenda`: `"Praia do Forte, Bahia · 14 jan 2023"`; com `local=None`, `"14 jan 2023"`.
  - `test_corte_mantem_rostos`: rosto na ponta de uma foto 4:3 fica dentro do quadrado; sem rosto, corte central.
  - `test_respeita_orientacao_exif`
  - `test_legenda_longa_encolhe`: 60 caracteres cabem na largura da imagem.
  - `test_heic_abre`: arquivo gerado no teste com pillow-heif.
- [ ] Ver falhar; implementar; validar; commit `feat: moldura Polaroid com data e local`.

### Tarefa 6A: página de revisão pelo celular

Construída em paralelo às Tarefas 2 a 5: não importa `banco`, `momentos`, `selecao` nem `polaroid`.

**Files:** Create `src/parede/{revisao,web}.py`, `src/parede/templates/{base,lista,momento}.html`, `src/parede/static/{app.css,app.js}`; Modify `pyproject.toml`, `uv.lock`; Test `tests/test_web.py`

**Interfaces, Produces:**

```python
class Estado(StrEnum): NOVO = "novo"; APROVADO = "aprovado"; DESCARTADO = "descartado"
CorteXYL = tuple[float, float, float]        # x, y (canto, frações da largura e da altura), lado (fração do lado menor)
@dataclass(frozen=True)
class Revisao:
    id: str; titulo: str; inicio: datetime; fim: datetime
    motivos: tuple[str, ...]; nota: float; total_fotos: int
    estado: Estado; editado: bool
    escolhidas: tuple[str, ...]; reservas: tuple[str, ...]
    legendas: dict[str, str]; cortes: dict[str, CorteXYL]   # para escolhidas e reservas; legenda = texto final livre
    sem_local: tuple[str, ...]                              # fotos sem local e com legenda ainda não editada
    repetido_em: str | None
class Repositorio(Protocol):
    def revisoes(self) -> list[Revisao]: ...
    def revisao(self, id: str) -> Revisao | None: ...
    def salvar_revisao(self, revisao: Revisao) -> None: ...
    def foto(self, id: str) -> Foto | None: ...
class Imagens(Protocol):
    def previa(self, foto_id: str) -> bytes: ...                                  # foto inteira
    def polaroid(self, foto_id: str, corte: CorteXYL, legenda: str) -> bytes: ...  # igual à impressão
# revisao.py, funções puras que devolvem uma Revisao nova com editado=True:
def trocar(r: Revisao, sai: str, entra: str) -> Revisao     # troca de lugar entre escolhidas e reservas
def tirar(r: Revisao, foto_id: str) -> Revisao              # escolhida vai para o começo das reservas
def incluir(r: Revisao, foto_id: str) -> Revisao            # reserva vai para o fim das escolhidas
def editar_legenda(r: Revisao, foto_id: str, texto: str) -> Revisao   # também tira de sem_local
def editar_titulo(r: Revisao, titulo: str) -> Revisao
def ajustar_corte(r: Revisao, foto: Foto, corte: CorteXYL) -> Revisao   # precisa das medidas: lado é fração do lado MENOR
def mudar_estado(r: Revisao, estado: Estado) -> Revisao
# web.py
def criar_app(repo: Repositorio, imagens: Imagens) -> FastAPI
```

Rotas: `GET /` (filtro `?estado=`), `GET /momento/{id}`, `GET /foto/{foto_id}`, `GET /polaroid/{id}/{foto_id}`, e `POST /momento/{id}/{estado|titulo|trocar|tirar|incluir|legenda|corte}` com JSON, que responde a revisão atualizada em JSON.

- Sem login (decisão do Joel), na rede local, porta 8090. Todo `POST` exige o cabeçalho `X-Parede: 1` (403 sem ele), para outro site aberto no celular não conseguir alterar a revisão.
- `GET /foto` e `/polaroid` só servem fotos que estão em alguma revisão.
- Lista: cartões com capa, título, período, motivos, total de fotos, "também na conta de X", "falta local"; filtros Novos, Aprovados, Descartados e Todos com contagem; botões Aprovar e Descartar sem abrir o momento.
- Momento: Polaroids escolhidas uma embaixo da outra (duas colunas a partir de 700 px); em cada uma, texto editável de até duas linhas, Trocar, Tirar e Ajustar corte. Reservas em tira horizontal. Aviso "resolução baixa para impressão" quando o quadrado do corte tiver menos de 933 px na foto original. Barra fixa embaixo com Aprovar, Descartar e o próximo momento.
- Corte: a foto inteira com um quadrado arrastável com o dedo e um controle de tamanho.
- Visual: fundo de parede em tom claro e quente, Polaroids brancas com sombra leve, texto do sistema na interface e Caveat só nos títulos dos momentos. Alvos de toque de pelo menos 44 px, tema claro único, sem biblioteca externa nem recurso da internet.

- [ ] Testes: `test_trocar_foto`, `test_tirar_e_incluir`, `test_aprovar_e_descartar`, `test_editar_legenda` (persiste no repositório), `test_legenda_editada_aparece_na_previa` (texto novo chega em `Imagens.polaroid`), `test_legenda_com_html_sai_escapada`, `test_sem_local_e_destacado_ate_editar`, `test_post_sem_cabecalho_da_403`, `test_foto_fora_das_revisoes_da_404`, `test_aviso_de_resolucao`.
- [ ] Validar; commit `feat: página de revisão pelo celular`; captura de tela em largura de celular com dados sintéticos.

### Tarefa 6B: análise

**Files:** Create `src/parede/analise.py`; Modify `src/parede/banco.py`; Test `tests/test_analise.py`

**Interfaces, Produces:** `Banco` passa a cumprir `Repositorio` e guarda `Qualidade` por foto.

```python
class ImagensImmich:   # cumpre Imagens; previa vem do Immich com cache em dados/<conta>/previas/
def analisar(immich: Immich, banco: Banco, datas: list[DataEspecial], outros: dict[str, Banco]) -> int
```

- Só mede foto nova. Baixa prévias com no máximo 4 simultâneas. Tira os prints antes de `detectar` e `escolher`.
- Preenche legenda (`local_sugerido` + `legenda`) e corte (`corte_padrao`) de escolhidas e reservas.
- Repetido em outra conta: período sobreposto e mesma cidade mais frequente, ou algum `checksum` igual.
- [ ] Testes: `test_reanalisar_preserva_revisao` (aprovado, descartado ou editado mantém estado, título, fotos, legendas e cortes), `test_segunda_analise_nao_mede_de_novo`, `test_marca_repetido_em_outra_conta`, `test_falha_em_uma_previa_nao_para_a_analise`.
- [ ] Validar; commit `feat: análise dos momentos`.

---

### Tarefa 7: entrega, comandos e uso

**Files:** Create `src/parede/{entrega,cli}.py`, `README.md`; Test `tests/test_entrega.py`, `tests/test_cli.py`

**Interfaces, Produces:**

```python
def entregar(immich: Immich, banco: Banco, pasta: Path, album: str = "Parede") -> ResumoEntrega
# ResumoEntrega: fotos, polaroids, sobras_no_album, falhas
```

Comandos: `uv run parede <coletar|analisar|revisar|entregar> --conta <joel|esposa>`.

- Só momentos aprovados, com as legendas da revisão. Se houver foto aprovada em `sem_local`, avisar quais e parar; `--mesmo-sem-local` segue assim mesmo. Saída: `dados/<conta>/entrega/originais/` e `.../polaroids/`, com nomes `AAAA-MM-DD_titulo_N.ext`.
- Álbum existente é reaproveitado e só recebe as que faltam. Foto que saiu da seleção continua no álbum (a chave não remove) e é listada em `sobras_no_album`.
- Repetido em outra conta: entregar só se o Joel aprovou; o resumo avisa.
- README: criar a chave (com as permissões), preencher `.env` e `datas.toml`, os quatro comandos, e repetir para a segunda conta.

- [ ] Testes:
  - `test_entrega_so_aprovados`
  - `test_polaroid_usa_legenda_editada`
  - `test_para_se_faltar_local` e `test_mesmo_sem_local_segue`
  - `test_rodar_duas_vezes_nao_duplica`: álbum e pastas iguais.
  - `test_falha_em_uma_foto_nao_para_as_outras`: aparece em `falhas` e o comando sai com código 1.
  - `test_nenhuma_chamada_delete`: o transporte falso reprova qualquer `DELETE`.
  - `test_conta_desconhecida`: mensagem clara e código 2.
- [ ] Ver falhar; implementar; validar; commit `feat: entrega e comandos`.

## Aceite com dados reais (Claude direto, sem worker)

- [ ] Joel cria a chave e a coloca em `~/code/parede-memorias/.env`.
- [ ] `coletar`: conferir que o total bate com as 8.908 fotos da conta e quantas ficaram sem data.
- [ ] `analisar`: mostrar ao Joel a quantidade de momentos e os 20 primeiros; ajustar as constantes da Tarefa 3 com a opinião dele.
- [ ] Revisar pelo celular, `entregar`, e imprimir uma Polaroid de teste antes do lote.
- [ ] Repetir na conta da esposa, com a chave criada por ela.
