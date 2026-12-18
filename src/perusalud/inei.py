import html as html_lib
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx
import openpyxl
import polars as pl

from perusalud.errors import SchemaError
from perusalud.ubigeo import ubigeo_level

INEI_POPULATION_PAGE = (
    "https://www.gob.pe/institucion/inei/informes-publicaciones/"
    "6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-"
    "segun-departamento-provincia-y-distrito-2018-2026"
)
INEI_POPULATION_COLUMNS = (
    "ubigeo",
    "nivel",
    "nombre",
    "nombre_raw",
    "year",
    "poblacion",
    "nota",
)
USER_AGENT = "perusalud/0.1"


# 1. READ THE PROJECTION WORKBOOK ----------------------------------------------


def _clean_name(name: str | None) -> str | None:
    if name is None:
        return None
    return re.sub(r"\s+\d+/\s*$", "", name).strip()


def _as_ubigeo(value: object) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value).strip()
    if re.fullmatch(r"\d{1,6}", text):
        return text.zfill(6)
    return None


def _as_population(value: object) -> tuple[int | None, str | None]:
    if value is None or isinstance(value, bool):
        return None, None
    if isinstance(value, int):
        return value, None
    if isinstance(value, float) and abs(value - round(value)) <= 1e-6:
        return int(round(value)), None
    text = str(value).strip()
    if not text:
        return None, None
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text), None
    if re.fullmatch(r"[+-]?\d{1,3}(?:[, \u00a0\u202f]\d{3})+", text):
        return int(re.sub(r"[, \u00a0\u202f]", "", text)), None
    return None, text


def _as_year(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and re.fullmatch(r"\s*\d{4}\s*", value):
        value = int(value)
    if isinstance(value, int) and 1900 <= value <= 2100:
        return value
    return None


def _find_layout(
    rows: list[tuple],
) -> tuple[int, int, int, dict[int, int]] | None:
    for i, row in enumerate(rows):
        cells = [str(c).strip().upper() if c is not None else "" for c in row]
        if "UBIGEO" not in cells:
            continue
        ubigeo_col = cells.index("UBIGEO")
        name_col = next(
            (k for k, c in enumerate(cells) if "DEPARTAMENTO" in c),
            ubigeo_col + 1,
        )
        for j in range(i, min(i + 6, len(rows))):
            years = {
                k: year
                for k, cell in enumerate(rows[j])
                if k not in (ubigeo_col, name_col)
                and (year := _as_year(cell)) is not None
            }
            if years:
                return ubigeo_col, name_col, j, years
    return None


def read_inei_population(
    path: str | Path,
    sheet: str | None = None,
) -> pl.DataFrame:
    """Read the INEI district population projection workbook into long format.

    The workbook published by INEI ("Peru: poblacion total proyectada al 30
    de junio de cada ano, segun departamento, provincia y distrito") has title
    rows, a header row starting with ``UBIGEO``, a row of years, and one data
    row per geography. The header and year rows are found by content, so
    extra or missing title rows do not matter. Footnote and source rows at
    the bottom are skipped because their first cell is not a ubigeo.

    Parameters
    ----------
    path : str or Path
        The ``.xlsx`` file downloaded from gob.pe.
    sheet : str, optional
        Sheet name. By default the first sheet with a ``UBIGEO`` header.

    Returns
    -------
    polars.DataFrame
        Columns ``ubigeo`` (6-char str), ``nivel`` (nacional, departamento,
        provincia, distrito), ``nombre`` (footnote markers such as ``" 18/"``
        removed), ``nombre_raw``, ``year`` (Int16), ``poblacion`` (Int64,
        null where the cell holds a text placeholder such as "Distrito creado
        en 2021") and ``nota`` (that placeholder text). Sorted by nivel,
        ubigeo and year.

    Raises
    ------
    SchemaError
        If no sheet has a ``UBIGEO`` header followed by a row of years.
    ValueError
        If no data rows are found or a ubigeo appears twice.
    """
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        names = [sheet] if sheet is not None else workbook.sheetnames
        layout = None
        rows: list[tuple] = []
        for name in names:
            rows = list(workbook[name].iter_rows(values_only=True))
            layout = _find_layout(rows)
            if layout is not None:
                break
    finally:
        workbook.close()
    if layout is None:
        raise SchemaError(
            "INEI population workbook",
            missing=["header row 'UBIGEO' followed by a row of years"],
        )
    ubigeo_col, name_col, year_row, years = layout
    records: dict[str, list] = {
        "ubigeo": [],
        "nombre_raw": [],
        "year": [],
        "poblacion": [],
        "nota": [],
    }
    seen: set[str] = set()
    for row in rows[year_row + 1 :]:
        if len(row) <= ubigeo_col:
            continue
        code = _as_ubigeo(row[ubigeo_col])
        if code is None:
            continue
        if code in seen:
            raise ValueError(f"INEI population workbook: ubigeo {code} repeated")
        seen.add(code)
        raw_name = row[name_col] if len(row) > name_col else None
        raw_name = str(raw_name).strip() if raw_name is not None else None
        for col, year in years.items():
            value = row[col] if len(row) > col else None
            population, note = _as_population(value)
            records["ubigeo"].append(code)
            records["nombre_raw"].append(raw_name)
            records["year"].append(year)
            records["poblacion"].append(population)
            records["nota"].append(note)
    if not seen:
        raise ValueError("INEI population workbook: no ubigeo data rows found")
    return (
        pl.DataFrame(
            records,
            schema={
                "ubigeo": pl.Utf8,
                "nombre_raw": pl.Utf8,
                "year": pl.Int16,
                "poblacion": pl.Int64,
                "nota": pl.Utf8,
            },
        )
        .with_columns(
            nivel=ubigeo_level(pl.col("ubigeo")),
            nombre=pl.col("nombre_raw").map_elements(
                _clean_name,
                return_dtype=pl.Utf8,
            ),
        )
        .select(INEI_POPULATION_COLUMNS)
        .sort(["nivel", "ubigeo", "year"])
    )


# 2. FIND AND DOWNLOAD THE WORKBOOK --------------------------------------------


def find_inei_population_url(html: str, base_url: str = INEI_POPULATION_PAGE) -> str:
    """Extract the ``.xlsx`` link from the gob.pe publication page.

    Parameters
    ----------
    html : str
        HTML of the publication page.
    base_url : str
        URL of that page, used to resolve relative links.

    Returns
    -------
    str
        Absolute URL of the first ``.xlsx`` file linked from the page.

    Raises
    ------
    ValueError
        If the page links no ``.xlsx`` file.
    """
    pattern = r"""href\s*=\s*["']([^"']+?\.xlsx(?:\?[^"']*)?)["']"""
    for match in re.finditer(pattern, html, flags=re.IGNORECASE):
        return urljoin(base_url, html_lib.unescape(match.group(1)))
    raise ValueError(
        "No .xlsx link found on the INEI publication page; the page layout "
        "may have changed. Download the file by hand from " + base_url
    )


def download_inei_population(
    dest_dir: str | Path,
    page_url: str = INEI_POPULATION_PAGE,
    client: httpx.Client | None = None,
    timeout: float = 120.0,
    name: str | None = None,
) -> Path:
    """Download the INEI district population workbook from gob.pe.

    Fetches the publication page, finds the ``.xlsx`` link with
    `find_inei_population_url` and saves the file into `dest_dir`.

    Parameters
    ----------
    dest_dir : str or Path
        Folder for the workbook; created if absent.
    page_url : str
        gob.pe publication page.
    client : httpx.Client, optional
        Client to use, for example one with a proxy. A new client that
        follows redirects is created by default.
    timeout : float
        Seconds per request when a new client is created.
    name : str, optional
        File name for the saved workbook. By default the remote file name.

    Returns
    -------
    Path
        Path of the saved workbook.

    Raises
    ------
    ValueError
        If `name` is not a plain file name.
    """
    if name is not None and (not name or Path(name).name != name):
        raise ValueError(f"name must be a plain file name, got {name!r}")
    own_client = client is None
    if client is None:
        client = httpx.Client(
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
        )
    try:
        page = client.get(page_url)
        page.raise_for_status()
        file_url = find_inei_population_url(page.text, str(page.url))
        file_name = name or Path(unquote(urlparse(file_url).path)).name
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / file_name
        with client.stream("GET", file_url) as response:
            response.raise_for_status()
            with open(target, "wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
    finally:
        if own_client:
            client.close()
    return target
