from pathlib import Path

import polars as pl
import pytest

from perusalud import (
    SchemaError,
    clean_sinadef,
    inei_name_lookup,
    read_inei_population,
    read_sinadef,
    sinadef_causes_long,
)
from perusalud.sinadef import (
    SINADEF_CLEAN_COLUMNS,
    age_group,
    age_in_years,
    canonical_place_name,
    normalize_icd10,
)


@pytest.fixture
def cleaned(sinadef_csv: Path, inei_xlsx: Path) -> pl.DataFrame:
    inei = read_inei_population(inei_xlsx)
    return clean_sinadef(read_sinadef(sinadef_csv), inei).collect()


def test_read_is_lazy_and_text(sinadef_csv: Path) -> None:
    lf = read_sinadef(sinadef_csv)
    assert isinstance(lf, pl.LazyFrame)
    assert set(lf.collect_schema().dtypes()) == {pl.Utf8}


def test_columns_and_order(cleaned: pl.DataFrame) -> None:
    assert cleaned.columns == list(SINADEF_CLEAN_COLUMNS)
    assert cleaned["uid"].to_list() == [
        "sinadef:1",
        "sinadef:2",
        "sinadef:3",
        "sinadef:9",
        "sinadef:10",
    ]
    assert cleaned["fuente"].unique().to_list() == ["sinadef_abierto"]


def test_ages(cleaned: pl.DataFrame) -> None:
    rows = {r["uid"]: r for r in cleaned.iter_rows(named=True)}
    assert rows["sinadef:1"]["edad_anios"] == 70.0
    assert rows["sinadef:1"]["grupo_edad"] == "70-74"
    assert rows["sinadef:10"]["edad_anios"] == pytest.approx(0.5)
    assert rows["sinadef:10"]["grupo_edad"] == "<1"
    assert rows["sinadef:3"]["edad_anios"] == pytest.approx(3 / 365.25)
    assert rows["sinadef:2"]["edad_anios"] is None
    assert rows["sinadef:2"]["edad_valor"] == 130
    assert rows["sinadef:9"]["edad_valor"] is None
    assert rows["sinadef:9"]["edad_unidad"] is None


def test_sex_dates_and_strata(cleaned: pl.DataFrame) -> None:
    rows = {r["uid"]: r for r in cleaned.iter_rows(named=True)}
    assert [rows[f"sinadef:{n}"]["sexo"] for n in (1, 10, 9, 2)] == [
        "M",
        "F",
        None,
        "I",
    ]
    assert str(rows["sinadef:1"]["fecha_def"]) == "2021-03-15"
    assert rows["sinadef:9"]["fecha_def"] is None
    assert cleaned.schema["anio_def"] == pl.Int16
    assert rows["sinadef:10"]["etnia"] == "IGNORADO"
    assert rows["sinadef:1"]["tipo_seguro"] is None


def test_cause_chain(cleaned: pl.DataFrame) -> None:
    rows = {r["uid"]: r for r in cleaned.iter_rows(named=True)}
    assert rows["sinadef:1"]["causa_a_ciex"] == "J189"
    assert rows["sinadef:1"]["underlying_last_line"] == "J189"
    assert rows["sinadef:1"]["chain_depth"] == 1
    assert rows["sinadef:10"]["underlying_last_line"] == "E119"
    assert rows["sinadef:10"]["chain_depth"] == 3
    assert rows["sinadef:10"]["coding_method"] == "B_last_line_provisional"
    assert rows["sinadef:9"]["underlying_last_line"] is None
    assert rows["sinadef:9"]["coding_method"] is None
    assert rows["sinadef:9"]["chain_depth"] == 0


def test_geocoding(cleaned: pl.DataFrame) -> None:
    rows = {r["uid"]: r for r in cleaned.iter_rows(named=True)}
    assert rows["sinadef:1"]["ubigeo_res"] == "010102"
    assert rows["sinadef:1"]["dep_res"] == "01"
    assert rows["sinadef:1"]["ubigeo_occ"] == "150101"
    assert rows["sinadef:10"]["ubigeo_res"] == "150101"
    assert rows["sinadef:10"]["ubigeo_occ"] == "110301"
    assert rows["sinadef:9"]["ubigeo_res"] is None


def test_reniec_code_is_kept_apart(cleaned: pl.DataFrame) -> None:
    rows = {r["uid"]: r for r in cleaned.iter_rows(named=True)}
    assert rows["sinadef:1"]["ubigeo_reniec_DO_NOT_JOIN"] == "010102"
    assert rows["sinadef:9"]["ubigeo_reniec_DO_NOT_JOIN"] is None


def test_causes_long(sinadef_csv: Path) -> None:
    out = sinadef_causes_long(read_sinadef(sinadef_csv)).collect()
    assert out.columns == ["uid", "orden", "orden_num", "ciex", "debido_texto"]
    ten = out.filter(pl.col("uid") == "sinadef:10")
    assert ten["orden"].to_list() == ["A", "B", "D"]
    assert ten["ciex"].to_list() == ["J189", "A419", "E119"]
    assert ten["debido_texto"].to_list() == ["NEUMONIA", "SEPSIS", None]
    assert out.filter(pl.col("uid") == "sinadef:9").height == 0
    assert out["uid"].unique(maintain_order=True).to_list() == [
        "sinadef:1",
        "sinadef:2",
        "sinadef:3",
        "sinadef:10",
    ]


def test_schema_guard_missing_and_unexpected(
    sinadef_frame: pl.DataFrame, inei_xlsx: Path
) -> None:
    inei = read_inei_population(inei_xlsx)
    renamed = sinadef_frame.rename({"CAUSA_A_CIEX": "CAUSA_A_CIE10"})
    with pytest.raises(SchemaError) as info:
        clean_sinadef(renamed, inei)
    assert info.value.missing == ["CAUSA_A_CIEX"]
    assert info.value.unexpected == ["CAUSA_A_CIE10"]
    with pytest.raises(SchemaError, match="unexpected: EXTRA"):
        sinadef_causes_long(sinadef_frame.with_columns(EXTRA=pl.lit("x")))


def test_lookup_from_population_and_reuse(inei_xlsx: Path) -> None:
    lookup = inei_name_lookup(read_inei_population(inei_xlsx))
    assert lookup.columns == ["ubigeo", "dep", "prov", "dist"]
    assert lookup.height == 5
    row = lookup.filter(pl.col("ubigeo") == "010102").row(0, named=True)
    assert row == {
        "ubigeo": "010102",
        "dep": "AMAZONAS",
        "prov": "CHACHAPOYAS",
        "dist": "SAN JOSE DE LOURDES",
    }
    assert inei_name_lookup(lookup).equals(lookup)


def test_lookup_collision_raises() -> None:
    inei = pl.DataFrame(
        {
            "ubigeo": ["010000", "010100", "010101", "010102"],
            "nivel": ["departamento", "provincia", "distrito", "distrito"],
            "nombre": ["A", "B", "San José", "SAN JOSE"],
        }
    )
    with pytest.raises(ValueError, match="not unique"):
        inei_name_lookup(inei)


def test_lookup_needs_columns() -> None:
    with pytest.raises(SchemaError, match="nivel"):
        inei_name_lookup(pl.DataFrame({"ubigeo": ["010101"], "nombre": ["X"]}))


def test_field_transforms() -> None:
    frame = pl.DataFrame(
        {
            "name": ["Nazca 3/", "San Fco. de Asis de Yarusyacan", "Huánuco-Norte"],
            "code": ["a00.1", "SIN REGISTRO", ""],
            "value": ["24", "2", "x"],
            "unit": ["HORAS", "SEGUNDOS", "AÑOS"],
        }
    )
    out = frame.select(
        canonical_place_name(pl.col("name")).alias("name"),
        normalize_icd10(pl.col("code")).alias("code"),
        age_in_years(pl.col("value"), pl.col("unit")).alias("years"),
    )
    assert out["name"].to_list() == [
        "NASCA",
        "SAN FRANCISCO DE ASIS DE YARUSYACAN",
        "HUANUCO NORTE",
    ]
    assert out["code"].to_list() == ["A001", None, None]
    assert out["years"][0] == pytest.approx(24 / 8766)
    assert out["years"][2] is None
    groups = pl.DataFrame({"y": [0.2, 1.0, 4.99, 84.9, 85.0, 120.0, None]}).select(
        age_group(pl.col("y"))
    )
    assert groups.to_series().to_list() == [
        "<1",
        "1-4",
        "1-4",
        "80-84",
        "85+",
        "85+",
        None,
    ]


def test_blank_codes_are_not_counted(sinadef_frame: pl.DataFrame) -> None:
    frame = sinadef_frame.head(1).with_columns(
        CAUSA_B_CIEX=pl.lit("   "),
        CAUSA_C_CIEX=pl.lit(" "),
    )
    codes = frame.select(normalize_icd10(pl.col("CAUSA_B_CIEX"))).to_series()
    assert codes.to_list() == [None]
    long = sinadef_causes_long(frame).collect()
    assert long["orden"].to_list() == ["A"]
    inei = pl.DataFrame(
        {"ubigeo": ["150101"], "dep": ["LIMA"], "prov": ["LIMA"], "dist": ["LIMA"]}
    )
    out = clean_sinadef(frame, inei).collect()
    assert out["chain_depth"].to_list() == [1]
    assert out["underlying_last_line"].to_list() == ["J189"]


def test_tipo_cdef_blank_becomes_null(sinadef_frame: pl.DataFrame) -> None:
    frame = sinadef_frame.head(2).with_columns(
        TIPO_CDEF=pl.Series(["SIN REGISTRO", "CERTIFICADO DIGITAL"])
    )
    inei = pl.DataFrame(
        {"ubigeo": ["150101"], "dep": ["LIMA"], "prov": ["LIMA"], "dist": ["LIMA"]}
    )
    out = clean_sinadef(frame, inei).collect()
    assert out["tipo_cdef"].to_list() == [None, "CERTIFICADO DIGITAL"]


def test_place_name_replaces_every_hyphen_and_space_run() -> None:
    frame = pl.DataFrame({"name": ["San  Juan-de-Lurigancho   Alto"]})
    out = frame.select(canonical_place_name(pl.col("name"))).to_series()
    assert out.to_list() == ["SAN JUAN DE LURIGANCHO ALTO"]
