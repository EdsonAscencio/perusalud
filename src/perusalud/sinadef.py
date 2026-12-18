from pathlib import Path

import polars as pl

from perusalud.errors import check_columns

SINADEF_COLUMNS = (
    "N",
    "DEPARTAMENTO_FALLECIMIENTO",
    "PROVINCIA_FALLECIMIENTO",
    "DISTRITO_FALLECIMIENTO",
    "TIPO_CDEF",
    "TIPO_SEGURO",
    "SEXO",
    "TIEMPO_EDAD",
    "EDAD",
    "ESTADO_CIVIL",
    "NIVEL_DE_INSTRUCCION",
    "ETNIA",
    "COD_UBIGEO_DOMICILIO",
    "PAIS_DOMICILIO",
    "DEPARTAMENTO_DOMICILIO",
    "PROVINCIA_DOMICILIO",
    "DISTRITO_DOMICILIO",
    "FECHA",
    "ANIO",
    "MES",
    "TIPO_LUGAR",
    "INSTITUCION",
    "MUERTE_VIOLENTA",
    "NECROPSIA",
    "DEBIDO_CAUSA_A",
    "CAUSA_A_CIEX",
    "DEBIDO_CAUSA_B",
    "CAUSA_B_CIEX",
    "DEBIDO_CAUSA_C",
    "CAUSA_C_CIEX",
    "DEBIDO_CAUSA_D",
    "CAUSA_D_CIEX",
    "DEBIDO_CAUSA_E",
    "CAUSA_E_CIEX",
    "DEBIDO_CAUSA_F",
    "CAUSA_F_CIEX",
)
CAUSE_LINES = ("A", "B", "C", "D", "E", "F")
BLANK = "SIN REGISTRO"
PLACE_NAME_ALIASES = (
    ("LIMA METROPOLITANA", "LIMA"),
    ("PROVINCIA CONSTITUCIONAL DEL CALLAO", "CALLAO"),
    ("RAYMONDI", "RAIMONDI"),
    ("NAZCA", "NASCA"),
    ("CARLOS F FITZCARRALD", "CARLOS FERMIN FITZCARRALD"),
    ("SANTA RITA DE SIHUAS", "SANTA RITA DE SIGUAS"),
    ("SAN FCO DE ASIS DE YARUSYACAN", "SAN FRANCISCO DE ASIS DE YARUSYACAN"),
    ("HUAILLATI", "HUAYLLATI"),
    ("HUALLAY GRANDE", "HUAYLLAY GRANDE"),
)
AGE_UNIT_DIVISORS = {
    "AÑOS": 1.0,
    "MESES": 12.0,
    "DIAS": 365.25,
    "HORAS": 8766.0,
    "MINUTOS": 525960.0,
    "SEGUNDOS": 31557600.0,
}
AGE_GROUP_BREAKS = (
    (1, "<1"),
    (5, "1-4"),
    (10, "5-9"),
    (15, "10-14"),
    (20, "15-19"),
    (25, "20-24"),
    (30, "25-29"),
    (35, "30-34"),
    (40, "35-39"),
    (45, "40-44"),
    (50, "45-49"),
    (55, "50-54"),
    (60, "55-59"),
    (65, "60-64"),
    (70, "65-69"),
    (75, "70-74"),
    (80, "75-79"),
    (85, "80-84"),
)
SEX_CODES = {"MASCULINO": "M", "FEMENINO": "F", "INDETERMINADO": "I"}
SINADEF_CLEAN_COLUMNS = (
    "uid",
    "fuente",
    "fecha_def",
    "anio_def",
    "mes_def",
    "sexo",
    "edad_valor",
    "edad_unidad",
    "edad_anios",
    "grupo_edad",
    "ubigeo_res",
    "dep_res",
    "ubigeo_occ",
    "ubigeo_reniec_DO_NOT_JOIN",
    "causa_a_ciex",
    "underlying_last_line",
    "coding_method",
    "chain_depth",
    "etnia",
    "nivel_instruccion",
    "tipo_seguro",
    "estado_civil",
    "tipo_lugar",
    "institucion",
    "muerte_violenta",
    "necropsia",
    "tipo_cdef",
    "pais_domicilio",
)


# 1. READ ----------------------------------------------------------------------


def read_sinadef(path: str | Path) -> pl.LazyFrame:
    """Scan the SINADEF open-data death certificate CSV lazily.

    Every column is read as text, as published, so that no value is lost to
    type inference.

    Parameters
    ----------
    path : str or Path
        The CSV downloaded from datosabiertos.gob.pe.

    Returns
    -------
    polars.LazyFrame
        One row per registered death, raw column names.
    """
    return pl.scan_csv(path, infer_schema=False, encoding="utf8")


# 2. FIELD TRANSFORMS ----------------------------------------------------------


def canonical_place_name(expr: pl.Expr) -> pl.Expr:
    """Canonicalise a department, province or district name for matching.

    Removes a trailing INEI footnote marker (``" 18/"``) and periods, turns
    every hyphen into a space, collapses every run of whitespace, trims,
    strips accents, upper-cases and applies a short list of audited
    spelling aliases (`PLACE_NAME_ALIASES`). The same transform is applied
    to the INEI and SINADEF sides of the join.

    Parameters
    ----------
    expr : polars.Expr
        Text expression.

    Returns
    -------
    polars.Expr
    """
    out = (
        expr.str.replace(r"\s*[0-9]+/\s*$", "")
        .str.replace_all(".", "", literal=True)
        .str.replace_all("-", " ", literal=True)
        .str.replace_all(r"\s+", " ")
        .str.strip_chars(" ")
        .str.normalize("NFKD")
        .str.replace_all(r"\p{M}", "")
        .str.to_uppercase()
    )
    for old, new in PLACE_NAME_ALIASES:
        out = out.str.replace_all(old, new, literal=True)
    return out


def normalize_icd10(expr: pl.Expr) -> pl.Expr:
    """Upper-case an ICD-10 code and drop dots and spaces.

    ``"SIN REGISTRO"``, empty or whitespace-only strings and nulls become null.
    """
    return (
        pl.when(expr.is_null() | expr.str.strip_chars().is_in([BLANK, ""]))
        .then(pl.lit(None, dtype=pl.Utf8))
        .otherwise(
            expr.str.replace_all(".", "", literal=True)
            .str.replace_all(" ", "", literal=True)
            .str.to_uppercase()
        )
    )


def age_in_years(value: pl.Expr, unit: pl.Expr) -> pl.Expr:
    """Convert ``EDAD`` with its ``TIEMPO_EDAD`` unit to fractional years.

    Unknown units and results outside 0-125 years become null.
    """
    years = value.cast(pl.Float64, strict=False) / unit.replace_strict(
        AGE_UNIT_DIVISORS,
        default=None,
        return_dtype=pl.Float64,
    )
    return pl.when((years < 0) | (years > 125)).then(None).otherwise(years)


def age_group(years: pl.Expr) -> pl.Expr:
    """Five-year age groups with ``<1`` and ``1-4`` split, top group ``85+``."""
    out = pl.lit("85+")
    for upper, label in reversed(AGE_GROUP_BREAKS):
        out = pl.when(years < upper).then(pl.lit(label)).otherwise(out)
    return pl.when(years.is_null()).then(pl.lit(None, dtype=pl.Utf8)).otherwise(out)


def _blank_to_null(name: str) -> pl.Expr:
    return (
        pl.when(pl.col(name) == BLANK)
        .then(pl.lit(None, dtype=pl.Utf8))
        .otherwise(pl.col(name))
    )


def _reniec_code(name: str) -> pl.Expr:
    parts = pl.col(name).str.split("-")
    padded = [
        parts.list.get(k, null_on_oob=True).str.zfill(2).str.slice(0, 2)
        for k in (2, 3, 4)
    ]
    return (
        pl.when(pl.col(name).str.count_matches("-", literal=True) >= 5)
        .then(pl.concat_str(padded))
        .otherwise(pl.lit(None, dtype=pl.Utf8))
    )


# 3. INEI NAME LOOKUP ----------------------------------------------------------


def inei_name_lookup(inei: pl.DataFrame) -> pl.DataFrame:
    """Build the canonical (department, province, district) -> ubigeo table.

    Parameters
    ----------
    inei : polars.DataFrame
        Output of `read_inei_population` (columns ``ubigeo``, ``nivel``,
        ``nombre``), or an existing lookup with columns ``ubigeo``, ``dep``,
        ``prov`` and ``dist``.

    Returns
    -------
    polars.DataFrame
        Columns ``ubigeo``, ``dep``, ``prov``, ``dist``; one row per district.

    Raises
    ------
    ValueError
        If two districts share the same canonical name triple.
    """
    if {"ubigeo", "dep", "prov", "dist"} <= set(inei.columns):
        lookup = inei.select("ubigeo", "dep", "prov", "dist")
    else:
        check_columns(
            set(inei.columns) & {"ubigeo", "nivel", "nombre"},
            {"ubigeo", "nivel", "nombre"},
            "INEI population (geocoding reference)",
        )
        names = inei.select("ubigeo", "nivel", "nombre").unique()
        lookup = (
            names.filter(pl.col("nivel") == "distrito")
            .with_columns(
                dep_code=pl.col("ubigeo").str.slice(0, 2) + "0000",
                prov_code=pl.col("ubigeo").str.slice(0, 4) + "00",
            )
            .join(
                names.filter(pl.col("nivel") == "departamento").select(
                    dep_code="ubigeo",
                    dep_name="nombre",
                ),
                on="dep_code",
                how="inner",
            )
            .join(
                names.filter(pl.col("nivel") == "provincia").select(
                    prov_code="ubigeo",
                    prov_name="nombre",
                ),
                on="prov_code",
                how="inner",
            )
            .select(
                "ubigeo",
                dep=canonical_place_name(pl.col("dep_name")),
                prov=canonical_place_name(pl.col("prov_name")),
                dist=canonical_place_name(pl.col("nombre")),
            )
            .sort("ubigeo")
        )
    collisions = lookup.height - lookup.select("dep", "prov", "dist").n_unique()
    if collisions:
        raise ValueError(
            f"INEI name lookup: {collisions} district name triples are not unique"
        )
    return lookup


# 4. CLEAN ---------------------------------------------------------------------


def _geocode(lf: pl.LazyFrame, lookup: pl.LazyFrame, suffix: str, axis: str):
    keys = [f"__{axis}_dep", f"__{axis}_prov", f"__{axis}_dist"]
    return lf.with_columns(
        canonical_place_name(pl.col(f"DEPARTAMENTO_{suffix}")).alias(keys[0]),
        canonical_place_name(pl.col(f"PROVINCIA_{suffix}")).alias(keys[1]),
        canonical_place_name(pl.col(f"DISTRITO_{suffix}")).alias(keys[2]),
    ).join(
        lookup.select(pl.col("ubigeo").alias(f"ubigeo_{axis}"), "dep", "prov", "dist"),
        left_on=keys,
        right_on=["dep", "prov", "dist"],
        how="left",
    )


def clean_sinadef(
    lf: pl.LazyFrame | pl.DataFrame,
    inei: pl.DataFrame,
) -> pl.LazyFrame:
    """Harmonise SINADEF open data to one row per death.

    - Age to fractional years (``edad_anios``) and age groups.
    - ICD-10 codes upper-cased without dots; ``causa_a_ciex`` is the
      immediate cause and ``underlying_last_line`` the last coded line of the
      chain (F back to A). This is a provisional underlying cause
      (``coding_method = "B_last_line_provisional"``), never an
      ACME-selected underlying cause.
    - INEI ubigeo of residence (``ubigeo_res``) and of occurrence
      (``ubigeo_occ``) geocoded from the department, province and district
      names. ``COD_UBIGEO_DOMICILIO`` is a RENIEC code on a different
      numbering; it is kept only as ``ubigeo_reniec_DO_NOT_JOIN``.
    - ``"SIN REGISTRO"`` becomes null; informative values such as
      ``"IGNORADO"`` are kept as published.

    Parameters
    ----------
    lf : polars.LazyFrame or polars.DataFrame
        Output of `read_sinadef`.
    inei : polars.DataFrame
        Output of `read_inei_population`, or a lookup from `inei_name_lookup`.

    Returns
    -------
    polars.LazyFrame
        Columns `SINADEF_CLEAN_COLUMNS`, ordered by the source row number.

    Raises
    ------
    SchemaError
        If the input columns differ from `SINADEF_COLUMNS`.
    """
    lf = lf.lazy()
    check_columns(lf.collect_schema().names(), SINADEF_COLUMNS, "SINADEF")
    lookup = inei_name_lookup(inei).lazy()
    lf = _geocode(lf, lookup, "DOMICILIO", "res")
    lf = _geocode(lf, lookup, "FALLECIMIENTO", "occ")
    years = age_in_years(pl.col("EDAD"), pl.col("TIEMPO_EDAD"))
    underlying = pl.coalesce(
        [normalize_icd10(pl.col(f"CAUSA_{x}_CIEX")) for x in reversed(CAUSE_LINES)]
    )
    depth = pl.sum_horizontal(
        [
            normalize_icd10(pl.col(f"CAUSA_{x}_CIEX")).is_not_null().cast(pl.Int32)
            for x in CAUSE_LINES
        ]
    )
    return lf.sort(
        pl.col("N").cast(pl.Int64, strict=False), maintain_order=True
    ).select(
        uid=pl.lit("sinadef:") + pl.col("N"),
        fuente=pl.lit("sinadef_abierto"),
        fecha_def=pl.col("FECHA").str.to_date("%Y-%m-%d", strict=False),
        anio_def=pl.col("ANIO").cast(pl.Int16, strict=False),
        mes_def=pl.col("MES").cast(pl.Int8, strict=False),
        sexo=pl.col("SEXO").replace_strict(
            SEX_CODES,
            default=None,
            return_dtype=pl.Utf8,
        ),
        edad_valor=pl.col("EDAD").cast(pl.Int32, strict=False),
        edad_unidad=_blank_to_null("TIEMPO_EDAD"),
        edad_anios=years,
        grupo_edad=age_group(years),
        ubigeo_res=pl.col("ubigeo_res"),
        dep_res=pl.col("ubigeo_res").str.slice(0, 2),
        ubigeo_occ=pl.col("ubigeo_occ"),
        ubigeo_reniec_DO_NOT_JOIN=_reniec_code("COD_UBIGEO_DOMICILIO"),
        causa_a_ciex=normalize_icd10(pl.col("CAUSA_A_CIEX")),
        underlying_last_line=underlying,
        coding_method=pl.when(underlying.is_null())
        .then(pl.lit(None, dtype=pl.Utf8))
        .otherwise(pl.lit("B_last_line_provisional")),
        chain_depth=depth,
        etnia=_blank_to_null("ETNIA"),
        nivel_instruccion=_blank_to_null("NIVEL_DE_INSTRUCCION"),
        tipo_seguro=_blank_to_null("TIPO_SEGURO"),
        estado_civil=_blank_to_null("ESTADO_CIVIL"),
        tipo_lugar=_blank_to_null("TIPO_LUGAR"),
        institucion=_blank_to_null("INSTITUCION"),
        muerte_violenta=_blank_to_null("MUERTE_VIOLENTA"),
        necropsia=_blank_to_null("NECROPSIA"),
        tipo_cdef=_blank_to_null("TIPO_CDEF"),
        pais_domicilio=_blank_to_null("PAIS_DOMICILIO"),
    )


def sinadef_causes_long(lf: pl.LazyFrame | pl.DataFrame) -> pl.LazyFrame:
    """Multiple-cause table: one row per coded line of the cause chain.

    Parameters
    ----------
    lf : polars.LazyFrame or polars.DataFrame
        Output of `read_sinadef`.

    Returns
    -------
    polars.LazyFrame
        Columns ``uid``, ``orden`` (A-F), ``orden_num`` (1-6), ``ciex`` and
        ``debido_texto``, ordered by source row and line. Lines whose code is
        ``"SIN REGISTRO"``, blank or missing are dropped.
    """
    lf = lf.lazy()
    check_columns(lf.collect_schema().names(), SINADEF_COLUMNS, "SINADEF")
    lines = [
        lf.filter(normalize_icd10(pl.col(f"CAUSA_{x}_CIEX")).is_not_null()).select(
            uid=pl.lit("sinadef:") + pl.col("N"),
            orden=pl.lit(x),
            orden_num=pl.lit(k, dtype=pl.Int32),
            ciex=normalize_icd10(pl.col(f"CAUSA_{x}_CIEX")),
            debido_texto=_blank_to_null(f"DEBIDO_CAUSA_{x}"),
            __n=pl.col("N").cast(pl.Int64, strict=False),
        )
        for k, x in enumerate(CAUSE_LINES, start=1)
    ]
    return pl.concat(lines).sort(["__n", "orden_num"]).drop("__n")
