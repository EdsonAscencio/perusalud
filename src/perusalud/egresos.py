from pathlib import Path

import polars as pl

from perusalud._cubes import load_pbixray
from perusalud.errors import SchemaError, check_columns
from perusalud.ubigeo import normalize_ubigeo

ERA_2002_2015 = "2002-2015"
ERA_2016_2026 = "2016-2026"
EGRESOS_TABLE_COLUMNS = {
    ERA_2002_2015: {
        "EGRESOS": (
            "anio",
            "mes",
            "cod_estab",
            "sexo",
            "res_hab",
            "t_estanc",
            "servicio",
            "condicion",
            "seg",
            "cod_enf",
            "edad",
            "gq",
            "ev",
        ),
        "RENAES": (
            "cod_ue",
            "unid_ejec",
            "cod_estab",
            "sw_estado",
            "inst",
            "cat_estab",
            "clas_estab",
            "tip_estab",
            "desc_estab",
            "desc_dpto",
            "desc_prov",
            "desc_dist",
            "cod_dpto",
            "cod_prov",
            "cod_dist",
            "cod_disa",
            "cod_red",
            "cod_mred",
            "desc_disa",
            "desc_red",
            "desc_mred",
            "ambito",
            "disa",
            "ubigeo",
            "UBI_EESS",
        ),
        "CIE": (
            "codigo",
            "cod_cat",
            "cod_enf",
            "clase",
            "sexo",
            "min_edad",
            "min_tipo",
            "max_edad",
            "max_tipo",
            "est",
            "diag",
            "tipo",
            "desc_enf",
            "cod_cap",
            "cod_gru",
            "desc_cat",
            "desc_gru",
            "desc_cap",
        ),
        "RESIDENCIA": (
            "ubi_inei",
            "ubi_reniec",
            "dpto",
            "prov",
            "dist",
            "l_inf",
            "l_sup",
            "pobreza",
            "quintil_20",
            "area",
            "region",
            "region_",
        ),
    },
    ERA_2016_2026: {
        "EGRESOS": (
            "cod_estab",
            "ubigeo",
            "ups",
            "gq",
            "ev",
            "sexo",
            "condicion",
            "codigo",
            "estancia",
            "casos",
            "cond_egr",
            "anio",
            "mes",
            "dia",
            "fecegr",
            "edad_",
        ),
        "UPS": (
            "codups",
            "desups",
            "desupsesp",
            "sexo",
            "e_min",
            "te_min",
            "e_max",
            "te_max",
            "cod_seem",
            "estado",
            "tablaz",
        ),
        "RESIDENCIA": (
            "ubi_inei",
            "ubi_reniec",
            "dpto",
            "prov",
            "dist",
            "l_inf",
            "l_sup",
            "pobreza",
            "quintil_20",
            "area",
            "region",
            "region_",
        ),
        "CIEX": (
            "cod_cat",
            "codigo",
            "desc_ciex",
            "estado",
            "lista",
            "tipo",
            "cod_enf",
            "cod_cap",
            "cod_gru",
            "desc_cat",
            "desc_gru",
            "desc_cap",
        ),
        "RENAES": (
            "cod_estab",
            "ubigeo",
            "cod_ue",
            "unid_ejec",
            "sw_estado",
            "inst",
            "NORTE",
            "ESTE",
            "COTA",
            "cat_estab",
            "clas_estab",
            "tip_estab",
            "desc_estab",
            "desc_dpto",
            "desc_prov",
            "desc_dist",
            "cod_dpto",
            "cod_prov",
            "cod_dist",
            "cod_disa",
            "cod_red",
            "cod_mred",
            "desc_disa",
            "desc_red",
            "desc_mred",
            "ambito",
            "disa",
            "DIRIS",
            "SADJ",
            "CONDICION",
            "UBI_EESS",
        ),
    },
}
EGRESOS_JOINS = {
    ERA_2002_2015: (
        ("RESIDENCIA", "res_hab", "ubi_inei", "res_"),
        ("CIE", "cod_enf", "diag", "cie_"),
        ("RENAES", "cod_estab", "cod_estab", "est_"),
    ),
    ERA_2016_2026: (
        ("RESIDENCIA", "ubigeo", "ubi_inei", "res_"),
        ("CIEX", "codigo", "codigo", "cie_"),
        ("RENAES", "cod_estab", "cod_estab", "est_"),
        ("UPS", "ups", "codups", "ups_"),
    ),
}
EGRESOS_HARMONIZED_SCHEMA = (
    ("era", "literal", "literal", pl.Utf8),
    ("anio", "anio", "anio", pl.Int64),
    ("mes", "mes", "mes", pl.Int64),
    ("dia", None, "dia", pl.Int64),
    ("fecegr", None, "fecegr", pl.Date),
    ("ubigeo", "res_hab", "ubigeo", pl.Utf8),
    ("res_dpto", "res_dpto", "res_dpto", pl.Utf8),
    ("res_prov", "res_prov", "res_prov", pl.Utf8),
    ("res_dist", "res_dist", "res_dist", pl.Utf8),
    ("res_area", "res_area", "res_area", pl.Utf8),
    ("res_region", "res_region", "res_region", pl.Utf8),
    ("res_pobreza", "res_pobreza", "res_pobreza", pl.Float64),
    ("res_quintil_20", "res_quintil_20", "res_quintil_20", pl.Utf8),
    ("cod_estab", "cod_estab", "cod_estab", pl.Int64),
    ("est_desc_estab", "est_desc_estab", "est_desc_estab", pl.Utf8),
    ("est_cat_estab", "est_cat_estab", "est_cat_estab", pl.Utf8),
    ("est_desc_dpto", "est_desc_dpto", "est_desc_dpto", pl.Utf8),
    ("est_desc_prov", "est_desc_prov", "est_desc_prov", pl.Utf8),
    ("est_desc_dist", "est_desc_dist", "est_desc_dist", pl.Utf8),
    ("est_ambito", "est_ambito", "est_ambito", pl.Int64),
    ("sexo", "sexo", "sexo", pl.Int64),
    ("edad", "edad", "edad_", pl.Int64),
    ("estancia", "t_estanc", "estancia", pl.Int64),
    ("codigo_cie", "cod_enf", "codigo", pl.Utf8),
    ("cie_desc_cat", "cie_desc_cat", "cie_desc_cat", pl.Utf8),
    ("cie_desc_gru", "cie_desc_gru", "cie_desc_gru", pl.Utf8),
    ("cie_desc_cap", "cie_desc_cap", "cie_desc_cap", pl.Utf8),
    ("cie_desc_ciex", "cie_desc_enf", "cie_desc_ciex", pl.Utf8),
    ("condicion_raw", "condicion", "condicion", pl.Int64),
    ("cond_egr", None, "cond_egr", pl.Int64),
    ("gq", "gq", "gq", pl.Int64),
    ("ev", "ev", "ev", pl.Int64),
    ("seg", "seg", None, pl.Int64),
    ("servicio_legacy", "servicio", None, pl.Int64),
    ("ups_codigo", None, "ups", pl.Utf8),
    ("ups_descripcion", None, "ups_desupsesp", pl.Utf8),
)
EGRESOS_UNIFIED_CIE = (
    ("cod_cat", "cie_cod_cat_unified"),
    ("desc_cat", "cie_desc_cat_unified"),
    ("desc_gru", "cie_desc_gru_unified"),
    ("desc_cap", "cie_desc_cap_unified"),
    ("desc_ciex", "cie_desc_ciex_unified"),
)


# 1. READ ----------------------------------------------------------------------


def read_egresos(path: str | Path) -> dict[str, pl.DataFrame]:
    """Decode the Power Pivot model of a MINSA hospital discharge workbook.

    MINSA publishes discharges (egresos hospitalarios) as Excel workbooks
    whose data live in an embedded VertiPaq model, not in the sheets. Each
    model table is decoded losslessly with pbixray.

    Parameters
    ----------
    path : str or Path
        ``EGRESOS_2002-2015.xlsx`` or ``EGRESOS_2016-2026.xlsx`` from REUNIS.

    Returns
    -------
    dict of str to polars.DataFrame
        One frame per model table (``EGRESOS`` plus its dimensions).

    Raises
    ------
    ImportError
        If the optional dependency pbixray is not installed.
    """
    pbixray = load_pbixray()
    with pbixray(str(path)) as model:
        return {name: pl.from_pandas(model.get_table(name)) for name in model.tables}


# 2. HARMONISE -----------------------------------------------------------------


def detect_egresos_era(tables: dict) -> str:
    """Return the era (``"2002-2015"`` or ``"2016-2026"``) from table names."""
    found = set(tables)
    for era, expected in EGRESOS_TABLE_COLUMNS.items():
        if found == set(expected):
            return era
    closest = min(
        EGRESOS_TABLE_COLUMNS.values(),
        key=lambda expected: len(found ^ set(expected)),
    )
    raise SchemaError("egresos tables", set(closest) - found, found - set(closest))


def _source_expr(source: str | None, target: str, dtype: pl.DataType) -> pl.Expr:
    if source is None:
        return pl.lit(None, dtype=dtype).alias(target)
    if target == "ubigeo":
        return normalize_ubigeo(pl.col(source)).alias(target)
    if source == "edad_":
        return pl.col(source).round(0).cast(pl.Int64, strict=False).alias(target)
    return pl.col(source).cast(dtype, strict=False).alias(target)


def clean_egresos(
    tables: dict[str, pl.DataFrame | pl.LazyFrame],
    era: str | None = None,
    granular: bool = True,
    ciex: pl.DataFrame | None = None,
) -> pl.LazyFrame:
    """Join the discharge model tables and harmonise them to the 2002-2026 schema.

    Steps: every dimension is left-joined to ``EGRESOS`` with its columns
    prefixed (``res_``, ``cie_``, ``est_``, ``ups_``); the 2016-2026 era,
    published as cells with a ``casos`` weight, is expanded to one row per
    discharge; columns are projected onto `EGRESOS_HARMONIZED_SCHEMA`
    (columns absent from an era are null); ICD-10 chapters are re-mapped
    against the 2016-2026 ``CIEX`` catalogue (``cie_*_unified``) because the
    2002-2015 catalogue uses non-standard chapter assignments.

    ``condicion_raw`` uses different scales in each era and is not
    harmonised. ``gq`` and ``ev`` keep their names but were not checked
    against a codebook across eras.

    Parameters
    ----------
    tables : dict of str to polars.DataFrame
        Output of `read_egresos`.
    era : {"2002-2015", "2016-2026"}, optional
        Checked against the era detected from the table names.
    granular : bool
        If True (default) one row per discharge. If False, 2016-2026 cells
        are kept and a ``casos`` column is added (1 for 2002-2015).
    ciex : polars.DataFrame, optional
        2016-2026 ``CIEX`` table used for the ``cie_*_unified`` columns when
        cleaning the 2002-2015 era. Without it those columns are null.

    Returns
    -------
    polars.LazyFrame

    Raises
    ------
    SchemaError
        If tables or columns differ from `EGRESOS_TABLE_COLUMNS`.
    ValueError
        If `era` disagrees with the tables, or a dimension key that occurs
        in the fact table is duplicated (the join would add rows).
    """
    detected = detect_egresos_era(tables)
    if era is not None and era != detected:
        raise ValueError(f"egresos: era {era!r} requested, tables are {detected!r}")
    for name, expected in EGRESOS_TABLE_COLUMNS[detected].items():
        check_columns(
            tables[name].lazy().collect_schema().names(),
            expected,
            f"egresos {detected} {name}",
        )
    frames = {name: frame.lazy() for name, frame in tables.items()}
    fact = frames["EGRESOS"]
    fact_schema = fact.collect_schema()
    for dim_name, fact_key, dim_key, prefix in EGRESOS_JOINS[detected]:
        if dim_name == "RESIDENCIA":
            fact = fact.with_columns(normalize_ubigeo(pl.col(fact_key)))
            dim = frames[dim_name].with_columns(normalize_ubigeo(pl.col(dim_key)))
        else:
            dim = frames[dim_name].with_columns(
                pl.col(dim_key).cast(fact_schema[fact_key], strict=False)
            )
        duplicated = (
            dim.group_by(dim_key).len().filter(pl.col("len") > 1).select(dim_key)
        )
        clash = (
            fact.join(duplicated, left_on=fact_key, right_on=dim_key, how="semi")
            .select(pl.len())
            .collect()
            .item()
        )
        if clash:
            raise ValueError(
                f"egresos {detected}: {dim_name}.{dim_key} has duplicated keys "
                f"used by {clash} fact rows; the join would add rows"
            )
        dim = dim.rename(
            {c: f"{prefix}{c}" for c in dim.collect_schema().names() if c != dim_key}
        )
        fact = fact.join(
            dim,
            left_on=fact_key,
            right_on=dim_key,
            how="left",
            maintain_order="left",
        )
    if detected == ERA_2016_2026 and granular:
        fact = (
            fact.filter(pl.col("casos") > 0)
            .with_columns(pl.int_ranges(0, pl.col("casos")).alias("__row"))
            .explode("__row")
            .drop("__row", "casos")
        )
    position = 1 if detected == ERA_2002_2015 else 2
    exprs = [
        pl.lit(detected).alias(entry[0])
        if entry[position] == "literal"
        else _source_expr(entry[position], entry[0], entry[3])
        for entry in EGRESOS_HARMONIZED_SCHEMA
    ]
    if not granular:
        exprs.append(
            pl.col("casos").cast(pl.Int64)
            if detected == ERA_2016_2026
            else pl.lit(1, dtype=pl.Int64).alias("casos")
        )
    out = fact.select(exprs)
    catalogue = tables["CIEX"] if detected == ERA_2016_2026 else ciex
    if catalogue is None:
        return out.with_columns(
            [pl.lit(None, dtype=pl.Utf8).alias(new) for _, new in EGRESOS_UNIFIED_CIE]
        )
    check_columns(
        catalogue.lazy().collect_schema().names(),
        EGRESOS_TABLE_COLUMNS[ERA_2016_2026]["CIEX"],
        "egresos CIEX catalogue",
    )
    unified = (
        catalogue.lazy()
        .select(
            pl.col("codigo").cast(pl.Utf8).alias("codigo_cie"),
            *[pl.col(old).cast(pl.Utf8).alias(new) for old, new in EGRESOS_UNIFIED_CIE],
        )
        .unique(subset=["codigo_cie"], keep="first", maintain_order=True)
    )
    return out.join(unified, on="codigo_cie", how="left", maintain_order="left")
