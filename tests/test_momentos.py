from datetime import date, datetime, timedelta

from parede.momentos import Motivo, detectar
from parede.tipos import DataEspecial, Foto, Pessoa


def foto(
    id: str = "f1",
    *,
    nome_arquivo: str = "foto.jpg",
    quando: datetime | None = None,
    largura: int = 1000,
    altura: int = 1000,
    favorita: bool = False,
    lat: float | None = None,
    lon: float | None = None,
    cidade: str | None = None,
    pessoas: tuple[str, ...] = (),
    checksum: str = "abc",
    duplicata_id: str | None = None,
) -> Foto:
    return Foto(
        id=id,
        nome_arquivo=nome_arquivo,
        quando=quando,
        largura=largura,
        altura=altura,
        favorita=favorita,
        lat=lat,
        lon=lon,
        cidade=cidade,
        estado=None,
        pais=None,
        camera=None,
        duplicata_id=duplicata_id,
        checksum=checksum,
        pessoas=pessoas,
    )


def _ids(momentos) -> list[str]:
    return sorted(fid for m in momentos for fid in m.fotos)


def test_viagem_de_tres_dias_vira_um_momento() -> None:
    fotos: list[Foto] = []
    # Casa de São Paulo estabelece a casa de 2023
    for i in range(5):
        fotos.append(
            foto(
                id=f"casa-{i}",
                quando=datetime(2023, 1, i + 1, 12, 0),
                lat=-23.5,
                lon=-46.6,
            )
        )
    # Viagem ao Rio (>80 km de casa), 3 dias, 8 fotos, gaps < 36 h
    for i, (dia, hora) in enumerate(
        [(1, 10), (1, 14), (2, 9), (2, 13), (2, 17), (3, 8), (3, 12), (3, 16)]
    ):
        fotos.append(
            foto(
                id=f"rio-{i}",
                quando=datetime(2023, 6, dia, hora, 0),
                lat=-22.9,
                lon=-43.2,
            )
        )

    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert len(viagens[0].fotos) == 8
    assert "rio-0" in viagens[0].fotos


def test_mudanca_de_cidade_nao_vira_viagem() -> None:
    fotos: list[Foto] = []
    for i in range(10):
        fotos.append(
            foto(id=f"a-{i}", quando=datetime(2020, 6, i + 1, 12, 0), lat=-23.5, lon=-46.6)
        )
    for i in range(10):
        fotos.append(
            foto(id=f"b-{i}", quando=datetime(2021, 6, i + 1, 12, 0), lat=-22.9, lon=-43.2)
        )

    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 0


def test_festa_que_passa_da_meia_noite_e_um_momento() -> None:
    fotos = [
        foto(id="f1", quando=datetime(2023, 1, 15, 22, 0), favorita=True),
        foto(id="f2", quando=datetime(2023, 1, 16, 2, 0), favorita=True),
    ]
    momentos = detectar(fotos, [], [])
    assert len(momentos) == 1
    assert momentos[0].id == "2023-01-15-dia"
    assert Motivo.FAVORITAS in momentos[0].motivos


def test_pico_e_dia_comum() -> None:
    fotos: list[Foto] = []
    for i in range(30):
        fotos.append(
            foto(id=f"pico-{i}", quando=datetime(2023, 5, 1, 12, 0) + timedelta(minutes=i))
        )
    for dia in (2, 3, 4):
        for i in range(4):
            fotos.append(
                foto(
                    id=f"comum-{dia}-{i}",
                    quando=datetime(2023, 5, dia, 12, 0) + timedelta(minutes=i),
                )
            )

    momentos = detectar(fotos, [], [])
    picos = [m for m in momentos if Motivo.PICO in m.motivos]
    assert len(picos) == 1
    assert picos[0].id == "2023-05-01-dia"
    assert not any(m.id == "2023-05-02-dia" for m in momentos)


def test_aniversario_da_pessoa_e_data_informada() -> None:
    pessoa = Pessoa(id="p1", nome="Maria", nascimento=date(1990, 5, 20), favorita=False)
    datas = [DataEspecial(nome="Festa Junina", dia=20, mes=5, ano=None)]
    fotos = [
        foto(id=f"f{i}", quando=datetime(2023, 5, 20, 12, 0), pessoas=("p1",))
        for i in range(3)
    ]
    momentos = detectar(fotos, [pessoa], datas)
    assert len(momentos) == 1
    m = momentos[0]
    assert Motivo.DATA in m.motivos
    assert Motivo.ANIVERSARIO in m.motivos
    assert m.titulo == "Aniversário de Maria"


def test_aniversario_29_02_vira_28_02_em_ano_nao_bissexto() -> None:
    pessoa = Pessoa(id="p1", nome="Maria", nascimento=date(2000, 2, 29), favorita=False)
    fotos = [
        foto(id=f"f{i}", quando=datetime(2023, 2, 28, 12, 0), pessoas=("p1",))
        for i in range(3)
    ]
    momentos = detectar(fotos, [pessoa], [])
    assert len(momentos) == 1
    m = momentos[0]
    assert Motivo.ANIVERSARIO in m.motivos
    assert m.titulo == "Aniversário de Maria"


def test_aniversario_29_02_nao_vale_em_28_02_de_ano_bissexto() -> None:
    pessoa = Pessoa(id="p1", nome="Maria", nascimento=date(2000, 2, 29), favorita=False)
    fotos = [
        foto(id=f"f{i}", quando=datetime(2024, 2, 28, 12, 0), pessoas=("p1",))
        for i in range(3)
    ]
    momentos = detectar(fotos, [pessoa], [])
    assert momentos == []


def test_foto_sem_gps_entra_em_dia_e_em_viagem() -> None:
    fotos: list[Foto] = []
    for i in range(5):
        fotos.append(
            foto(
                id=f"casa-{i}",
                quando=datetime(2023, 1, i + 1, 12, 0),
                lat=-23.5,
                lon=-46.6,
            )
        )
    for i, (dia, hora) in enumerate(
        [(1, 10), (1, 14), (2, 9), (2, 13), (2, 17), (3, 8), (3, 12), (3, 16)]
    ):
        fotos.append(
            foto(
                id=f"rio-{i}",
                quando=datetime(2023, 6, dia, hora, 0),
                lat=-22.9,
                lon=-43.2,
            )
        )
    # Foto sem GPS dentro do período da viagem
    fotos.append(foto(id="sem-gps-viagem", quando=datetime(2023, 6, 2, 12, 0)))
    # Duas fotos sem GPS no mesmo dia, favoritas -> momento de dia
    fotos.append(foto(id="sem-gps-dia", quando=datetime(2023, 7, 1, 12, 0), favorita=True))
    fotos.append(foto(id="sem-gps-dia-2", quando=datetime(2023, 7, 1, 14, 0), favorita=True))

    momentos = detectar(fotos, [], [])
    ids_todos = _ids(momentos)
    assert "sem-gps-viagem" in ids_todos
    assert "sem-gps-dia" in ids_todos
    assert "sem-gps-dia-2" in ids_todos


def test_foto_sem_data_fica_fora() -> None:
    fotos = [
        foto(id="sem-data", quando=None),
        foto(id="com-data", quando=datetime(2023, 1, 1, 12, 0), favorita=True),
        foto(id="com-data-2", quando=datetime(2023, 1, 1, 14, 0), favorita=True),
    ]
    momentos = detectar(fotos, [], [])
    ids_todos = _ids(momentos)
    assert "sem-data" not in ids_todos
    assert "com-data" in ids_todos


def test_ordem_por_nota_e_id_estavel() -> None:
    fotos: list[Foto] = []
    for i in range(20):
        fotos.append(
            foto(
                id=f"alta-{i}",
                quando=datetime(2023, 1, 1, 10, 0) + timedelta(minutes=i),
                favorita=True,
            )
        )
    for i in range(3):
        fotos.append(
            foto(
                id=f"baixa-{i}",
                quando=datetime(2023, 1, 2, 10, 0) + timedelta(minutes=i),
                favorita=i < 2,
            )
        )

    momentos = detectar(fotos, [], [])
    assert len(momentos) == 2
    assert momentos[0].nota > momentos[1].nota
    assert momentos[0].id == "2023-01-01-dia"
