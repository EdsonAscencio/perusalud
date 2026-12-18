# Contributing

Bug reports and pull requests are welcome.

- Never commit data: no CSV, Parquet or Excel files from the portals, and no
  values copied from them. Tests build small synthetic inputs.
- Tests run offline: `pip install -e ".[dev,cubes]"` then `pytest`.
- Lint with `ruff check .` and `ruff format .` (line length 88).
- When MINSA or INEI changes a file layout, update the expected column sets and
  add a test with the new layout rather than mapping columns silently.
