"""Local dashboard overrides for daily realized strategy limits."""

import json
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

LimitKey = Literal["MAX_PROFIT", "MAX_LOSS"]
LimitValue = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)] | None
LIMITS_PATH = Path(".env.strategy-limits.json")
_limit_adapter = TypeAdapter(dict[LimitKey, LimitValue])


def read_limits() -> dict[LimitKey, LimitValue]:
    try:
        return _limit_adapter.validate_json(LIMITS_PATH.read_bytes())
    except FileNotFoundError:
        return {}


def write_limits(values: dict[LimitKey, LimitValue]) -> None:
    """Replace the local limits atomically, keeping .env intact."""
    staged = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=LIMITS_PATH.parent,
            prefix=LIMITS_PATH.name + ".",
            delete=False,
        ) as file:
            staged = Path(file.name)
            json.dump(_limit_adapter.dump_python(values, mode="json"), file, indent=2)
            file.write("\n")
        staged.replace(LIMITS_PATH)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
