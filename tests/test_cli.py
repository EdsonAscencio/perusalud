from pathlib import Path

import polars as pl
import pytest
from test_egresos import tables_2016
from test_his import dims_pandas, fact_pandas

from perusalud import cli, read_inei_population
from perusalud.his import HIS_FACT_TABLE, HIS_GRANULAR_COLUMNS


def test_inei_clean(inei_xlsx: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "pop.parquet"
    assert cli.main(["inei", "clean", str(inei_xlsx), "-o", str(out)]) == 0
    assert pl.read_parquet(out).equals(read_inei_population(inei_xlsx))
    assert "36 rows" in capsys.readouterr().out


def test_inei_download_dispatch(tmp_path: Path, monkeypatch, capsys) -> None:
    calls = []

    def fake(dest, page_url, name=None):
        calls.append((dest, page_url, name))
        return dest / (name or "file.xlsx")

    monkeypatch.setattr(cli, "download_inei_population", fake)
    cli.main(["inei", "download", str(tmp_path), "--page-url", "https://x.test/p"])
    assert calls == [(tmp_path, "https://x.test/p", None)]
    assert "file.xlsx" in capsys.readouterr().out
    cli.main(["inei", "download", str(tmp_path), "--name", "poblacion.xlsx"])
    assert calls[-1][2] == "poblacion.xlsx"
    assert "poblacion.xlsx" in capsys.readouterr().out


def test_sinadef_clean(sinadef_csv: Path, inei_xlsx: Path, tmp_path: Path) -> None:
    out = tmp_path / "sinadef.parquet"
    causes = tmp_path / "causes.parquet"
    cli.main(
        [
            "sinadef",
            "clean",
            str(sinadef_csv),
            "--inei",
            str(inei_xlsx),
            "-o",
            str(out),
            "--causes-output",
            str(causes),
        ]
    )
    frame = pl.read_parquet(out)
    assert frame.height == 5
    assert frame["ubigeo_res"].null_count() == 1
    assert pl.read_parquet(causes).height == 6
    pop = tmp_path / "pop.parquet"
    read_inei_population(inei_xlsx).write_parquet(pop)
    again = tmp_path / "again.parquet"
    args = ["sinadef", "clean", str(sinadef_csv), "--inei", str(pop)]
    cli.main([*args, "-o", str(again)])
    assert pl.read_parquet(again).equals(frame)


def test_egresos_clean(fake_pbixray: dict, tmp_path: Path) -> None:
    fake_pbixray["tables"] = {k: v.to_pandas() for k, v in tables_2016().items()}
    out = tmp_path / "egresos.parquet"
    cli.main(["egresos", "clean", "EGRESOS.xlsx", "-o", str(out)])
    assert pl.read_parquet(out).height == 3
    cells = tmp_path / "cells.parquet"
    cli.main(["egresos", "clean", "EGRESOS.xlsx", "-o", str(cells), "--cells"])
    assert pl.read_parquet(cells)["casos"].sum() == 3


def test_his_clean(fake_pbixray: dict, tmp_path: Path) -> None:
    fake_pbixray["tables"] = {HIS_FACT_TABLE: fact_pandas(), **dims_pandas()}
    out = tmp_path / "his.parquet"
    xw = tmp_path / "xw"
    cli.main(["his", "clean", "H.xlsx", "-o", str(out), "--crosswalk-dir", str(xw)])
    assert pl.read_parquet(out).height == 3
    assert pl.read_parquet(xw / "diagnoses.parquet").height == 4
    assert pl.read_parquet(xw / "residence.parquet").height == 2
    visits = tmp_path / "visits.parquet"
    cli.main(["his", "clean", "H.xlsx", "-o", str(visits), "--visits"])
    assert pl.read_parquet(visits).columns == list(HIS_GRANULAR_COLUMNS)
    assert pl.read_parquet(visits).height == 6


def test_parser_requires_output() -> None:
    with pytest.raises(SystemExit):
        cli.main(["inei", "clean", "file.xlsx"])
