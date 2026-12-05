"""Local dashboard overrides for the operator's strategy rule switches."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import StrictBool, TypeAdapter

PREFERENCES_PATH = Path(".env.strategy-rules.json")
_preference_adapter = TypeAdapter(dict[str, StrictBool])


def read_strategy_preferences() -> dict[str, bool]:
    """Read dashboard overrides in the same working directory as .env."""
    try:
        content = PREFERENCES_PATH.read_bytes()
    except FileNotFoundError:
        return {}
    return _preference_adapter.validate_json(content)


def write_strategy_preferences(preferences: dict[str, bool]) -> None:
    """Replace the local preferences atomically, keeping .env intact."""
    staged = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=PREFERENCES_PATH.parent,
            prefix=PREFERENCES_PATH.name + ".",
            delete=False,
        ) as file:
            staged = Path(file.name)
            json.dump(preferences, file, indent=2, sort_keys=True)
            file.write("\n")
        staged.replace(PREFERENCES_PATH)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
