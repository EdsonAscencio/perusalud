import argparse
from collections.abc import Sequence
from pathlib import Path

import polars as pl

from perusalud.egresos import clean_egresos, read_egresos
from perusalud.his import clean_his, explode_his, read_his
from perusalud.inei import (
    INEI_POPULATION_PAGE,
    download_inei_population,
    read_inei_population,
)
from perusalud.sinadef import clean_sinadef, read_sinadef, sinadef_causes_long

# 1. PARSER --------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser of the ``perusalud`` command."""
    parser = argparse.ArgumentParser(
        prog="perusalud",
        description="Read and clean public Peruvian health data into Parquet.",
    )
    sources = parser.add_subparsers(dest="source", required=True)

    inei = sources.add_parser("inei", help="INEI district population projections")
    inei_actions = inei.add_subparsers(dest="action", required=True)
    download = inei_actions.add_parser("download", help="download the workbook")
    download.add_argument("dest", type=Path, help="destination folder")
    download.add_argument("--page-url", default=INEI_POPULATION_PAGE)
    download.add_argument(
        "--name",
        help="file name for the workbook (default: the remote file name)",
    )
    inei_clean = inei_actions.add_parser("clean", help="workbook to long Parquet")
    inei_clean.add_argument("file", type=Path)
    inei_clean.add_argument("-o", "--output", type=Path, required=True)

    sinadef = sources.add_parser("sinadef", help="SINADEF open death certificates")
    sinadef_actions = sinadef.add_subparsers(dest="action", required=True)
    sinadef_clean = sinadef_actions.add_parser("clean", help="CSV to Parquet")
    sinadef_clean.add_argument("file", type=Path)
    sinadef_clean.add_argument(
        "--inei",
        type=Path,
        required=True,
        help="INEI population workbook (.xlsx) or its cleaned Parquet",
    )
    sinadef_clean.add_argument("-o", "--output", type=Path, required=True)
    sinadef_clean.add_argument(
        "--causes-output",
        type=Path,
        help="also write the multiple-cause table (one row per cause line)",
    )

    egresos = sources.add_parser("egresos", help="MINSA hospital discharges")
    egresos_actions = egresos.add_subparsers(dest="action", required=True)
    egresos_clean = egresos_actions.add_parser("clean", help="cube to Parquet")
    egresos_clean.add_argument("file", type=Path)
    egresos_clean.add_argument("-o", "--output", type=Path, required=True)
    egresos_clean.add_argument(
        "--cells",
        action="store_true",
        help="keep 2016-2026 cells with a casos column instead of one row each",
    )
    egresos_clean.add_argument(
        "--ciex",
        type=Path,
        help="2016-2026 workbook whose CIEX table fills cie_*_unified for 2002-2015",
    )

    his = sources.add_parser("his", help="HIS-MINSA outpatient morbidity")
    his_actions = his.add_subparsers(dest="action", required=True)
    his_clean = his_actions.add_parser("clean", help="cube to Parquet")
    his_clean.add_argument("file", type=Path)
    his_clean.add_argument("-o", "--output", type=Path, required=True)
    his_clean.add_argument(
        "--visits",
        action="store_true",
        help="write one row per visit (es_atendido flag) instead of cells",
    )
    his_clean.add_argument("--taxonomy", type=Path, help="tracer taxonomy JSON")
    his_clean.add_argument(
        "--crosswalk-dir",
        type=Path,
        help="also write diagnoses.parquet and residence.parquet here",
    )
    return parser


# 2. COMMANDS ------------------------------------------------------------------


def _write(frame: pl.DataFrame | pl.LazyFrame, output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(frame, pl.LazyFrame):
        frame.sink_parquet(output, compression="zstd")
    else:
        frame.write_parquet(output, compression="zstd")
    rows = pl.scan_parquet(output).select(pl.len()).collect().item()
    print(f"wrote {output} ({rows} rows)")
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``perusalud`` command line interface."""
    args = build_parser().parse_args(argv)
    if args.source == "inei" and args.action == "download":
        target = download_inei_population(
            args.dest,
            page_url=args.page_url,
            name=args.name,
        )
        print(f"wrote {target}")
    elif args.source == "inei":
        _write(read_inei_population(args.file), args.output)
    elif args.source == "sinadef":
        if args.inei.suffix.lower() == ".parquet":
            inei = pl.read_parquet(args.inei)
        else:
            inei = read_inei_population(args.inei)
        raw = read_sinadef(args.file)
        _write(clean_sinadef(raw, inei), args.output)
        if args.causes_output is not None:
            _write(sinadef_causes_long(raw), args.causes_output)
    elif args.source == "egresos":
        ciex = read_egresos(args.ciex)["CIEX"] if args.ciex is not None else None
        cleaned = clean_egresos(
            read_egresos(args.file),
            granular=not args.cells,
            ciex=ciex,
        )
        _write(cleaned, args.output)
    elif args.source == "his":
        cleaned = clean_his(read_his(args.file), taxonomy=args.taxonomy)
        cells = explode_his(cleaned["cells"]) if args.visits else cleaned["cells"]
        _write(cells, args.output)
        if args.crosswalk_dir is not None:
            _write(cleaned["diagnoses"], args.crosswalk_dir / "diagnoses.parquet")
            _write(cleaned["residence"], args.crosswalk_dir / "residence.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
