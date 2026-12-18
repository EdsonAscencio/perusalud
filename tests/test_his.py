import json
from pathlib import Path

import pandas as pd
import polars as pl
import pytest

from perusalud import (
    SchemaError,
    clean_his,
    explode_his,
    his_diagnosis_dictionary,
    read_his,
)
from perusalud.his import (
    HIS_DIMENSION_COLUMNS,
    HIS_FACT_COLUMNS,
    HIS_FACT_TABLE,
    HIS_GRANULAR_COLUMNS,
)


def fact_pandas() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "anio": ["2024", "2024", "2025"],
            "mes": ["1", "2", "1"],
            "id_pais": ["PER", "PER", "PER"],
            "renaes": [5032, 120, 70000],
            "establec": ["A", "B", "A"],
            "id_ups": ["301201", "301201", "302101"],
            "edad": [30, 2, 80],
            "etapa": [3, 1, 5],
            "gq": [1, 1, 2],
            "sexo": ["M", "F", "F"],
            "fi": ["2", "2", "1"],
            "et": ["80", "80", "58"],
            "cod_item": ["A90X", "J00X", "I10X"],
            "casos": [3, 1, 2],
            "ubi_res": ["160101", "150101", "160101"],
            "valido": [1, 1, 1],
            "id_tipitem": ["D", "D", "R"],
            "enino": [0, 0, 0],
            "tlm": [0, 1, 0],
            "Atendidos": [2, 1, 0],
        }
    )


def dims_pandas() -> dict[str, pd.DataFrame]:
    cie = pd.DataFrame(
        {c: ["x", "x", "x", "x"] for c in HIS_DIMENSION_COLUMNS["CIE X"]}
    ).assign(
        CODIGO=["A90X", "A920", "J00X", "I10X"],
        COD_CAP=["01", "01", "10", "09"],
        DESC_CIEX=["DENGUE", "CHIKUNGUNYA", "RINOFARINGITIS", "HIPERTENSION"],
        LISTA=[1.0, 1.0, 1.0, 1.0],
        TIPO=[1.0, 1.0, 1.0, 1.0],
    )
    residencia = pd.DataFrame(
        {c: ["x", "x"] for c in HIS_DIMENSION_COLUMNS["RESIDENCIA"]}
    ).assign(
        Id_Ubigueo_Inei=["160101", "150101"],
        departamento=["LORETO", "LIMA"],
        Ambiental=[1, 0],
    )
    cie_bm = pd.DataFrame({c: ["x"] for c in HIS_DIMENSION_COLUMNS["CIE BM"]}).assign(
        cie10=["A90X"], grupo=["TRANSMISIBLE"], ide=[1.0]
    )
    renaes = pd.DataFrame({"COD_ESTAB": [5032], "DESC_ESTAB": ["X"]})
    return {"CIE X": cie, "RESIDENCIA": residencia, "CIE BM": cie_bm, "RENAES": renaes}


@pytest.fixture
def his_tables(fake_pbixray: dict) -> dict[str, pl.DataFrame]:
    fake_pbixray["tables"] = {HIS_FACT_TABLE: fact_pandas(), **dims_pandas()}
    return read_his("MORBILIDAD 2024 HISMINSA.xlsx")


TAXONOMY = [
    {
        "key": "arbovirus",
        "label_es": "Arbovirosis",
        "domain": "vectorial",
        "icd10_dotless_prefixes": ["A9"],
    },
    {
        "key": "dengue",
        "label_es": "Dengue",
        "domain": "vectorial",
        "icd10_dotless_prefixes": ["A90", "A91"],
    },
]


def test_read_decodes_column_by_column(fake_pbixray: dict, his_tables) -> None:
    assert fake_pbixray["opened"] == [("MORBILIDAD 2024 HISMINSA.xlsx", True)]
    cell = his_tables[HIS_FACT_TABLE]
    assert cell.columns == list(HIS_FACT_COLUMNS)
    assert cell.schema["renaes"] == pl.Int32
    assert cell.schema["edad"] == pl.Int8
    assert cell.schema["casos"] == pl.Int64
    assert cell.schema["Atendidos"] == pl.Int64
    assert cell.schema["cod_item"] == pl.Utf8
    expected = {HIS_FACT_TABLE, "CIE X", "RESIDENCIA", "CIE BM", "RENAES"}
    assert set(his_tables) == expected


def test_read_column_subset(fake_pbixray: dict) -> None:
    fake_pbixray["tables"] = {HIS_FACT_TABLE: fact_pandas(), **dims_pandas()}
    tables = read_his("x.xlsx", columns=["casos", "anio"], dimensions=False)
    assert list(tables) == [HIS_FACT_TABLE]
    assert tables[HIS_FACT_TABLE].columns == ["anio", "casos"]
    with pytest.raises(SchemaError, match="unexpected: nope"):
        read_his("x.xlsx", columns=["nope"])


def test_read_warns_on_failed_dimension(fake_pbixray: dict) -> None:
    fake_pbixray["tables"] = {HIS_FACT_TABLE: fact_pandas(), **dims_pandas()}
    fake_pbixray["failing"] = ("RENAES",)
    with pytest.warns(UserWarning, match="RENAES"):
        tables = read_his("x.xlsx")
    assert "RENAES" not in tables


def test_read_without_fact_table(fake_pbixray: dict) -> None:
    fake_pbixray["tables"] = dims_pandas()
    with pytest.raises(SchemaError, match=HIS_FACT_TABLE):
        read_his("x.xlsx")


def test_clean_outputs(his_tables) -> None:
    out = clean_his(his_tables, taxonomy=TAXONOMY)
    assert set(out) == {"cells", "diagnoses", "residence"}
    cells = out["cells"]
    assert cells.height == 3
    assert {cells.schema[c] for c in ("ubi_res", "cod_item", "fi", "et")} == {pl.Utf8}
    dic = {r["cod_item"]: r for r in out["diagnoses"].iter_rows(named=True)}
    assert dic["A90X"]["grupo_trazador"] == "dengue"
    assert dic["A920"]["grupo_trazador"] == "arbovirus"
    assert dic["A90X"]["gbd_grupo_cie_bm"] == "TRANSMISIBLE"
    assert dic["J00X"]["es_infeccioso"] is True
    assert dic["J00X"]["grupo_trazador"] is None
    assert dic["I10X"]["es_infeccioso"] is False
    geo = out["residence"]
    assert geo.columns == [
        "ubi_res",
        "departamento",
        "provincia",
        "distrito",
        "Escenario",
        "frontera",
        "Ambiental",
    ]
    assert geo["ubi_res"].to_list() == ["150101", "160101"]


def test_taxonomy_from_json_file(his_tables, tmp_path: Path) -> None:
    path = tmp_path / "taxonomy.json"
    path.write_text(json.dumps(TAXONOMY), encoding="utf-8")
    dic = his_diagnosis_dictionary(his_tables["CIE X"], taxonomy=path)
    assert dic.filter(pl.col("cod_item") == "A90X")["grupo_trazador"].item() == (
        "dengue"
    )
    plain = his_diagnosis_dictionary(his_tables["CIE X"])
    assert plain["grupo_trazador"].null_count() == plain.height
    assert plain.schema["grupo_trazador"] == pl.Utf8
    assert "gbd_grupo_cie_bm" not in plain.columns


def test_explode_visits(his_tables) -> None:
    cells = clean_his(his_tables)["cells"]
    visits = explode_his(cells)
    assert visits.columns == list(HIS_GRANULAR_COLUMNS)
    assert visits.height == cells["casos"].sum()
    assert visits["es_atendido"].sum() == cells["Atendidos"].sum()
    first = visits.filter(pl.col("cod_item") == "A90X")["es_atendido"].to_list()
    assert first == [1, 1, 0]
    lazy = explode_his(cells.lazy())
    assert isinstance(lazy, pl.LazyFrame)
    assert lazy.collect().equals(visits)


def test_explode_skips_empty_cells(his_tables) -> None:
    cells = clean_his(his_tables)["cells"].with_columns(
        casos=pl.lit(0, dtype=pl.Int64),
        Atendidos=pl.lit(0, dtype=pl.Int64),
    )
    assert explode_his(cells).height == 0


def test_attended_above_visits_raises(his_tables) -> None:
    tables = dict(his_tables)
    tables[HIS_FACT_TABLE] = tables[HIS_FACT_TABLE].with_columns(
        Atendidos=pl.col("casos") + 1
    )
    with pytest.raises(ValueError, match="more Atendidos"):
        clean_his(tables)


def test_schema_guards(his_tables) -> None:
    tables = dict(his_tables)
    tables[HIS_FACT_TABLE] = tables[HIS_FACT_TABLE].rename({"ubi_res": "ubigeo"})
    with pytest.raises(SchemaError) as info:
        clean_his(tables)
    assert info.value.missing == ["ubi_res"]
    assert info.value.unexpected == ["ubigeo"]
    tables = dict(his_tables)
    tables["RESIDENCIA"] = tables["RESIDENCIA"].drop("Escenario")
    with pytest.raises(SchemaError, match="missing: Escenario"):
        clean_his(tables)
    tables = dict(his_tables)
    tables.pop("CIE X")
    with pytest.raises(SchemaError, match="missing: CIE X"):
        clean_his(tables)


def test_categorical_input_is_cast(his_tables) -> None:
    tables = dict(his_tables)
    tables[HIS_FACT_TABLE] = tables[HIS_FACT_TABLE].with_columns(
        pl.col("sexo").cast(pl.Categorical)
    )
    assert clean_his(tables)["cells"].schema["sexo"] == pl.Utf8


def test_integer_ubigeo_and_chapter_codes(fake_pbixray: dict) -> None:
    fact = fact_pandas().assign(ubi_res=[160101, 10101, 160101])
    dims = dims_pandas()
    dims["RESIDENCIA"] = dims["RESIDENCIA"].assign(Id_Ubigueo_Inei=[160101, 10101])
    dims["CIE X"] = dims["CIE X"].assign(COD_CAP=[1, 1, 10, 9])
    fake_pbixray["tables"] = {HIS_FACT_TABLE: fact, **dims}
    out = clean_his(read_his("MORBILIDAD 2024 HISMINSA.xlsx"))
    assert out["cells"]["ubi_res"].to_list() == ["160101", "010101", "160101"]
    assert out["residence"]["ubi_res"].to_list() == ["010101", "160101"]
    dic = {r["cod_item"]: r for r in out["diagnoses"].iter_rows(named=True)}
    assert dic["A90X"]["es_infeccioso"] is True
    assert dic["I10X"]["es_infeccioso"] is False
