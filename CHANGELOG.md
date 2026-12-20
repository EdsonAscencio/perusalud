# Changelog

## 0.1.1

- First release on PyPI: `pip install perusalud`.
- `canonical_place_name` now turns every hyphen into a space and collapses
  every run of whitespace; 0.1.0 replaced only the first of each, which
  mirrored an in-house quirk. Names with several hyphens or repeated spaces
  may now geocode where they did not before.

## 0.1.0

First release.

- `read_inei_population`, `find_inei_population_url`, `download_inei_population`.
- `read_sinadef`, `clean_sinadef`, `sinadef_causes_long`, `inei_name_lookup`.
- `read_egresos`, `clean_egresos`, `detect_egresos_era`.
- `read_his`, `clean_his`, `explode_his`, `his_diagnosis_dictionary`,
  `his_residence_geo`.
- `normalize_ubigeo`, `ubigeo_level`, `SchemaError`.
- `perusalud` command line interface.
