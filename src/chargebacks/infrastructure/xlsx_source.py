"""Spreadsheet adapter (openpyxl)."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from chargebacks.application.ports import SheetRows
from chargebacks.domain.problems import Problem


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    return str(value).strip()


class XlsxSource:
    """Reads the first sheet (``read_only=True, data_only=True``).

    Missing file, unreadable workbook or missing columns give ``Problem``s; fully empty rows are
    skipped; every cell becomes ``str`` (numbers via ``str()``, datetimes ISO), spaces trimmed.
    Row numbers are spreadsheet rows: the header is row 1.
    """

    def __init__(
        self,
        path: Path,
        required_columns: Sequence[str],
        file: Literal["payments", "complaints"] = "payments",
    ) -> None:
        self._path = path
        self._required_columns = tuple(required_columns)
        self._file = file

    def _problem(self, message: str, column: str | None = None) -> Problem:
        return Problem(self._file, None, column, message)

    def read(self) -> SheetRows | list[Problem]:
        """Read the sheet."""
        if not self._path.is_file():
            return [self._problem("file not found")]
        try:
            workbook = load_workbook(self._path, read_only=True, data_only=True)
        except (OSError, BadZipFile, InvalidFileException, KeyError):
            return [self._problem("file cannot be read as a spreadsheet")]
        try:
            raw = list(workbook.worksheets[0].iter_rows(values_only=True))
        except (IndexError, OSError, BadZipFile, KeyError):
            return [self._problem("file cannot be read as a spreadsheet")]
        finally:
            workbook.close()
        header = tuple(_text(cell) for cell in raw[0]) if raw else ()
        missing = [
            self._problem("required column is missing", name)
            for name in self._required_columns
            if name not in header
        ]
        if missing:
            return missing
        rows: list[tuple[int, dict[str, str]]] = []
        for number, cells in enumerate(raw[1:], start=2):
            values = [_text(cell) for cell in cells]
            if any(values):
                rows.append((number, dict(zip(header, values, strict=False))))
        return SheetRows(header, rows)
