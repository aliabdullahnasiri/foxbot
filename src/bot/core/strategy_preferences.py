"""Local dashboard overrides for the operator's strategy rule switches."""

import json
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal

from pydantic import Field, StrictBool, TypeAdapter

PREFERENCES_PATH = Path(".env.strategy-rules.json")
_preference_adapter = TypeAdapter(dict[str, StrictBool])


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
    _replace(LIMITS_PATH, _limit_adapter.dump_python(values, mode="json"))


def read_strategy_preferences() -> dict[str, bool]:
    """Read dashboard overrides in the same working directory as .env."""
    try:
        content = PREFERENCES_PATH.read_bytes()
    except FileNotFoundError:
        return {}
    return _preference_adapter.validate_json(content)


def write_strategy_preferences(preferences: dict[str, bool]) -> None:
    """Replace the local preferences atomically, keeping .env intact."""
    _replace(PREFERENCES_PATH, preferences)


def _replace(path: Path, preferences: object) -> None:
    staged = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            delete=False,
        ) as file:
            staged = Path(file.name)
            json.dump(preferences, file, indent=2, sort_keys=True)
            file.write("\n")
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
