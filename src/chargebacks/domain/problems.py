"""A problem found in an input file."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Problem:
    """One refused input value: which file, which row (``None`` for the file), which column."""

    file: Literal["payments", "complaints"]
    row: int | None
    column: str | None
    message: str
