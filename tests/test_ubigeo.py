import polars as pl

from perusalud import normalize_ubigeo, ubigeo_level


def test_normalize_scalars() -> None:
    assert normalize_ubigeo(10101) == "010101"
    assert normalize_ubigeo("10101") == "010101"
    assert normalize_ubigeo(" 150101 ") == "150101"
    assert normalize_ubigeo("10101.0") == "010101"


def test_normalize_series_keeps_name_and_nulls() -> None:
    series = pl.Series("res_hab", [10101, 150101, None])
    out = normalize_ubigeo(series)
    assert out.name == "res_hab"
    assert out.to_list() == ["010101", "150101", None]


def test_normalize_expression_on_floats() -> None:
    frame = pl.DataFrame({"code": [10101.0, 250301.0]})
    out = frame.select(normalize_ubigeo(pl.col("code"))).to_series().to_list()
    assert out == ["010101", "250301"]


def test_levels() -> None:
    series = pl.Series(["000000", "10000", "010100", "010101", None])
    assert ubigeo_level(series).to_list() == [
        "nacional",
        "departamento",
        "provincia",
        "distrito",
        None,
    ]
    assert ubigeo_level(150101) == "distrito"
    frame = pl.DataFrame({"u": ["150100"]})
    assert frame.select(ubigeo_level(pl.col("u"))).item() == "provincia"


def test_blank_codes_become_null() -> None:
    series = pl.Series(["", "   ", "010101", None])
    assert normalize_ubigeo(series).to_list() == [None, None, "010101", None]
    assert ubigeo_level(series).to_list() == [None, None, "distrito", None]
    assert normalize_ubigeo(" ") is None


def test_padded_codes_are_unchanged() -> None:
    series = pl.Series(["000000", "010101", "150101", "250301"])
    assert normalize_ubigeo(series).to_list() == series.to_list()
