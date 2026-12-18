# perusalud

[Read in English](README.md)

**Convierte los archivos públicos de salud del Perú en tablas limpias y listas para el
análisis.**

El Perú publica muchos datos de salud, pero en formatos difíciles de usar: los egresos
hospitalarios y las atenciones de consulta externa vienen en libros de Excel cuyos datos
están dentro de un modelo Power Pivot oculto, las defunciones vienen en un CSV grande con
los nombres de los distritos escritos a mano, y los denominadores de población vienen
como un reporte con formato. `perusalud` lee esos archivos y te devuelve tablas ordenadas
de [polars](https://pola.rs) (o archivos Parquet para R) que comparten un mismo código de
distrito, de modo que se pueden unir entre sí.

| Fuente | Publica | Qué obtienes |
|---|---|---|
| Proyecciones de población por distrito 2018-2026 | INEI | una fila por distrito (ubigeo) y año; el paquete puede descargarlo por ti |
| Certificados de defunción SINADEF (datos abiertos) | MINSA | una fila por defunción, ubigeo INEI de residencia y de ocurrencia, cadena de causas depurada |
| Egresos hospitalarios 2002-2026 | MINSA (REUNIS) | un solo esquema para los dos libros publicados |
| Morbilidad en consulta externa (HIS-MINSA) | MINSA (REUNIS) | tabla a nivel de celda, tablas de diagnósticos y de residencia, y opcionalmente una fila por atención |

**perusalud distribuye solo código, nunca datos.** Cada archivo se descarga del portal
oficial (paso a paso más abajo). El proyecto no está afiliado, respaldado ni mantenido
por el MINSA, el INEI ni ninguna entidad del Estado peruano.

## Cómo se ve

Las tres figuras se elaboraron a partir de los libros públicos con el propio `perusalud`
(`docs/make_figures.py`).

![Población proyectada por departamento, 2026](docs/img/inei_population_by_department.png)

*Población proyectada por el INEI por departamento al 30 de junio de 2026
(`read_inei_population`).*

![Egresos hospitalarios por año, 2002-2025](docs/img/egresos_discharges_per_year.png)

*Egresos hospitalarios reportados al REUNIS del MINSA por año, 2002-2025, a partir de
los dos libros publicados, unidos en un solo esquema con `clean_egresos`. La caída de
2020 corresponde a la pandemia de COVID-19.*

![Egresos hospitalarios por capítulo CIE-10, 2016-2025](docs/img/egresos_top_icd10_chapters.png)

*Los diez capítulos de la CIE-10 con más egresos hospitalarios, 2016-2025.*

## Instalación

`perusalud` se instala directamente desde GitHub, por lo que necesitas tener
[Git](https://git-scm.com/downloads) instalado y disponible en el `PATH`
(`git --version` debe mostrar una versión):

```bash
pip install "perusalud @ git+https://github.com/EdsonAscencio/perusalud"            # INEI y SINADEF
pip install "perusalud[cubes] @ git+https://github.com/EdsonAscencio/perusalud"     # añade egresos y HIS
```

Requiere Python 3.10 o superior. Si vas a leer los libros del MINSA (egresos
hospitalarios o morbilidad HIS), instala la segunda línea, con el extra `[cubes]`:
añade [pbixray](https://github.com/Hugoberry/pbixray), que decodifica el modelo Power
Pivot de esos libros. Sin él, `read_egresos` y `read_his` se detienen con un
`ImportError` que repite este comando.

## Cómo obtener los archivos

**Población INEI.** `perusalud inei download DESTINO` descarga el libro desde la
[página de la publicación en gob.pe](https://www.gob.pe/institucion/inei/informes-publicaciones/6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-departamento-provincia-y-distrito-2018-2026).
También puedes descargar el `.xlsx` a mano desde esa página.

**SINADEF.** En [datosabiertos.gob.pe](https://www.datosabiertos.gob.pe) busca el
conjunto de datos "Informacion de fallecidos del Sistema Informatico Nacional de
Defunciones - SINADEF" y descarga el CSV. El portal bloquea las descargas automáticas,
así que este paso es manual; perusalud no intenta saltarse ese bloqueo.

**Egresos hospitalarios.** En el [portal REUNIS](https://www.minsa.gob.pe/reunis/?op=3&niv=3&tbl=4)
entra a *Prestaciones en Salud > Emergencias y Hospitalizacion > Egresos* y descarga
`EGRESOS_2002-2015.xlsx` y `EGRESOS_2016-2026.xlsx`.

**Morbilidad en consulta externa.** En el [portal REUNIS](https://www.minsa.gob.pe/reunis/?op=3&niv=6&tbl=1)
entra a *Prestaciones en Salud > Morbilidad > Morbilidad General* y descarga un
`MORBILIDAD <año> HISMINSA.xlsx` por año. El libro más reciente puede contener más de
un año calendario; usa la columna `anio`.

Los libros del MINSA guardan los datos en un modelo Power Pivot incrustado, no en las
hojas; perusalud decodifica ese modelo con [pbixray](https://github.com/Hugoberry/pbixray).

## Inicio rápido (línea de comandos)

```bash
perusalud inei download raw/ --name poblacion.xlsx
perusalud inei clean raw/poblacion.xlsx -o poblacion.parquet
perusalud sinadef clean raw/fallecidos_sinadef.csv --inei raw/poblacion.xlsx -o sinadef.parquet
perusalud egresos clean raw/EGRESOS_2016-2026.xlsx -o egresos_2016_2026.parquet
perusalud egresos clean raw/EGRESOS_2002-2015.xlsx --ciex raw/EGRESOS_2016-2026.xlsx -o egresos_2002_2015.parquet
perusalud his clean "raw/MORBILIDAD 2023 HISMINSA.xlsx" -o his_2023.parquet
perusalud his clean "raw/MORBILIDAD 2023 HISMINSA.xlsx" --taxonomy taxonomy.json --crosswalk-dir his_2023_crosswalks/ -o his_2023.parquet
```

`inei download` muestra la ruta del archivo guardado; sin `--name`, el archivo conserva
el nombre que tiene en gob.pe. Guarda el CSV del SINADEF como
`raw/fallecidos_sinadef.csv` (o cambia el comando al nombre que usaste).

`--ciex` es importante para el libro 2002-2015. Su propio catálogo CIE-10 asigna los
capítulos de forma no estándar, por lo que las columnas `cie_*_unified` se llenan con la
tabla `CIEX` del libro 2016-2026. Sin `--ciex`, esas columnas quedan vacías (null) para
2002-2015.

`--taxonomy` recibe un archivo JSON que agrupa los códigos CIE-10 en grupos trazadores
para el HIS (columnas `grupo_trazador`, `grupo_trazador_label` y `dominio_trazador` de
la tabla de diagnósticos, `diagnoses.parquet`, que se escribe con `--crosswalk-dir`). Es
una lista de grupos; cada código recibe el grupo de su prefijo coincidente más largo, y
los prefijos se escriben sin punto:

```json
[
  {"key": "dengue", "label_es": "Dengue", "domain": "vectorial",
   "icd10_dotless_prefixes": ["A90", "A91"]},
  {"key": "ira", "label_es": "Infección respiratoria aguda", "domain": "respiratorio",
   "icd10_dotless_prefixes": ["J00", "J01", "J02", "J03", "J04", "J05", "J06"]}
]
```

Todo código que cae en un grupo de la taxonomía también se marca como `es_infeccioso`,
así que incluye solo grupos de enfermedades infecciosas. Sin `--taxonomy`, las columnas
de grupo trazador quedan vacías (null).

Ejecuta `perusalud <fuente> clean --help` para ver las opciones (tabla de causas
múltiples, celdas de egresos en lugar de filas, una fila por atención, tablas de
correspondencia).

## Inicio rápido (Python)

```python
import perusalud as ps

pop = ps.read_inei_population("raw/poblacion.xlsx")
deaths = ps.clean_sinadef(ps.read_sinadef("raw/fallecidos_sinadef.csv"), pop).collect()
causes = ps.sinadef_causes_long(ps.read_sinadef("raw/fallecidos_sinadef.csv")).collect()

new = ps.read_egresos("raw/EGRESOS_2016-2026.xlsx")
egresos = ps.clean_egresos(new).collect()
egresos_old = ps.clean_egresos(
    ps.read_egresos("raw/EGRESOS_2002-2015.xlsx"),
    ciex=new["CIEX"],  # sin ciex=, las columnas cie_*_unified quedan en null
).collect()

his = ps.clean_his(ps.read_his("raw/MORBILIDAD 2023 HISMINSA.xlsx"))
his_tracers = ps.clean_his(
    ps.read_his("raw/MORBILIDAD 2023 HISMINSA.xlsx"),
    taxonomy="taxonomy.json",  # grupos trazadores en his_tracers["diagnoses"]
)
visits = ps.explode_his(his["cells"])
```

## Inicio rápido (R)

perusalud es una herramienta de Python; desde R se leen los archivos Parquet que escribe
la línea de comandos.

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

El archivo de población contiene los totales nacional, departamentales y provinciales
además de los distritos; `filter(nivel == "distrito")` deja solo los distritos, para que
ninguna defunción se cuente contra una fila agregada.

## Columnas de código de distrito

Todas las salidas de esta tabla guardan el ubigeo INEI como un código de texto de 6
caracteres, por lo que cualquier par de ellas se une directamente.

| Fuente | Tabla | Columna(s) de ubigeo |
|---|---|---|
| Población INEI | `read_inei_population` | `ubigeo` (con `nivel`: nacional, departamento, provincia, distrito) |
| SINADEF | `clean_sinadef` | `ubigeo_res` (residencia), `ubigeo_occ` (lugar de fallecimiento) |
| Egresos hospitalarios | `clean_egresos` | `ubigeo` (residencia del paciente) |
| Morbilidad HIS | `clean_his(...)["cells"]`, `["residence"]` | `ubi_res` (residencia del paciente) |

`ubigeo_reniec_DO_NOT_JOIN` del SINADEF es un código RENIEC, no un ubigeo INEI; no lo
uses para unir tablas.

## Qué hace la limpieza

- **Ubigeo**: todo código es un texto INEI de 6 caracteres completado con ceros a la
  izquierda (`normalize_ubigeo`, `ubigeo_level`).
- **SINADEF**: edad en años y grupos de edad, códigos CIE-10 sin puntos, la última
  línea codificada de la cadena de causas como causa básica *provisional* (no una
  seleccionada con ACME), y ubigeo INEI geocodificado a partir de los nombres de
  departamento, provincia y distrito. `COD_UBIGEO_DOMICILIO` es un código RENIEC con
  otra numeración y se conserva solo como `ubigeo_reniec_DO_NOT_JOIN`.
- **Egresos**: unión con las tablas de dimensiones, una fila por egreso, un esquema
  común 2002-2026 y capítulos CIE-10 reasignados según el catálogo 2016-2026
  (`cie_*_unified`).
- **HIS**: claves como texto, una verificación de que los atendidos nunca
  superen a las atenciones, y tablas de correspondencia de diagnósticos y de residencia.

Cada función `clean_*` compara las columnas de entrada con el formato para el que fue
escrita y lanza `perusalud.SchemaError` indicando las columnas faltantes e inesperadas.
El MINSA cambia nombres de columnas entre versiones; reasignarlas en silencio sería
peor.

## Licencias de los datos

perusalud tiene licencia MIT. Los datos no forman parte del paquete y mantienen los
términos de quienes los publican:

- Datos abiertos del SINADEF: Open Data Commons Attribution License (ODC-BY), según lo
  publicado en datosabiertos.gob.pe. Cita al MINSA.
- Proyecciones de población del INEI: publicadas por el INEI en gob.pe; cita al INEI.
- Egresos hospitalarios y morbilidad HIS del REUNIS: publicados por el MINSA; revisa
  los términos del portal y cita al MINSA.
