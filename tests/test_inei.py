from pathlib import Path

import httpx
import openpyxl
import polars as pl
import pytest
from conftest import write_inei_workbook

from perusalud import (
    SchemaError,
    download_inei_population,
    find_inei_population_url,
    read_inei_population,
)


def test_read_long_format(inei_xlsx: Path) -> None:
    out = read_inei_population(inei_xlsx)
    assert out.columns == [
        "ubigeo",
        "nivel",
        "nombre",
        "nombre_raw",
        "year",
        "poblacion",
        "nota",
    ]
    assert out.schema["year"] == pl.Int16
    assert out.schema["poblacion"] == pl.Int64
    assert out.height == 12 * 3
    assert out["ubigeo"].str.len_chars().unique().to_list() == [6]
    assert sorted(out["year"].unique().to_list()) == [2018, 2019, 2020]
    counts = dict(out.group_by("nivel").len().iter_rows())
    assert counts == {
        "nacional": 3,
        "departamento": 9,
        "provincia": 9,
        "distrito": 15,
    }


def test_names_and_integer_ubigeo(inei_xlsx: Path) -> None:
    out = read_inei_population(inei_xlsx).filter(pl.col("ubigeo") == "010102")
    assert out["nombre"].unique().to_list() == ["SAN JOSÉ DE LOURDES"]
    assert out["nombre_raw"].unique().to_list() == ["SAN JOSÉ DE LOURDES 18/"]
    assert out.sort("year")["poblacion"].to_list() == [100, 110, 121]


def test_placeholders_become_notes(inei_xlsx: Path) -> None:
    out = (
        read_inei_population(inei_xlsx)
        .filter(pl.col("ubigeo") == "150102")
        .sort("year")
    )
    assert out["poblacion"].to_list() == [None, 55, 60]
    assert out["nota"].to_list() == ["Distrito creado en 2019", None, None]


def test_districts_sum_to_national(inei_xlsx: Path) -> None:
    out = read_inei_population(inei_xlsx)
    districts = (
        out.filter(pl.col("nivel") == "distrito")
        .group_by("year")
        .agg(pl.col("poblacion").sum())
        .sort("year")
    )
    assert districts["poblacion"].to_list() == [950, 1100, 1210]
    assert out.filter(pl.col("nivel") == "nacional").sort("year")[
        "poblacion"
    ].to_list() == [1000, 1100, 1210]


def test_header_found_by_content(tmp_path: Path) -> None:
    shifted = read_inei_population(write_inei_workbook(tmp_path / "a.xlsx", 4))
    base = read_inei_population(write_inei_workbook(tmp_path / "b.xlsx", 1))
    assert shifted.equals(base)


def test_missing_header_raises(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    workbook.active.append(["CODIGO", "Nombre", 2018])
    workbook.active.append(["010101", "X", 1])
    path = tmp_path / "bad.xlsx"
    workbook.save(path)
    with pytest.raises(SchemaError, match="UBIGEO"):
        read_inei_population(path)


def test_repeated_ubigeo_raises(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["UBIGEO", "Departamento, provincia y distrito"])
    sheet.append([None, None, 2018])
    sheet.append(["010101", "A", 1])
    sheet.append(["010101", "A", 1])
    path = tmp_path / "dup.xlsx"
    workbook.save(path)
    with pytest.raises(ValueError, match="repeated"):
        read_inei_population(path)


def test_find_url_resolves_and_unescapes() -> None:
    html = """
    <a href="/institucion/inei/otro">otro</a>
    <a class="btn" href="https://cdn.gob.pe/file/1/Pob.xlsx?v=1&amp;x=2">
    Descargar</a>
    """
    url = find_inei_population_url(html)
    assert url == "https://cdn.gob.pe/file/1/Pob.xlsx?v=1&x=2"
    relative = find_inei_population_url(
        "<a href='/uploads/file.XLSX'>x</a>",
        base_url="https://www.gob.pe/institucion/inei/page",
    )
    assert relative == "https://www.gob.pe/uploads/file.XLSX"


def test_find_url_without_link_raises() -> None:
    with pytest.raises(ValueError, match="No .xlsx link"):
        find_inei_population_url("<a href='file.pdf'>pdf</a>")


def test_download_uses_mocked_transport(tmp_path: Path, inei_xlsx: Path) -> None:
    payload = inei_xlsx.read_bytes()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path.endswith(".xlsx"):
            return httpx.Response(200, content=payload)
        return httpx.Response(
            200,
            text='<a href="/uploads/document/file/9/Poblaci%C3%B3n%202018.xlsx">x</a>',
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = download_inei_population(
        tmp_path / "out",
        page_url="https://www.gob.pe/page",
        client=client,
    )
    assert target.name == "Población 2018.xlsx"
    assert target.read_bytes() == payload
    assert seen[0] == "https://www.gob.pe/page"
    assert read_inei_population(target).height == 36


def test_download_raises_on_http_error(tmp_path: Path) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    )
    with pytest.raises(httpx.HTTPStatusError):
        download_inei_population(tmp_path, page_url="https://x.test/p", client=client)


def test_population_tolerates_separators_and_near_integers() -> None:
    from perusalud.inei import _as_population

    assert _as_population("1,234,567") == (1234567, None)
    assert _as_population("1 234") == (1234, None)
    assert _as_population("1\u00a0234") == (1234, None)
    assert _as_population(1234.0000001) == (1234, None)
    assert _as_population(1233.9999999) == (1234, None)
    assert _as_population(1234.5) == (None, "1234.5")
    assert _as_population("12,34") == (None, "12,34")
    assert _as_population("Distrito creado en 2021") == (
        None,
        "Distrito creado en 2021",
    )


def test_download_with_name(tmp_path: Path, inei_xlsx: Path) -> None:
    payload = inei_xlsx.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".xlsx"):
            return httpx.Response(200, content=payload)
        return httpx.Response(200, text='<a href="/uploads/Pob%202018.xlsx">x</a>')

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = download_inei_population(
        tmp_path,
        page_url="https://www.gob.pe/page",
        client=client,
        name="poblacion.xlsx",
    )
    assert target == tmp_path / "poblacion.xlsx"
    assert target.read_bytes() == payload
    with pytest.raises(ValueError, match="file name"):
        download_inei_population(
            tmp_path,
            page_url="https://www.gob.pe/page",
            client=client,
            name="sub/poblacion.xlsx",
        )
