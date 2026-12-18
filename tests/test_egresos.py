import datetime as dt
import sys

import polars as pl
import pytest

from perusalud import SchemaError, clean_egresos, detect_egresos_era, read_egresos
from perusalud.egresos import (
    EGRESOS_HARMONIZED_SCHEMA,
    EGRESOS_TABLE_COLUMNS,
    EGRESOS_UNIFIED_CIE,
)

HARMONIZED = [entry[0] for entry in EGRESOS_HARMONIZED_SCHEMA] + [
    new for _, new in EGRESOS_UNIFIED_CIE
]


def tables_2016() -> dict[str, pl.DataFrame]:
    era = "2016-2026"
    egresos = pl.DataFrame(
        {
            "cod_estab": [11, 12, 11],
            "ubigeo": ["010101", "150101", "999999"],
            "ups": ["301", "302", "301"],
            "gq": [1, 2, 3],
            "ev": [0, 1, 0],
            "sexo": [1, 2, 0],
            "condicion": [1, 2, 9],
            "codigo": ["A90X", "J189", "S001"],
            "estancia": [3, 5, 1],
            "casos": [2, 1, 0],
            "cond_egr": [1, 4, 1],
            "anio": [2023, 2024, 2024],
            "mes": [1, 2, 3],
            "dia": [5, 6, 7],
            "fecegr": [
                dt.datetime(2023, 1, 5),
                dt.datetime(2024, 2, 6),
                dt.datetime(2024, 3, 7),
            ],
            "edad_": [34.6, 70.2, 1.0],
        }
    )
    residencia = pl.DataFrame(
        {c: [None, None] for c in EGRESOS_TABLE_COLUMNS[era]["RESIDENCIA"]},
        schema={c: pl.Utf8 for c in EGRESOS_TABLE_COLUMNS[era]["RESIDENCIA"]},
    ).with_columns(
        ubi_inei=pl.Series(["010101", "150101"]),
        dpto=pl.Series(["AMAZONAS", "LIMA"]),
        pobreza=pl.Series([40.5, 10.0]),
        quintil_20=pl.Series(["1", "5"]),
    )
    ciex = pl.DataFrame(
        {c: ["x", "y", "z"] for c in EGRESOS_TABLE_COLUMNS[era]["CIEX"]}
    ).with_columns(
        codigo=pl.Series(["A90X", "J189", "S001"]),
        desc_cap=pl.Series(["CAP I", "CAP X", "CAP XIX"]),
        lista=pl.Series([1, 1, 1]),
        tipo=pl.Series([1, 1, 1]),
    )
    renaes = pl.DataFrame(
        {c: [None, None] for c in EGRESOS_TABLE_COLUMNS[era]["RENAES"]},
        schema={c: pl.Utf8 for c in EGRESOS_TABLE_COLUMNS[era]["RENAES"]},
    ).with_columns(
        cod_estab=pl.Series([11.0, 12.0]),
        desc_estab=pl.Series(["HOSPITAL A", "HOSPITAL B"]),
        ambito=pl.Series([1.0, 2.0]),
    )
    ups = pl.DataFrame(
        {c: ["u", "v"] for c in EGRESOS_TABLE_COLUMNS[era]["UPS"]}
    ).with_columns(
        codups=pl.Series(["301", "302"]),
        desupsesp=pl.Series(["MEDICINA", "PEDIATRIA"]),
        estado=pl.Series([1, 1]),
    )
    return {
        "EGRESOS": egresos,
        "UPS": ups,
        "RESIDENCIA": residencia,
        "CIEX": ciex,
        "RENAES": renaes,
    }


def tables_2002() -> dict[str, pl.DataFrame]:
    era = "2002-2015"
    egresos = pl.DataFrame(
        {
            "anio": [2010, 2011],
            "mes": [4, 5],
            "cod_estab": [11, 13],
            "sexo": [1, 2],
            "res_hab": [10101, 150101],
            "t_estanc": [2, 9],
            "servicio": [3, 4],
            "condicion": [1, 2],
            "seg": [0, 5],
            "cod_enf": ["A90X", "O800"],
            "edad": [30, 25],
            "gq": [1, 1],
            "ev": [0, 0],
        }
    )
    residencia = pl.DataFrame(
        {c: [None, None] for c in EGRESOS_TABLE_COLUMNS[era]["RESIDENCIA"]},
        schema={c: pl.Utf8 for c in EGRESOS_TABLE_COLUMNS[era]["RESIDENCIA"]},
    ).with_columns(
        ubi_inei=pl.Series([10101, 150101]),
        quintil_20=pl.Series([1, 5]),
        dpto=pl.Series(["AMAZONAS", "LIMA"]),
    )
    cie = pl.DataFrame(
        {c: [None, None] for c in EGRESOS_TABLE_COLUMNS[era]["CIE"]},
        schema={c: pl.Utf8 for c in EGRESOS_TABLE_COLUMNS[era]["CIE"]},
    ).with_columns(
        diag=pl.Series(["A90X", "O800"]),
        cod_enf=pl.Series([1, 2]),
        desc_enf=pl.Series(["DENGUE", "PARTO"]),
        desc_cap=pl.Series(["CAP I", "CAP XVI"]),
    )
    renaes = pl.DataFrame(
        {c: [None] for c in EGRESOS_TABLE_COLUMNS[era]["RENAES"]},
        schema={c: pl.Utf8 for c in EGRESOS_TABLE_COLUMNS[era]["RENAES"]},
    ).with_columns(cod_estab=pl.Series([11]), ambito=pl.Series([1]))
    return {"EGRESOS": egresos, "RENAES": renaes, "CIE": cie, "RESIDENCIA": residencia}


def test_detect_era() -> None:
    assert detect_egresos_era(tables_2016()) == "2016-2026"
    assert detect_egresos_era(tables_2002()) == "2002-2015"
    tables = tables_2016()
    tables.pop("UPS")
    with pytest.raises(SchemaError, match="missing: UPS"):
        detect_egresos_era(tables)


def test_2016_granular() -> None:
    out = clean_egresos(tables_2016()).collect()
    assert out.columns == HARMONIZED
    assert out.height == 3
    assert out["era"].unique().to_list() == ["2016-2026"]
    first = out.filter(pl.col("codigo_cie") == "A90X")
    assert first.height == 2
    row = first.row(0, named=True)
    assert row["edad"] == 35
    assert row["fecegr"] == dt.date(2023, 1, 5)
    assert row["res_dpto"] == "AMAZONAS"
    assert row["res_pobreza"] == 40.5
    assert row["est_desc_estab"] == "HOSPITAL A"
    assert row["est_ambito"] == 1
    assert row["ups_codigo"] == "301"
    assert row["ups_descripcion"] == "MEDICINA"
    assert row["cie_desc_cap_unified"] == "CAP I"
    assert row["seg"] is None
    assert row["servicio_legacy"] is None
    assert out.filter(pl.col("codigo_cie") == "S001").height == 0
    assert out.schema["fecegr"] == pl.Date


def test_2016_cells() -> None:
    out = clean_egresos(tables_2016(), granular=False).collect()
    assert out.height == 3
    assert out["casos"].to_list() == [2, 1, 0]
    assert out.filter(pl.col("ubigeo") == "999999")["res_dpto"].to_list() == [None]


def test_2002_with_unified_catalogue() -> None:
    plain = clean_egresos(tables_2002(), era="2002-2015").collect()
    assert plain.columns == HARMONIZED
    assert plain["ubigeo"].to_list() == ["010101", "150101"]
    assert plain["cie_desc_cap_unified"].null_count() == 2
    assert plain["dia"].null_count() == 2
    assert plain["ups_codigo"].null_count() == 2
    assert plain["seg"].to_list() == [0, 5]
    assert plain["servicio_legacy"].to_list() == [3, 4]
    assert plain["estancia"].to_list() == [2, 9]
    assert plain["cie_desc_ciex"].to_list() == ["DENGUE", "PARTO"]
    assert plain["res_quintil_20"].to_list() == ["1", "5"]
    assert plain["est_ambito"].to_list() == [1, None]
    unified = clean_egresos(tables_2002(), ciex=tables_2016()["CIEX"]).collect()
    assert unified["cie_desc_cap_unified"].to_list() == ["CAP I", None]
    cells = clean_egresos(tables_2002(), granular=False).collect()
    assert cells["casos"].to_list() == [1, 1]


def test_era_mismatch() -> None:
    with pytest.raises(ValueError, match="era"):
        clean_egresos(tables_2002(), era="2016-2026")


def test_schema_guard_names_columns() -> None:
    tables = tables_2016()
    tables["EGRESOS"] = tables["EGRESOS"].rename({"edad_": "edad"})
    with pytest.raises(SchemaError) as info:
        clean_egresos(tables)
    assert info.value.missing == ["edad_"]
    assert info.value.unexpected == ["edad"]
    assert "EGRESOS" in str(info.value)
    tables = tables_2002()
    tables["CIE"] = tables["CIE"].with_columns(nuevo=pl.lit(1))
    with pytest.raises(SchemaError, match="unexpected: nuevo"):
        clean_egresos(tables)


def test_bad_ciex_catalogue() -> None:
    with pytest.raises(SchemaError, match="CIEX catalogue"):
        clean_egresos(tables_2002(), ciex=pl.DataFrame({"codigo": ["A90X"]}))


def test_duplicated_dimension_key_raises() -> None:
    tables = tables_2016()
    tables["UPS"] = pl.concat([tables["UPS"], tables["UPS"].head(1)])
    with pytest.raises(ValueError, match="UPS.codups"):
        clean_egresos(tables)


def test_unused_duplicated_key_is_allowed() -> None:
    tables = tables_2016()
    extra = tables["UPS"].head(1).with_columns(codups=pl.lit("999"))
    tables["UPS"] = pl.concat([tables["UPS"], extra, extra])
    assert clean_egresos(tables).collect().height == 3


def test_read_with_fake_pbixray(fake_pbixray: dict) -> None:
    fake_pbixray["tables"] = {
        name: frame.to_pandas() for name, frame in tables_2016().items()
    }
    tables = read_egresos("EGRESOS_2016-2026.xlsx")
    assert set(tables) == {"EGRESOS", "UPS", "RESIDENCIA", "CIEX", "RENAES"}
    assert all(isinstance(t, pl.DataFrame) for t in tables.values())
    assert clean_egresos(tables).collect().height == 3


def test_missing_pbixray(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pbixray", None)
    with pytest.raises(ImportError, match=r"perusalud\[cubes\]"):
        read_egresos("x.xlsx")


def test_missing_pbixray_hint_is_github_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "pbixray", None)
    with pytest.raises(ImportError) as info:
        read_egresos("x.xlsx")
    assert "git+https://github.com/EdsonAscencio/perusalud" in str(info.value)


def test_float_residence_codes_are_normalised() -> None:
    tables = tables_2002()
    tables["EGRESOS"] = tables["EGRESOS"].with_columns(
        pl.col("res_hab").cast(pl.Float64)
    )
    tables["RESIDENCIA"] = tables["RESIDENCIA"].with_columns(
        ubi_inei=pl.Series(["010101", "150101"])
    )
    out = clean_egresos(tables).collect()
    assert out["ubigeo"].to_list() == ["010101", "150101"]
    assert out["res_dpto"].to_list() == ["AMAZONAS", "LIMA"]


def test_integer_ubigeo_2016_is_normalised() -> None:
    tables = tables_2016()
    tables["EGRESOS"] = tables["EGRESOS"].with_columns(
        ubigeo=pl.Series([10101, 150101, 999999])
    )
    out = clean_egresos(tables, granular=False).collect()
    assert out["ubigeo"].to_list() == ["010101", "150101", "999999"]
    assert out["res_dpto"].to_list() == ["AMAZONAS", "LIMA", None]
