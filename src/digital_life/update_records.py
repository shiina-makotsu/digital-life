"""Read and write the launcher's local update state."""

import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}\Z")
DEFAULT_POLICY = {"automatic_check": True, "automatic_update": True}


def read_record(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Invalid update record")
    return value


def write_record(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        json.dump(value, file)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def update_policy(directory: Path) -> dict[str, bool]:
    stored = read_record(directory / "policy.json")
    return {key: stored.get(key, default) is True for key, default in DEFAULT_POLICY.items()}


def version_key(value: object) -> tuple[int, ...]:
    if isinstance(value, str) and VERSION.fullmatch(value):
        return tuple(int(piece) for piece in value.split("."))
    return ()
