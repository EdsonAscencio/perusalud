import sys
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import polars as pl

import perusalud as ps

# 1. INPUTS -------------------------------------------------------------------

inei_xlsx = Path(sys.argv[1])
egresos_old = Path(sys.argv[2])
egresos_new = Path(sys.argv[3])
out_dir = Path(__file__).resolve().parent / "img"
out_dir.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "Helvetica Neue",
        "font.size": 8,
        "axes.edgecolor": "#1B1919",
        "axes.linewidth": 0.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": False,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.size": 2,
        "ytick.major.size": 2,
        "figure.facecolor": "white",
    }
)

# 2. INEI POPULATION BY DEPARTMENT, 2026 ----------------------------------------

pop = ps.read_inei_population(inei_xlsx)
dep = (
    pop.filter((pl.col("nivel") == "departamento") & (pl.col("year") == 2026))
    .select("nombre", "poblacion")
    .sort("poblacion")
)
fig, ax = plt.subplots(figsize=(6.0, 5.2))
ax.barh(dep["nombre"].to_list(), (dep["poblacion"] / 1e6).to_list(), color="#2C7FB8")
ax.set_xlabel("Projected population, 30 June 2026 (millions)")
ax.tick_params(axis="y", length=0)
fig.tight_layout()
fig.savefig(out_dir / "inei_population_by_department.png", dpi=200)
plt.close(fig)

# 3. HOSPITAL DISCHARGES PER YEAR, 2002-2025 --------------------------------------

egresos = pl.concat(
    [
        ps.clean_egresos(ps.read_egresos(egresos_old)).collect(),
        ps.clean_egresos(ps.read_egresos(egresos_new)).collect(),
    ],
    how="vertical_relaxed",
)
per_year = egresos.filter(pl.col("anio") <= 2025).group_by("anio").len().sort("anio")
fig, ax = plt.subplots(figsize=(6.0, 3.0))
ax.plot(
    per_year["anio"].to_list(),
    (per_year["len"] / 1e3).to_list(),
    color="#2C7FB8",
    linewidth=1.2,
    marker="o",
    markersize=2.5,
)
ax.axvline(2015.5, color="#ADB6B6", linewidth=0.8, linestyle="--")
ax.text(2015.7, 40, "2016-2026 workbook", va="bottom", fontsize=7, color="#1B1919")
ax.text(
    2015.3,
    40,
    "2002-2015 workbook",
    va="bottom",
    ha="right",
    fontsize=7,
    color="#1B1919",
)
ax.set_xlabel("Year of discharge")
ax.set_ylabel("Hospital discharges (thousands)")
ax.set_ylim(bottom=0)
fig.tight_layout()
fig.savefig(out_dir / "egresos_discharges_per_year.png", dpi=200)
plt.close(fig)

# 4. DISCHARGES BY ICD-10 CHAPTER, 2016-2025 --------------------------------------

chapters = (
    egresos.filter((pl.col("anio") >= 2016) & (pl.col("anio") <= 2025))
    .filter(pl.col("cie_desc_cap_unified").is_not_null())
    .group_by("cie_desc_cap_unified")
    .len()
    .sort("len", descending=True)
    .head(10)
    .with_columns(
        pl.col("cie_desc_cap_unified")
        .str.replace(r"^CAPITULO [IVXL]+:\s*", "")
        .str.to_lowercase()
        .alias("chapter")
    )
    .sort("len")
)
fig, ax = plt.subplots(figsize=(6.0, 4.4))
ax.barh(
    [textwrap.fill(c[:1].upper() + c[1:], 42) for c in chapters["chapter"].to_list()],
    (chapters["len"] / 1e6).to_list(),
    color="#2C7FB8",
)
ax.set_xlabel("Hospital discharges, 2016-2025 (millions)")
ax.tick_params(axis="y", length=0)
fig.tight_layout()
fig.savefig(out_dir / "egresos_top_icd10_chapters.png", dpi=200)
plt.close(fig)
