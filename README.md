# perusalud

[Leer en español](README.es.md)

**Turn Peru's public health files into clean, analysis-ready tables.**

Peru publishes a lot of health data, but in shapes that are hard to use: hospital
discharges and outpatient visits come as Excel workbooks whose data sit inside a hidden
Power Pivot model, death certificates come as one large CSV with district names typed
by hand, and population denominators come as a formatted report. `perusalud` reads
those files and gives you tidy [polars](https://pola.rs) tables (or Parquet files for R)
that share one district code, so they join with each other.

| Source | Publisher | What you get |
|---|---|---|
| District population projections 2018-2026 | INEI | one row per district (ubigeo) and year; the package can download it for you |
| SINADEF open death certificates | MINSA | one row per death, INEI ubigeo of residence and occurrence, cleaned cause chain |
| Hospital discharges (egresos hospitalarios) 2002-2026 | MINSA (REUNIS) | one schema across both publication workbooks |
| Outpatient morbidity (HIS-MINSA) | MINSA (REUNIS) | cell-level table, diagnosis and residence look-ups, optional one row per visit |

**perusalud ships code only, never data.** You download each file from the official
portal (step-by-step below). The project is not affiliated with, endorsed by or
maintained by MINSA, INEI or any Peruvian government body.

> **En español.** `perusalud` lee los archivos públicos de salud del Perú (proyecciones
> de población del INEI, defunciones SINADEF, egresos hospitalarios y morbilidad HIS
> del REUNIS) y los devuelve como tablas limpias con el mismo ubigeo INEI de 6 dígitos,
> listas para unir y analizar en Python o en R. No incluye datos: cada archivo se
> descarga del portal oficial.

## What it looks like

All three figures were drawn from the public workbooks with `perusalud` itself
(`docs/make_figures.py`).

![Projected population by department, 2026](docs/img/inei_population_by_department.png)

*INEI projected population by department, 30 June 2026 (`read_inei_population`).*

![Hospital discharges per year, 2002-2025](docs/img/egresos_discharges_per_year.png)

*Hospital discharges reported to MINSA's REUNIS per year, 2002-2025, from the two
publication workbooks joined into one schema by `clean_egresos`. The 2020 dip is the
COVID-19 pandemic.*

![Hospital discharges by ICD-10 chapter, 2016-2025](docs/img/egresos_top_icd10_chapters.png)

*The ten ICD-10 chapters with most hospital discharges, 2016-2025.*

## Install

`perusalud` is installed straight from GitHub, so [Git](https://git-scm.com/downloads)
must be installed and on your `PATH` (`git --version` should print a version):

```bash
pip install "perusalud @ git+https://github.com/EdsonAscencio/perusalud"            # INEI and SINADEF
pip install "perusalud[cubes] @ git+https://github.com/EdsonAscencio/perusalud"     # adds egresos and HIS
```

Python 3.10 or later. If you will read the MINSA workbooks (hospital discharges or
HIS morbidity), install the second line, with the `[cubes]` extra: it adds
[pbixray](https://github.com/Hugoberry/pbixray), which decodes the Power Pivot model
inside those workbooks. Without it, `read_egresos` and `read_his` stop with an
`ImportError` that repeats this command.

## Getting the files

**INEI population.** `perusalud inei download DEST` fetches the workbook from the
[gob.pe publication page](https://www.gob.pe/institucion/inei/informes-publicaciones/6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-departamento-provincia-y-distrito-2018-2026).
You can also download the `.xlsx` from that page by hand.

**SINADEF.** On [datosabiertos.gob.pe](https://www.datosabiertos.gob.pe) search for
the dataset "Informacion de fallecidos del Sistema Informatico Nacional de
Defunciones - SINADEF" and download the CSV. The portal blocks scripted downloads,
so this step is manual; perusalud does not try to get around that.

**Hospital discharges.** On the [REUNIS portal](https://www.minsa.gob.pe/reunis/?op=3&niv=3&tbl=4)
go to *Prestaciones en Salud > Emergencias y Hospitalizacion > Egresos* and download
`EGRESOS_2002-2015.xlsx` and `EGRESOS_2016-2026.xlsx`.

**Outpatient morbidity.** On the [REUNIS portal](https://www.minsa.gob.pe/reunis/?op=3&niv=6&tbl=1)
go to *Prestaciones en Salud > Morbilidad > Morbilidad General* and download one
`MORBILIDAD <year> HISMINSA.xlsx` per year. The latest workbook can hold more than
one calendar year; use the `anio` column.

The MINSA workbooks keep their data in an embedded Power Pivot model, not in the
sheets; perusalud decodes that model with [pbixray](https://github.com/Hugoberry/pbixray).

## Quick start (command line)

```bash
perusalud inei download raw/ --name poblacion.xlsx
perusalud inei clean raw/poblacion.xlsx -o poblacion.parquet
perusalud sinadef clean raw/fallecidos_sinadef.csv --inei raw/poblacion.xlsx -o sinadef.parquet
perusalud egresos clean raw/EGRESOS_2016-2026.xlsx -o egresos_2016_2026.parquet
perusalud egresos clean raw/EGRESOS_2002-2015.xlsx --ciex raw/EGRESOS_2016-2026.xlsx -o egresos_2002_2015.parquet
perusalud his clean "raw/MORBILIDAD 2023 HISMINSA.xlsx" -o his_2023.parquet
perusalud his clean "raw/MORBILIDAD 2023 HISMINSA.xlsx" --taxonomy taxonomy.json --crosswalk-dir his_2023_crosswalks/ -o his_2023.parquet
```

`inei download` prints the path it saved; without `--name` the file keeps the name it
has on gob.pe. Save the SINADEF CSV as `raw/fallecidos_sinadef.csv` (or change the
command to the name you used).

`--ciex` matters for the 2002-2015 workbook. Its own ICD-10 catalogue uses
non-standard chapter assignments, so the `cie_*_unified` columns are filled from the
`CIEX` table of the 2016-2026 workbook. Without `--ciex` those columns are left
empty (null) for 2002-2015.

`--taxonomy` takes a JSON file that groups ICD-10 codes into tracer groups for HIS
(columns `grupo_trazador`, `grupo_trazador_label` and `dominio_trazador` of the
diagnosis crosswalk, `diagnoses.parquet`, written with `--crosswalk-dir`). It is a list
of groups; each code gets the group of its longest matching prefix, and prefixes are
written without the dot:

```json
[
  {"key": "dengue", "label_es": "Dengue", "domain": "vectorial",
   "icd10_dotless_prefixes": ["A90", "A91"]},
  {"key": "ira", "label_es": "Infección respiratoria aguda", "domain": "respiratorio",
   "icd10_dotless_prefixes": ["J00", "J01", "J02", "J03", "J04", "J05", "J06"]}
]
```

Every code in a taxonomy group is also flagged `es_infeccioso`, so list infectious
groups only. Without `--taxonomy` the tracer columns are null.

Run `perusalud <source> clean --help` for the options (multiple-cause table,
discharge cells instead of rows, one row per visit, crosswalk output).

## Quick start (Python)

```python
import perusalud as ps

pop = ps.read_inei_population("raw/poblacion.xlsx")
deaths = ps.clean_sinadef(ps.read_sinadef("raw/fallecidos_sinadef.csv"), pop).collect()
causes = ps.sinadef_causes_long(ps.read_sinadef("raw/fallecidos_sinadef.csv")).collect()

new = ps.read_egresos("raw/EGRESOS_2016-2026.xlsx")
egresos = ps.clean_egresos(new).collect()
egresos_old = ps.clean_egresos(
    ps.read_egresos("raw/EGRESOS_2002-2015.xlsx"),
    ciex=new["CIEX"],  # without ciex=, the cie_*_unified columns are null
).collect()

his = ps.clean_his(ps.read_his("raw/MORBILIDAD 2023 HISMINSA.xlsx"))
his_tracers = ps.clean_his(
    ps.read_his("raw/MORBILIDAD 2023 HISMINSA.xlsx"),
    taxonomy="taxonomy.json",  # tracer groups in his_tracers["diagnoses"]
)
visits = ps.explode_his(his["cells"])
```

## Quick start (R)

perusalud is a Python tool; R users read the Parquet files the command line writes.

```r
library(arrow)
library(dplyr)

deaths <- read_parquet("sinadef.parquet")
pop <- read_parquet("poblacion.parquet")

deaths_by_district <- deaths %>%
  filter(!is.na(ubigeo_res)) %>%
  count(ubigeo_res, anio_def, name = "defunciones")

mortality <- pop %>%
  filter(nivel == "distrito") %>%
  inner_join(deaths_by_district, by = c("ubigeo" = "ubigeo_res", "year" = "anio_def")) %>%
  mutate(tasa_100k = defunciones / poblacion * 1e5)
```

The population file holds the national, department and province totals as well as
the districts; `filter(nivel == "distrito")` keeps the districts only, so no death is
counted against an aggregate row.

## District code columns

Every output below stores the INEI ubigeo as a 6-character text code, so any two
of them join directly.

| Source | Table | Ubigeo column(s) |
|---|---|---|
| INEI population | `read_inei_population` | `ubigeo` (with `nivel`: nacional, departamento, provincia, distrito) |
| SINADEF | `clean_sinadef` | `ubigeo_res` (residence), `ubigeo_occ` (place of death) |
| Hospital discharges | `clean_egresos` | `ubigeo` (residence of the patient) |
| HIS morbidity | `clean_his(...)["cells"]`, `["residence"]` | `ubi_res` (residence of the patient) |

`ubigeo_reniec_DO_NOT_JOIN` in SINADEF is a RENIEC code, not an INEI ubigeo; do not
join on it.

## What the cleaning does

- **Ubigeo**: every code is a 6-character, zero-padded INEI string
  (`normalize_ubigeo`, `ubigeo_level`).
- **SINADEF**: age in years and age groups, ICD-10 codes without dots, the last
  coded line of the cause chain as a *provisional* underlying cause (not an
  ACME-selected one), and INEI ubigeo geocoded from department, province and
  district names. `COD_UBIGEO_DOMICILIO` is a RENIEC code on a different
  numbering and is kept only as `ubigeo_reniec_DO_NOT_JOIN`.
- **Egresos**: dimension joins, one row per discharge, a common 2002-2026 schema,
  and ICD-10 chapters re-mapped to the 2016-2026 catalogue (`cie_*_unified`).
- **HIS**: text keys, a check that attended visits never exceed visits, and
  diagnosis and residence crosswalks.

Every `clean_*` function checks the input columns against the layout it was
written for and raises `perusalud.SchemaError` naming the missing and unexpected
columns. MINSA renames columns between releases; a silent remap would be worse.

## Data licences

perusalud is MIT licensed. The data are not part of it and keep the terms of their
publishers:

- SINADEF open data: Open Data Commons Attribution License (ODC-BY), as published
  on datosabiertos.gob.pe. Cite MINSA.
- INEI population projections: published by INEI on gob.pe; cite INEI.
- REUNIS hospital discharges and HIS morbidity: published by MINSA; check the
  portal terms and cite MINSA.
