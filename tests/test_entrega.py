from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image

from parede.banco import Banco
from parede.entrega import ResumoEntrega, entregar
from parede.revisao import Estado, Revisao
from parede.tipos import Conta, Foto

CONTA = Conta(
    nome="joel",
    url="http://immich.local:2283",
    chave="chave-sintetica-joel",
    pasta=Path("dados/joel"),
)


def _foto(
    id_foto: str,
    *,
    quando: datetime | None = None,
    favorita: bool = False,
    cidade: str | None = None,
    nome_arquivo: str | None = None,
    largura: int = 2000,
    altura: int = 1500,
    checksum: str = "soma",
) -> Foto:
    return Foto(
        id=id_foto,
        nome_arquivo=nome_arquivo or f"{id_foto}.jpg",
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=favorita,
        lat=None,
        lon=None,
        cidade=cidade,
        estado=None,
        pais=None,
        camera="Camera",
        duplicata_id=None,
        checksum=checksum,
        pessoas=(),
    )


def _imagem_valida(caminho: Path) -> None:
    imagem = Image.new("RGB", (2000, 1500), (255, 0, 0))
    imagem.save(caminho, "PNG")


class ImmichFalso:
    def __init__(self) -> None:
        self.baixados: list[str] = []
        self.album_id: str | None = None
        self.ids_album: set[str] = set()
        self.adicionados: list[str] = []
        self.criou_album = False
        self.chamou_delete = False

    def achar_album(self, nome: str) -> str | None:
        return self.album_id

    def criar_album(self, nome: str) -> str:
        self.criou_album = True
        self.album_id = "album-1"
        return "album-1"

    def ids_do_album(self, album_id: str) -> set[str]:
        return set(self.ids_album)

    def adicionar_ao_album(self, album_id: str, ids: list[str]) -> None:
        self.adicionados.extend(ids)
        self.ids_album.update(ids)

    def baixar_original(self, foto_id: str, destino: Path) -> None:
        self.baixados.append(foto_id)
        if foto_id == "falha":
            from parede.immich import ErroImmich

            raise ErroImmich("boa noite")
        _imagem_valida(destino)


def _revisao(
    id: str,
    *,
    estado: Estado = Estado.APROVADO,
    escolhidas: tuple[str, ...] = ("f1",),
    reservas: tuple[str, ...] = (),
    legendas: dict[str, str] | None = None,
    cortes: dict[str, tuple[float, float, float]] | None = None,
    sem_local: tuple[str, ...] = (),
    repetido_em: str | None = None,
    inicio: datetime | None = None,
    fim: datetime | None = None,
    titulo: str = "Viagem a Sao Paulo",
) -> Revisao:
    quando = inicio or datetime(2023, 1, 14, 10, 0)
    return Revisao(
        id=id,
        titulo=titulo,
        inicio=quando,
        fim=fim or quando,
        motivos=("viagem",),
        nota=3.0,
        total_fotos=2,
        estado=estado,
        editado=False,
        escolhidas=escolhidas,
        reservas=reservas,
        legendas=legendas or {fid: "Legenda de " + fid for fid in escolhidas},
        cortes=cortes or {fid: (0.0, 0.0, 1.0) for fid in (*escolhidas, *reservas)},
        sem_local=sem_local,
        repetido_em=repetido_em,
    )


def _banco(tmp_path: Path, revisoes: list[Revisao], fotos: list[Foto]) -> Banco:
    banco = Banco(tmp_path / "parede.db")
    banco.salvar_fotos(fotos)
    for revisao in revisoes:
        banco.salvar_revisao(revisao)
    return banco


def test_entrega_so_aprovados(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando), _foto("f2", quando=quando)]
    revisoes = [
        _revisao("m1", escolhidas=("f1",)),
        _revisao("m2", estado=Estado.NOVO, escolhidas=("f2",)),
    ]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.fotos == 1
    assert resumo.polaroids == 1
    assert resumo.falhas == []
    assert (tmp_path / "entrega" / "originais").is_dir()
    originais = list((tmp_path / "entrega" / "originais").iterdir())
    assert len(originais) == 1
    assert originais[0].name.startswith("2023-01-14_")
    assert imich.baixados == ["f1"]


def test_polaroid_usa_legenda_editada(tmp_path: Path, monkeypatch) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [
        _revisao(
            "m1",
            escolhidas=("f1",),
            legendas={"f1": "Legenda editada pelo usuario"},
            cortes={"f1": (0.1, 0.2, 0.5)},
        )
    ]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    chamadas: list[object] = []

    def falso_montar(imagem, corte, texto, destino) -> None:
        chamadas.append((imagem, corte, texto, destino))
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(b"polaroid")

    import parede.entrega as entrega_mod

    monkeypatch.setattr(entrega_mod, "montar", falso_montar)

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.polaroids == 1
    assert chamadas[0][2] == "Legenda editada pelo usuario"
    corte = chamadas[0][1]
    assert (corte.x, corte.y, corte.lado) == (0.1, 0.2, 0.5)


def test_para_se_faltar_local(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [
        _revisao("m1", escolhidas=("f1",), sem_local=("f1",))
    ]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.fotos == 0
    assert resumo.polaroids == 0
    assert any("sem local" in falha for falha in resumo.falhas)
    assert not list((tmp_path / "entrega" / "originais").iterdir())


def test_mesmo_sem_local_segue(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [
        _revisao("m1", escolhidas=("f1",), sem_local=("f1",))
    ]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega", mesmo_sem_local=True)

    assert resumo.fotos == 1
    assert resumo.polaroids == 1
    assert imich.baixados == ["f1"]


def test_rodar_duas_vezes_nao_duplica(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1",))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    r1 = entregar(imich, banco, tmp_path / "entrega")
    nomes1 = sorted(p.name for p in (tmp_path / "entrega" / "originais").iterdir())

    r2 = entregar(imich, banco, tmp_path / "entrega")
    nomes2 = sorted(p.name for p in (tmp_path / "entrega" / "originais").iterdir())

    assert r1.fotos == 1 and r2.fotos == 1
    assert nomes1 == nomes2
    # original nao baixado de novo na segunda rodada
    assert imich.baixados == ["f1"]
    # album so criado uma vez
    assert imich.criou_album is True


def test_falha_em_uma_foto_nao_para_as_outras(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando), _foto("f2", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1", "f2"))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()
    tentativas: list[str] = []
    original_baixar = imich.baixar_original

    def baixar_com_falha(foto_id: str, destino: Path) -> None:
        tentativas.append(foto_id)
        if foto_id == "f2":
            from parede.immich import ErroImmich

            raise ErroImmich("erro sintetico")
        original_baixar(foto_id, destino)

    imich.baixar_original = baixar_com_falha

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.fotos == 1
    assert resumo.polaroids == 1
    assert any("f2" in falha for falha in resumo.falhas)
    assert tentativas == ["f1", "f2"]


def test_nenhuma_chamada_delete(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1",))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.fotos == 1
    assert imich.chamou_delete is False


def test_sobras_no_album(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1",))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()
    imich.album_id = "album-1"
    imich.ids_album = {"f1", "sobra-antiga"}

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert "sobra-antiga" in resumo.sobras_no_album
    assert "f1" not in resumo.sobras_no_album


def test_repetido_em_aviso(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1",), repetido_em="esposa")]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert "m1" in resumo.repetidos


def test_titulo_sem_acentos_e_limite_50(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [
        _revisao(
            "m1",
            escolhidas=("f1",),
            titulo="Acao em Sao Carlos - Esta e um título bem longo com acentos e caracteres invalidos !@#",
        )
    ]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    entregar(imich, banco, tmp_path / "entrega")

    nomes = [p.name for p in (tmp_path / "entrega" / "originais").iterdir()]
    assert len(nomes) == 1
    nome = nomes[0]
    assert nome.startswith("2023-01-14_")
    parte = nome[len("2023-01-14_"):]
    titulo_parte = parte.split("_")[0]
    assert 20 < len(titulo_parte) <= 50
    assert "Ã" not in nome and "@" not in nome and "#" not in nome
    assert ".jpg" in nome or ".png" in nome


def test_duas_fotos_nunca_mesmo_nome(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando), _foto("f2", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1", "f2"))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert resumo.fotos == 2
    nomes = [p.name for p in (tmp_path / "entrega" / "originais").iterdir()]
    assert len(nomes) == 2
    assert nomes[0] != nomes[1]


def test_entrega_retorna_tipos_corretos(tmp_path: Path) -> None:
    quando = datetime(2023, 1, 14, 10, 0)
    fotos = [_foto("f1", quando=quando)]
    revisoes = [_revisao("m1", escolhidas=("f1",))]
    banco = _banco(tmp_path, revisoes, fotos)
    imich = ImmichFalso()

    resumo = entregar(imich, banco, tmp_path / "entrega")

    assert isinstance(resumo, ResumoEntrega)
    assert isinstance(resumo.fotos, int)
    assert isinstance(resumo.polaroids, int)
    assert isinstance(resumo.sobras_no_album, list)
    assert isinstance(resumo.falhas, list)
    assert isinstance(resumo.repetidos, list)


def test_polaroid_de_original_heic_nao_e_apagada(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [_revisao("m1")], [_foto("f1", nome_arquivo="IMG_1.HEIC")])
    entregar(ImmichFalso(), banco, tmp_path / "saida", sem_album=True)
    assert [a.suffix for a in (tmp_path / "saida/originais").iterdir()] == [".HEIC"]
    assert [a.suffix for a in (tmp_path / "saida/polaroids").iterdir()] == [".jpg"]


def test_foto_trocada_baixa_o_original_novo(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [_revisao("m1")], [_foto("f1"), _foto("f2")])
    immich = ImmichFalso()
    entregar(immich, banco, tmp_path / "saida", sem_album=True)
    banco.salvar_revisao(_revisao("m1", escolhidas=("f2",)))
    entregar(immich, banco, tmp_path / "saida", sem_album=True)
    assert immich.baixados == ["f1", "f2"]
    assert len(list((tmp_path / "saida/originais").iterdir())) == 1
    assert len(list((tmp_path / "saida/polaroids").iterdir())) == 1
