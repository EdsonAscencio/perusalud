import json
import warnings
from collections.abc import Sequence
from pathlib import Path

import polars as pl

from perusalud._cubes import load_pbixray
from perusalud.errors import SchemaError, check_columns
from perusalud.ubigeo import normalize_ubigeo

HIS_FACT_TABLE = "TRAMAHIS_CUBOS_OGEI_MORBILIDAD"
HIS_FACT_COLUMNS = (
    "anio",
    "mes",
    "id_pais",
    "renaes",
    "establec",
    "id_ups",
    "edad",
    "etapa",
    "gq",
    "sexo",
    "fi",
    "et",
    "cod_item",
    "casos",
    "ubi_res",
    "valido",
    "id_tipitem",
    "enino",
    "tlm",
    "Atendidos",
)
HIS_GRANULAR_COLUMNS = (
    "anio",
    "mes",
    "id_pais",
    "renaes",
    "establec",
    "id_ups",
    "edad",
    "etapa",
    "gq",
    "sexo",
    "fi",
    "et",
    "cod_item",
    "ubi_res",
    "valido",
    "id_tipitem",
    "enino",
    "tlm",
    "es_atendido",
)
HIS_DIMENSION_COLUMNS = {
    "CIE X": (
        "COD_CAT",
        "CODIGO",
        "DESC_CIEX",
        "ESTADO",
        "LISTA",
        "TIPO",
        "COD_ENF",
        "COD_CAP",
        "COD_GRU",
        "DESC_CAT",
        "DESC_GRU",
        "DESC_CAP",
    ),
    "RESIDENCIA": (
        "frontera",
        "distrito",
        "provincia",
        "Id_Ubigueo_Inei",
        "departamento",
        "Escenario",
        "PMHyF",
        "Ambiental",
    ),
    "CIE BM": (
        "ide",
        "letra",
        "cie10",
        "grupo",
        "categoria",
        "subcat",
        "descripcion cie",
    ),
}
HIS_KEY_COLUMNS = ("ubi_res", "cod_item", "fi", "et")
INTEGER_RANGES = (
    (pl.Int8, -(2**7), 2**7 - 1),
    (pl.Int16, -(2**15), 2**15 - 1),
    (pl.Int32, -(2**31), 2**31 - 1),
    (pl.Int64, -(2**63), 2**63 - 1),
)
INFECTIOUS_RESPIRATORY = r"^(J0[0-9]|J1[0-8]|J2[0-2]|U07)"


# 1. READ ----------------------------------------------------------------------


def _downcast_integers(frame: pl.DataFrame) -> pl.DataFrame:
    casts = []
    for name in frame.columns:
        series = frame[name]
        if not series.dtype.is_integer() or series.null_count() == frame.height:
            continue
        low = frame[name].min()
        high = frame[name].max()
        target = next(t for t, lo, hi in INTEGER_RANGES if lo <= low and high <= hi)
        casts.append(pl.col(name).cast(target))
    return frame.with_columns(casts) if casts else frame


def read_his(
    path: str | Path,
    columns: Sequence[str] | None = None,
    dimensions: bool = True,
) -> dict[str, pl.DataFrame]:
    """Decode a HIS-MINSA outpatient morbidity workbook (Power Pivot model).

    The fact table is decoded one column at a time from a model unpacked to
    disk, which keeps memory bounded on the large yearly cubes. Integer
    columns are downcast to the smallest type that holds their range,
    dictionary-encoded text becomes plain text, and ``casos`` and
    ``Atendidos`` stay Int64.

    Parameters
    ----------
    path : str or Path
        ``MORBILIDAD <year> HISMINSA.xlsx`` from REUNIS. A workbook can hold
        more than one calendar year; use the ``anio`` column, not the name.
    columns : sequence of str, optional
        Fact columns to decode. All by default. `clean_his` needs all.
    dimensions : bool
        Also decode the dimension tables (default True).

    Returns
    -------
    dict of str to polars.DataFrame
        The fact table under ``"TRAMAHIS_CUBOS_OGEI_MORBILIDAD"`` and one
        frame per dimension. A dimension that fails to decode is left out
        with a warning; the facility table ``RENAES`` needs
        pbixray>=0.15.6.

    Raises
    ------
    ImportError
        If the optional dependency pbixray is not installed.
    SchemaError
        If the model has no fact table or `columns` names unknown columns.
    """
    pbixray = load_pbixray()
    tables: dict[str, pl.DataFrame] = {}
    with pbixray(str(path), on_disk=True) as model:
        names = list(model.tables)
        if HIS_FACT_TABLE not in names:
            raise SchemaError("HIS model tables", [HIS_FACT_TABLE], [])
        schema = model.schema
        available = [
            c
            for c in schema.loc[schema["TableName"] == HIS_FACT_TABLE, "ColumnName"]
            if c != "RowNumber"
        ]
        if columns is not None:
            unknown = set(columns) - set(available)
            if unknown:
                raise SchemaError(f"HIS {HIS_FACT_TABLE}", [], unknown)
            available = [c for c in available if c in set(columns)]
        cell = pl.concat(
            [
                pl.from_pandas(
                    model.get_table(
                        HIS_FACT_TABLE,
                        columns=[c],
                        strings_as_categorical=True,
                    )
                )
                for c in available
            ],
            how="horizontal",
        )
        if dimensions:
            for name in names:
                if name == HIS_FACT_TABLE:
                    continue
                try:
                    tables[name] = pl.from_pandas(model.get_table(name))
                except Exception as exc:
                    warnings.warn(
                        f"HIS dimension {name!r} could not be decoded: {exc}",
                        stacklevel=2,
                    )
    cell = _downcast_integers(cell)
    cell = cell.with_columns(
        [
            pl.col(c).cast(pl.Utf8)
            for c in cell.columns
            if cell[c].dtype in (pl.Categorical, pl.Enum)
        ]
    )
    cell = cell.with_columns(
        [pl.col(c).cast(pl.Int64) for c in ("casos", "Atendidos") if c in cell.columns]
    )
    tables[HIS_FACT_TABLE] = cell
    return tables


# 2. CLEAN ---------------------------------------------------------------------


def _load_taxonomy(taxonomy: str | Path | list | None) -> list[dict]:
    if taxonomy is None:
        return []
    if isinstance(taxonomy, (str, Path)):
        return json.loads(Path(taxonomy).read_text(encoding="utf-8"))
    return list(taxonomy)


def his_diagnosis_dictionary(
    cie: pl.DataFrame,
    taxonomy: str | Path | list | None = None,
    cie_bm: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Diagnosis crosswalk: ``cod_item`` to ICD-10 labels and tracer groups.

    Parameters
    ----------
    cie : polars.DataFrame
        The ``CIE X`` dimension.
    taxonomy : str, Path or list of dict, optional
        Tracer taxonomy: a list of ``{"key", "label_es", "domain",
        "icd10_dotless_prefixes"}`` records, or a JSON file holding one. Each
        code gets the group of its longest matching prefix. Without it the
        tracer columns are null.
    cie_bm : polars.DataFrame, optional
        The ``CIE BM`` dimension; adds ``gbd_grupo_cie_bm``.

    Returns
    -------
    polars.DataFrame
        One row per ``cod_item`` with ``desc_cie``, ``cap_cie``,
        ``desc_cap_cie``, ``gru_cie``, ``desc_gru_cie``, ``grupo_trazador``,
        ``grupo_trazador_label``, ``dominio_trazador`` and ``es_infeccioso``
        (ICD-10 chapter 01, a tracer group, or J00-J22 and U07). Every code
        that matches a taxonomy group is flagged ``es_infeccioso``, so a
        taxonomy should list infectious tracer groups only.
    """
    check_columns(cie.columns, HIS_DIMENSION_COLUMNS["CIE X"], "HIS CIE X")
    dictionary = (
        cie.select(
            pl.col("CODIGO").cast(pl.Utf8).alias("cod_item"),
            pl.col("DESC_CIEX").alias("desc_cie"),
            pl.col("COD_CAP").alias("cap_cie"),
            pl.col("DESC_CAP").alias("desc_cap_cie"),
            pl.col("COD_GRU").alias("gru_cie"),
            pl.col("DESC_GRU").alias("desc_gru_cie"),
        )
        .unique(subset=["cod_item"], keep="first", maintain_order=True)
        .sort("cod_item")
    )
    prefixes = sorted(
        [
            (
                prefix,
                group["key"],
                group.get("label_es", group["key"]),
                group.get("domain", ""),
            )
            for group in _load_taxonomy(taxonomy)
            for prefix in group.get("icd10_dotless_prefixes", [])
        ],
        key=lambda item: len(item[0]),
        reverse=True,
    )
    matches = [
        next(
            (p[1:] for p in prefixes if code is not None and code.startswith(p[0])),
            (None, None, None),
        )
        for code in dictionary["cod_item"].to_list()
    ]
    dictionary = dictionary.with_columns(
        pl.Series("grupo_trazador", [m[0] for m in matches], dtype=pl.Utf8),
        pl.Series("grupo_trazador_label", [m[1] for m in matches], dtype=pl.Utf8),
        pl.Series("dominio_trazador", [m[2] for m in matches], dtype=pl.Utf8),
    ).with_columns(
        es_infeccioso=(
            (
                pl.col("cap_cie")
                .cast(pl.Utf8)
                .str.strip_chars()
                .str.replace(r"\.0+$", "")
                .str.zfill(2)
                == "01"
            )
            | pl.col("grupo_trazador").is_not_null()
            | pl.col("cod_item").str.contains(INFECTIOUS_RESPIRATORY)
        ).fill_null(False)
    )
    if cie_bm is None:
        return dictionary
    check_columns(cie_bm.columns, HIS_DIMENSION_COLUMNS["CIE BM"], "HIS CIE BM")
    groups = cie_bm.select(
        pl.col("cie10").cast(pl.Utf8).alias("cod_item"),
        pl.col("grupo").alias("gbd_grupo_cie_bm"),
    ).unique(subset=["cod_item"], keep="first", maintain_order=True)
    return dictionary.join(
        groups,
        on="cod_item",
        how="left",
        maintain_order="left",
    )


def his_residence_geo(residencia: pl.DataFrame) -> pl.DataFrame:
    """Residence crosswalk: ``ubi_res`` to department, province and district."""
    check_columns(
        residencia.columns,
        HIS_DIMENSION_COLUMNS["RESIDENCIA"],
        "HIS RESIDENCIA",
    )
    return (
        residencia.select(
            normalize_ubigeo(pl.col("Id_Ubigueo_Inei")).alias("ubi_res"),
            "departamento",
            "provincia",
            "distrito",
            "Escenario",
            "frontera",
            "Ambiental",
        )
        .unique(subset=["ubi_res"], keep="first", maintain_order=True)
        .sort("ubi_res")
    )


def clean_his(
    tables: dict[str, pl.DataFrame],
    taxonomy: str | Path | list | None = None,
) -> dict[str, pl.DataFrame]:
    """Clean a decoded HIS-MINSA morbidity model.

    Parameters
    ----------
    tables : dict of str to polars.DataFrame
        Output of `read_his` with all fact columns and dimensions.
    taxonomy : str, Path or list of dict, optional
        Tracer taxonomy passed to `his_diagnosis_dictionary`.

    Returns
    -------
    dict of str to polars.DataFrame
        ``"cells"``: the fact table at its published grain (one row per cell,
        ``casos`` = visits, ``Atendidos`` = visits counted as attended), keys
        as text and ``ubi_res`` as a 6-character ubigeo; ``"diagnoses"``:
        `his_diagnosis_dictionary`; ``"residence"``: `his_residence_geo`.

    Raises
    ------
    SchemaError
        If a required table is absent or the fact or dimension columns differ
        from `HIS_FACT_COLUMNS` and `HIS_DIMENSION_COLUMNS`.
    ValueError
        If any cell has more ``Atendidos`` than ``casos``.
    """
    required = {HIS_FACT_TABLE, "CIE X", "RESIDENCIA"}
    if not required <= set(tables):
        raise SchemaError("HIS model tables", required - set(tables), [])
    cells = tables[HIS_FACT_TABLE]
    check_columns(cells.columns, HIS_FACT_COLUMNS, f"HIS {HIS_FACT_TABLE}")
    cells = cells.with_columns(
        [
            pl.col(c).cast(pl.Utf8)
            for c in cells.columns
            if cells[c].dtype in (pl.Categorical, pl.Enum) or c in HIS_KEY_COLUMNS
        ]
    ).with_columns(
        normalize_ubigeo(pl.col("ubi_res")),
        pl.col("casos").cast(pl.Int64),
        pl.col("Atendidos").cast(pl.Int64),
    )
    over = cells.filter(pl.col("Atendidos") > pl.col("casos")).height
    if over:
        raise ValueError(f"HIS: {over} cells have more Atendidos than casos")
    return {
        "cells": cells.select(HIS_FACT_COLUMNS),
        "diagnoses": his_diagnosis_dictionary(
            tables["CIE X"],
            taxonomy,
            tables.get("CIE BM"),
        ),
        "residence": his_residence_geo(tables["RESIDENCIA"]),
    }


def explode_his(cells: pl.DataFrame | pl.LazyFrame) -> pl.DataFrame | pl.LazyFrame:
    """Expand HIS cells to one row per visit with an ``es_atendido`` flag.

    A cell with ``casos = n`` and ``Atendidos = k`` becomes ``n`` rows, the
    first ``k`` flagged ``es_atendido = 1``. The cube has no person
    identifier, so one row per visit is the finest grain available.

    Parameters
    ----------
    cells : polars.DataFrame or polars.LazyFrame
        ``clean_his(...)["cells"]``.

    Returns
    -------
    polars.DataFrame or polars.LazyFrame
        Same kind as the input, columns `HIS_GRANULAR_COLUMNS`.
    """
    return (
        cells.filter(pl.col("casos") > 0)
        .with_columns(pl.int_ranges(0, pl.col("casos")).alias("__row"))
        .explode("__row")
        .with_columns(
            (pl.col("__row") < pl.col("Atendidos")).cast(pl.Int8).alias("es_atendido")
        )
        .select(HIS_GRANULAR_COLUMNS)
    )
