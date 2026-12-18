# perusalud

Read and clean public Peruvian health data with [polars](https://pola.rs):

| Source | Publisher | What you get |
|---|---|---|
| District population projections 2018-2026 | INEI | long table, one row per ubigeo and year |
| SINADEF open death certificates | MINSA | one row per death, INEI ubigeo of residence and occurrence, cause chain |
| Hospital discharges (egresos hospitalarios) 2002-2026 | MINSA (REUNIS) | one harmonised schema across both publication eras |
| Outpatient morbidity (HIS-MINSA) | MINSA (REUNIS) | cell-level table, diagnosis and residence crosswalks, optional one row per visit |

**perusalud ships code only, no data.** You download each file yourself from the
official portal; the INEI workbook is the one source the package can fetch for you.
The project is not affiliated with, endorsed by or maintained by MINSA, INEI or
any Peruvian government body.

## Install

```bash
pip install perusalud            # INEI and SINADEF
pip install "perusalud[cubes]"   # adds pbixray, needed for egresos and HIS
```

Python 3.10 or later.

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
perusalud inei download raw/
perusalud inei clean raw/poblacion.xlsx -o poblacion.parquet
perusalud sinadef clean raw/fallecidos_sinadef.csv --inei raw/poblacion.xlsx -o sinadef.parquet
perusalud egresos clean raw/EGRESOS_2016-2026.xlsx -o egresos_2016_2026.parquet
perusalud his clean "raw/MORBILIDAD 2023 HISMINSA.xlsx" -o his_2023.parquet
```

Run `perusalud <source> clean --help` for the options (multiple-cause table,
discharge cells instead of rows, one row per visit, crosswalk output).

## Quick start (Python)

```python
import perusalud as ps

pop = ps.read_inei_population("raw/poblacion.xlsx")
deaths = ps.clean_sinadef(ps.read_sinadef("raw/fallecidos_sinadef.csv"), pop).collect()
causes = ps.sinadef_causes_long(ps.read_sinadef("raw/fallecidos_sinadef.csv")).collect()

egresos = ps.clean_egresos(ps.read_egresos("raw/EGRESOS_2016-2026.xlsx")).collect()

his = ps.clean_his(ps.read_his("raw/MORBILIDAD 2023 HISMINSA.xlsx"))
visits = ps.explode_his(his["cells"])
```

## Quick start (R)

perusalud is a Python tool; R users read the Parquet files the command line writes.

```r
library(arrow)
library(dplyr)

deaths <- read_parquet("sinadef.parquet")
pop <- read_parquet("poblacion.parquet")
```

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
