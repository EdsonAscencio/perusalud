from typing import overload

import polars as pl

UBIGEO_LEVELS = ("nacional", "departamento", "provincia", "distrito")


def _normalize_expr(expr: pl.Expr) -> pl.Expr:
    text = expr.cast(pl.Utf8).str.strip_chars().str.replace(r"\.0+$", "")
    return pl.when(text != "").then(text.str.zfill(6))


def _level_expr(expr: pl.Expr) -> pl.Expr:
    code = _normalize_expr(expr)
    return (
        pl.when(code.is_null())
        .then(pl.lit(None, dtype=pl.Utf8))
        .when(code == "000000")
        .then(pl.lit("nacional"))
        .when(code.str.ends_with("0000"))
        .then(pl.lit("departamento"))
        .when(code.str.ends_with("00"))
        .then(pl.lit("provincia"))
        .otherwise(pl.lit("distrito"))
    )


@overload
def normalize_ubigeo(x: pl.Expr) -> pl.Expr: ...
@overload
def normalize_ubigeo(x: pl.Series) -> pl.Series: ...
@overload
def normalize_ubigeo(x: str | int) -> str: ...


def normalize_ubigeo(x: pl.Expr | pl.Series | str | int) -> pl.Expr | pl.Series | str:
    """Return an INEI ubigeo as a 6-character, zero-padded string.

    Integer storage drops the leading zero of departments 01-09 (``10101``
    for Amazonas, Chachapoyas, Chachapoyas). This restores it.

    Parameters
    ----------
    x : polars.Expr, polars.Series, str or int
        Ubigeo codes stored as text, integers or floats.

    Returns
    -------
    polars.Expr, polars.Series or str
        Same kind as the input; nulls, empty and whitespace-only codes
        become null.
    """
    if isinstance(x, pl.Expr):
        return _normalize_expr(x)
    if isinstance(x, pl.Series):
        return x.to_frame().select(_normalize_expr(pl.col(x.name))).to_series()
    return pl.select(_normalize_expr(pl.lit(x))).item()


@overload
def ubigeo_level(x: pl.Expr) -> pl.Expr: ...
@overload
def ubigeo_level(x: pl.Series) -> pl.Series: ...
@overload
def ubigeo_level(x: str | int) -> str: ...


def ubigeo_level(x: pl.Expr | pl.Series | str | int) -> pl.Expr | pl.Series | str:
    """Classify a ubigeo as nacional, departamento, provincia or distrito.

    ``000000`` is the national row, ``DD0000`` a department, ``DDPP00`` a
    province and any other code a district.

    Parameters
    ----------
    x : polars.Expr, polars.Series, str or int
        Ubigeo codes; normalised with `normalize_ubigeo` first.

    Returns
    -------
    polars.Expr, polars.Series or str
        Same kind as the input.
    """
    if isinstance(x, pl.Expr):
        return _level_expr(x)
    if isinstance(x, pl.Series):
        return x.to_frame().select(_level_expr(pl.col(x.name))).to_series()
    return pl.select(_level_expr(pl.lit(x))).item()
