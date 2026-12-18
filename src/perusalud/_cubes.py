from typing import Any


def load_pbixray() -> Any:
    """Import and return the `PBIXRay` class, with an install hint if absent."""
    try:
        from pbixray import PBIXRay
    except ImportError as exc:
        raise ImportError(
            "Reading MINSA Power Pivot cubes needs the optional dependency "
            "pbixray>=0.15.6. Install it with: pip install "
            '"perusalud[cubes] @ git+https://github.com/EdsonAscencio/perusalud"'
        ) from exc
    return PBIXRay
