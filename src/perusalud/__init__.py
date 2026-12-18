from perusalud.egresos import clean_egresos, detect_egresos_era, read_egresos
from perusalud.errors import SchemaError
from perusalud.his import (
    clean_his,
    explode_his,
    his_diagnosis_dictionary,
    his_residence_geo,
    read_his,
)
from perusalud.inei import (
    download_inei_population,
    find_inei_population_url,
    read_inei_population,
)
from perusalud.sinadef import (
    clean_sinadef,
    inei_name_lookup,
    read_sinadef,
    sinadef_causes_long,
)
from perusalud.ubigeo import normalize_ubigeo, ubigeo_level

__version__ = "0.1.0"

__all__ = [
    "SchemaError",
    "clean_egresos",
    "clean_his",
    "clean_sinadef",
    "detect_egresos_era",
    "download_inei_population",
    "explode_his",
    "find_inei_population_url",
    "his_diagnosis_dictionary",
    "his_residence_geo",
    "inei_name_lookup",
    "normalize_ubigeo",
    "read_egresos",
    "read_his",
    "read_inei_population",
    "read_sinadef",
    "sinadef_causes_long",
    "ubigeo_level",
]
