"""Make every reply match the game's own class layout (decoded from the runtime il2cpp dump, see tools/decode_dump.py).

The client dereferences reply objects without null checks, so a missing field or a null where an object belongs freezes it
(the career stall after the prologue: training_roadmap_selected_info.character.* was null). complete() fills ONLY what is
missing or null with a zero value of the right type; real values are never touched.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "decoded"
_ZERO = {"System.String": "", "System.Boolean": False, "System.Single": 0.0, "System.Double": 0.0}
_LIST = re.compile(r"System\.Collections\.Generic\.List`1<(.+)>$")


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, str], dict[str, list]]:
    try:
        return (json.loads((_DIR / "response_types.json").read_text(encoding="utf-8")),
                json.loads((_DIR / "reply_classes.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}, {}


def reply_type(endpoint: str) -> str | None:
    return _load()[0].get(endpoint.replace("/", "").replace("_", "").lower())


def _elem(t: str) -> tuple[str, bool]:
    if t.endswith("[]"):
        return t[:-2], True
    m = _LIST.match(t)
    return (m.group(1), True) if m else (t, False)


def _zero(t: str, classes: dict, depth: int) -> Any:
    t, arr = _elem(t)
    if arr:
        return []
    if t in _ZERO:
        return _ZERO[t]
    if t.startswith("System."):
        return 0
    k = t.replace("Gallop.", "")
    if k in classes and depth < 8:
        return {n: _zero(ft, classes, depth + 1) for n, ft in classes[k]}
    return 0 if k not in classes else None  # enums and unknown value types are ints on the wire


def _fill(val: Any, t: str, classes: dict, depth: int) -> Any:
    t, arr = _elem(t)
    if arr:
        return [_fill(v, t, classes, depth + 1) for v in val] if isinstance(val, list) else ([] if val is None else val)
    k = t.replace("Gallop.", "")
    if k not in classes or depth > 8:
        return _zero(t, classes, depth) if val is None else val
    if not isinstance(val, dict):
        return _zero(t, classes, depth) if val is None else val  # wrong-typed but real: never overwrite
    for n, ft in classes[k]:
        val[n] = _fill(val[n], ft, classes, depth + 1) if n in val else _zero(ft, classes, depth + 1)
    return val


def complete(endpoint: str, data: Any) -> Any:
    types, classes = _load()
    t = reply_type(endpoint)
    if not t or not isinstance(data, dict):
        return data
    return _fill(data, t, classes, 0)
