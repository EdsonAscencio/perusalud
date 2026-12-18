import sys
import types
from pathlib import Path

import openpyxl
import pandas as pd
import polars as pl
import pytest

from perusalud.sinadef import SINADEF_COLUMNS

# 1. INEI WORKBOOK -------------------------------------------------------------


def write_inei_workbook(path: Path, title_rows: int = 3) -> Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "POB. PROYECTADA 2018-2026"
    titles = [
        ["CUADRO Nº 01"],
        ["PERÚ: POBLACIÓN TOTAL PROYECTADA AL 30 DE JUNIO"],
        ["(Información de carácter referencial)"],
        ["extra title"],
    ]
    for row in titles[:title_rows]:
        sheet.append(row)
    sheet.append(["UBIGEO", "Departamento, provincia y distrito", "Población 1/"])
    sheet.append([None, None, 2018, 2019, 2020])
    sheet.append([])
    rows = [
        ["000000", "PERÚ", 1000, 1100, 1210],
        ["010000", "AMAZONAS", 300, 330, 363],
        ["010100", "CHACHAPOYAS", 300, 330, 363],
        ["010101", "CHACHAPOYAS", 200, 220, 242],
        [10102, "SAN JOSÉ DE LOURDES 18/", 100, 110, 121],
        ["150000", "LIMA", 700, 770, 847],
        ["150100", "LIMA METROPOLITANA", 700, 770, 847],
        ["150101", "LIMA", 650, 715, 787],
        ["150102", "NUEVO DISTRITO", "Distrito creado en 2019", 55, "60"],
        ["110000", "ICA", 0, 0, 0],
        ["110300", "NASCA", 0, 0, 0],
        ["110301", "NASCA", 0, 0, 0],
    ]
    for row in rows:
        sheet.append(row)
    sheet.append([])
    sheet.append(["1/ Población al 30 de junio."])
    sheet.append(["18/ Según Ley N 12345."])
    sheet.append(["Fuente: Instituto Nacional de Estadística e Informática"])
    workbook.save(path)
    return path


@pytest.fixture
def inei_xlsx(tmp_path: Path) -> Path:
    return write_inei_workbook(tmp_path / "poblacion.xlsx")


# 2. SINADEF CSV ---------------------------------------------------------------


def sinadef_row(**values: str) -> dict:
    row = {name: "SIN REGISTRO" for name in SINADEF_COLUMNS}
    row.update(
        {
            "N": "1",
            "DEPARTAMENTO_FALLECIMIENTO": "LIMA",
            "PROVINCIA_FALLECIMIENTO": "LIMA",
            "DISTRITO_FALLECIMIENTO": "LIMA",
            "TIPO_CDEF": "CERTIFICADO DIGITAL",
            "SEXO": "MASCULINO",
            "TIEMPO_EDAD": "AÑOS",
            "EDAD": "70",
            "PAIS_DOMICILIO": "PERU",
            "DEPARTAMENTO_DOMICILIO": "AMAZONAS",
            "PROVINCIA_DOMICILIO": "CHACHAPOYAS",
            "DISTRITO_DOMICILIO": "SAN JOSE DE LOURDES",
            "COD_UBIGEO_DOMICILIO": "92-33-01-01-02-000",
            "FECHA": "2021-03-15",
            "ANIO": "2021",
            "MES": "3",
            "ETNIA": "MESTIZO",
            "CAUSA_A_CIEX": "j18.9",
            "DEBIDO_CAUSA_A": "NEUMONIA",
        }
    )
    row.update(values)
    return row


@pytest.fixture
def sinadef_frame() -> pl.DataFrame:
    rows = [
        sinadef_row(),
        sinadef_row(
            N="10",
            SEXO="FEMENINO",
            TIEMPO_EDAD="MESES",
            EDAD="6",
            DEPARTAMENTO_DOMICILIO="LIMA",
            PROVINCIA_DOMICILIO="LIMA METROPOLITANA",
            DISTRITO_DOMICILIO="LIMA",
            DEPARTAMENTO_FALLECIMIENTO="ICA",
            PROVINCIA_FALLECIMIENTO="NAZCA",
            DISTRITO_FALLECIMIENTO="NAZCA",
            CAUSA_B_CIEX="A41.9",
            DEBIDO_CAUSA_B="SEPSIS",
            CAUSA_C_CIEX="SIN REGISTRO",
            CAUSA_D_CIEX="e 11.9",
            DEBIDO_CAUSA_D="SIN REGISTRO",
            ETNIA="IGNORADO",
        ),
        sinadef_row(
            N="9",
            SEXO="SIN REGISTRO",
            TIEMPO_EDAD="SIN REGISTRO",
            EDAD="SIN REGISTRO",
            DEPARTAMENTO_DOMICILIO="EXTRANJERO",
            PROVINCIA_DOMICILIO="SIN REGISTRO",
            DISTRITO_DOMICILIO="SIN REGISTRO",
            COD_UBIGEO_DOMICILIO="SIN REGISTRO",
            FECHA="not a date",
            CAUSA_A_CIEX="SIN REGISTRO",
            DEBIDO_CAUSA_A="SIN REGISTRO",
        ),
        sinadef_row(N="2", TIEMPO_EDAD="AÑOS", EDAD="130", SEXO="INDETERMINADO"),
        sinadef_row(N="3", TIEMPO_EDAD="DIAS", EDAD="3"),
    ]
    return pl.DataFrame(rows).select(SINADEF_COLUMNS)


@pytest.fixture
def sinadef_csv(tmp_path: Path, sinadef_frame: pl.DataFrame) -> Path:
    path = tmp_path / "sinadef.csv"
    sinadef_frame.write_csv(path)
    return path


# 3. FAKE PBIXRAY --------------------------------------------------------------


class FakeModel:
    def __init__(self, tables: dict, failing: tuple = ()) -> None:
        self._tables = tables
        self._failing = failing
        self.tables = list(tables)
        self.calls: list = []
        self.schema = pd.DataFrame(
            [
                {"TableName": name, "ColumnName": column}
                for name, frame in tables.items()
                for column in ["RowNumber", *frame.columns]
            ]
        )

    def __enter__(self) -> "FakeModel":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def get_table(self, name, columns=None, strings_as_categorical=False):
        self.calls.append((name, columns, strings_as_categorical))
        if name in self._failing:
            raise KeyError(f"segment metadata missing for {name}")
        frame = self._tables[name]
        if columns is not None:
            frame = frame[list(columns)]
        if strings_as_categorical:
            frame = frame.copy()
            for column in frame.columns:
                if frame[column].dtype == object:
                    frame[column] = frame[column].astype("category")
        return frame


@pytest.fixture
def fake_pbixray(monkeypatch: pytest.MonkeyPatch):
    state: dict = {"tables": {}, "failing": (), "opened": []}

    class PBIXRay(FakeModel):
        def __init__(self, file_path, *, on_disk=False, temp_dir=None) -> None:
            state["opened"].append((file_path, on_disk))
            super().__init__(state["tables"], state["failing"])

    module = types.ModuleType("pbixray")
    module.PBIXRay = PBIXRay
    monkeypatch.setitem(sys.modules, "pbixray", module)
    return state
