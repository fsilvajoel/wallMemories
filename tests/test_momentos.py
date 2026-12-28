from datetime import date, datetime, timedelta

from parede.momentos import Motivo, detectar, pessoas_frequentes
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
    # DATA tem prioridade sobre ANIVERSARIO no título
    assert m.titulo == "Festa Junina"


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


def test_dois_aniversariantes_mesmo_dia() -> None:
    pessoas = [
        Pessoa(id="a", nome="Ana", nascimento=date(1990, 5, 20), favorita=False),
        Pessoa(id="b", nome="Bia", nascimento=date(1985, 5, 20), favorita=False),
    ]
    fotos = [
        foto(id=f"f{i}", quando=datetime(2023, 5, 20, 12, 0), pessoas=("a", "b"))
        for i in range(3)
    ]
    momentos = detectar(fotos, pessoas, [])
    assert len(momentos) == 1
    assert momentos[0].titulo == "Aniversário de Ana e Bia"


def test_feriado_titulo_sem_cidade() -> None:
    fotos = [
        foto(
            id=f"f{i}",
            quando=datetime(2023, 12, 25, 12, 0) + timedelta(minutes=i),
            cidade="Rio",
            favorita=True,
        )
        for i in range(3)
    ]
    momentos = detectar(fotos, [], [])
    assert len(momentos) == 1
    assert Motivo.FERIADO in momentos[0].motivos
    assert momentos[0].titulo == "Natal"


def test_viagem_titulo_cidade_mais_frequente() -> None:
    fotos: list[Foto] = []
    for i in range(5):
        fotos.append(
            foto(
                id=f"casa-{i}",
                quando=datetime(2023, 1, i + 1, 12, 0),
                cidade="São Paulo",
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
                cidade="Rio de Janeiro",
                lat=-22.9,
                lon=-43.2,
            )
        )
    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert viagens[0].titulo == "Viagem: Rio de Janeiro"


def _casas_anos(fotos: list[Foto], anos: range, cidade: str, lat: float, lon: float) -> None:
    for ano in anos:
        for i in range(12):
            fotos.append(
                foto(
                    id=f"casa-{ano}-{i}",
                    quando=datetime(ano, 1, i + 1, 12, 0),
                    cidade=cidade,
                    lat=lat,
                    lon=lon,
                )
            )


def _viagem_feriado(
    fotos: list[Foto],
    datas_horas: list[tuple[int, int, int, int]],
    cidade: str,
    lat: float,
    lon: float,
    casa_anos: range,
) -> None:
    _casas_anos(fotos, casa_anos, "São Paulo", -23.5, -46.6)
    for i, (ano, mes, dia, hora) in enumerate(datas_horas):
        fotos.append(
            foto(
                id=f"v{i}",
                quando=datetime(ano, mes, dia, hora, 0),
                cidade=cidade,
                lat=lat,
                lon=lon,
            )
        )


def test_viagem_natal_titulo() -> None:
    fotos: list[Foto] = []
    # 8 fotos entre 24/12 e 25/12 (gaps <= 36 h), casa de SP com mais dias distintos em 2023
    _viagem_feriado(
        fotos,
        [
            (2023, 12, 24, 10), (2023, 12, 24, 13), (2023, 12, 24, 16),
            (2023, 12, 24, 19), (2023, 12, 24, 22), (2023, 12, 25, 1),
            (2023, 12, 25, 4), (2023, 12, 25, 7),
        ],
        "Rio de Janeiro",
        -22.9,
        -43.2,
        range(2023, 2024),
    )
    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert viagens[0].titulo == "Natal em Rio de Janeiro"


def test_viagem_ano_novo_titulo() -> None:
    fotos: list[Foto] = []
    _viagem_feriado(
        fotos,
        [
            (2023, 12, 31, 10), (2023, 12, 31, 13), (2023, 12, 31, 16),
            (2023, 12, 31, 19), (2023, 12, 31, 22), (2024, 1, 1, 1),
            (2024, 1, 1, 4), (2024, 1, 1, 7),
        ],
        "Rio de Janeiro",
        -22.9,
        -43.2,
        range(2023, 2025),
    )
    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert viagens[0].titulo == "Ano Novo em Rio de Janeiro"


def test_viagem_natal_e_ano_novo_vence_quem_tem_mais_fotos() -> None:
    fotos: list[Foto] = []
    # Natal vence: 3 fotos em 25/12 contra 2 em Ano Novo (31/12 e 01/01)
    _viagem_feriado(
        fotos,
        [
            (2023, 12, 25, 10), (2023, 12, 25, 12), (2023, 12, 25, 15),
            (2023, 12, 26, 10), (2023, 12, 27, 10), (2023, 12, 28, 10),
            (2023, 12, 29, 10), (2023, 12, 30, 10), (2023, 12, 31, 10),
            (2024, 1, 1, 10),
        ],
        "Rio de Janeiro",
        -22.9,
        -43.2,
        range(2023, 2025),
    )
    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert viagens[0].titulo == "Natal em Rio de Janeiro"


def test_viagem_sem_cidade_titulo_viagem() -> None:
    fotos: list[Foto] = []
    for i in range(5):
        fotos.append(
            foto(id=f"casa-{i}", quando=datetime(2023, 1, i + 1, 12, 0), lat=-23.5, lon=-46.6)
        )
    for i, (dia, hora) in enumerate([(1, 10), (1, 14), (2, 9), (2, 13), (2, 17), (3, 8), (3, 12), (3, 16)]):
        fotos.append(
            foto(id=f"rio-{i}", quando=datetime(2023, 6, dia, hora, 0), lat=-22.9, lon=-43.2)
        )
    momentos = detectar(fotos, [], [])
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert viagens[0].titulo == "Viagem"


def test_titulo_sem_cidade_usa_data_legivel() -> None:
    fotos = [
        foto(
            id=f"f{i}",
            quando=datetime(2023, 1, 14, 12, 0) + timedelta(minutes=i),
            favorita=True,
        )
        for i in range(2)
    ]
    momentos = detectar(fotos, [], [])
    assert len(momentos) == 1
    assert momentos[0].titulo == "14 jan 2023"


def test_viagem_data_no_terceiro_dia() -> None:
    fotos: list[Foto] = []
    for i in range(5):
        fotos.append(
            foto(id=f"casa-{i}", quando=datetime(2023, 1, i + 1, 12, 0), lat=-23.5, lon=-46.6)
        )
    datas = [DataEspecial(nome="Aniversário da Rio", dia=3, mes=6, ano=None)]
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
    momentos = detectar(fotos, [], datas)
    viagens = [m for m in momentos if Motivo.VIAGEM in m.motivos]
    assert len(viagens) == 1
    assert Motivo.DATA in viagens[0].motivos
    assert viagens[0].titulo == "Aniversário da Rio"


def test_pessoas_frequentes_conta_ids_sem_estarem_na_lista() -> None:
    fotos = [
        foto(id="f1", quando=datetime(2023, 1, 1, 12, 0), pessoas=("x", "y")),
        foto(id="f2", quando=datetime(2023, 1, 2, 12, 0), pessoas=("x",)),
        foto(id="f3", quando=datetime(2023, 1, 3, 12, 0), pessoas=("y", "z")),
    ]
    assert pessoas_frequentes(fotos) == ["x", "y", "z"]


def test_pessoas_frequentes_lista_pessoas_vazia() -> None:
    fotos = [
        foto(id="f1", quando=datetime(2023, 1, 1, 12, 0), pessoas=("x", "y")),
        foto(id="f2", quando=datetime(2023, 1, 2, 12, 0), pessoas=("x",)),
    ]
    assert pessoas_frequentes(fotos) == ["x", "y"]


def test_pessoas_frequentes_virada_4h() -> None:
    fotos = [
        foto(id="f1", quando=datetime(2023, 1, 1, 23, 0), pessoas=("x",)),
        foto(id="f2", quando=datetime(2023, 1, 2, 3, 0), pessoas=("x",)),
        foto(id="f3", quando=datetime(2023, 1, 2, 5, 0), pessoas=("y",)),
        foto(id="f4", quando=datetime(2023, 1, 3, 5, 0), pessoas=("y",)),
    ]
    # x ficou no mesmo dia com a virada (01-01); y tem 2 dias distintos
    assert pessoas_frequentes(fotos) == ["y", "x"]


def test_pessoas_frequentes_limite() -> None:
    fotos = [
        foto(id=f"f{i}", quando=datetime(2023, 1, 1, 12, 0), pessoas=(f"p{i}",))
        for i in range(5)
    ]
    assert pessoas_frequentes(fotos, limite=2) == ["p0", "p1"]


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
