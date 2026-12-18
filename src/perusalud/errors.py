from collections.abc import Iterable


class SchemaError(ValueError):
    """Input columns or tables do not match the expected schema of a source.

    Parameters
    ----------
    source : str
        Name of the source and table being checked.
    missing : iterable of str
        Expected names absent from the input.
    unexpected : iterable of str
        Names present in the input but not expected.
    """

    def __init__(
        self,
        source: str,
        missing: Iterable[str] = (),
        unexpected: Iterable[str] = (),
    ) -> None:
        self.source = source
        self.missing = sorted(missing)
        self.unexpected = sorted(unexpected)
        parts = [f"{source}: schema does not match the expected layout"]
        if self.missing:
            parts.append(f"missing: {', '.join(self.missing)}")
        if self.unexpected:
            parts.append(f"unexpected: {', '.join(self.unexpected)}")
        super().__init__("; ".join(parts))


def check_columns(
    columns: Iterable[str],
    expected: Iterable[str],
    source: str,
) -> None:
    """Raise `SchemaError` unless `columns` equals `expected` as a set.

    Parameters
    ----------
    columns : iterable of str
        Names found in the input.
    expected : iterable of str
        Names required by the cleaning code.
    source : str
        Label used in the error message.

    Raises
    ------
    SchemaError
        If any expected name is missing or any found name is unexpected.
    """
    found = set(columns)
    wanted = set(expected)
    if found != wanted:
        raise SchemaError(source, wanted - found, found - wanted)
