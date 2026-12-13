"""Default-filled responses built from data/response_schema.json (dumped by client/dump_game.py schema)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_INTS = {"System.Int32", "System.Int64", "System.UInt32", "System.UInt64", "System.Int16", "System.UInt16", "System.Byte", "System.SByte"}
_FLOATS = {"System.Single", "System.Double"}
_cache: dict[str, dict[str, list[list[str]]]] = {}


def _load(path: Path) -> dict[str, list[list[str]]]:
    key = str(path)
    if key not in _cache or not _cache[key]:
        _cache[key] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return _cache[key]


def _default(t: str, schema: dict, depth: int, name: str = "", path: frozenset = frozenset()) -> Any:
    if t in _INTS:
        return 0
    if t in _FLOATS:
        return 0.0
    if t == "System.Boolean":
        return False
    if t == "System.String":
        # client DateTime.Parse()s time/date strings; "" throws FormatException and kills the process
        return "2000-01-01 00:00:00" if re.search(r"(time|date)(?!s)", name) else ""
    if "Dictionary<" in t:
        return {}
    if t.endswith("[]") or "List<" in t:
        return []
    fields = schema.get(t)
    # a type nested inside itself (RewardSummaryInfo.add_card_bonus_info) stays null like on the real server;
    # expanding it made the client open an empty bonus-card popup and die after every ticket exchange / gacha pull
    if fields is None or depth <= 0 or t in path:
        return None
    if len(fields) == 1 and fields[0][0] == "value__":  # enum
        return 0
    path = path | {t}
    return {n: _default(ft, schema, depth - 1, n, path) for n, ft in fields}


def response_for(endpoint: str, path: Path, depth: int = 4) -> dict[str, Any] | None:
    """Default `data` body for e.g. "gacha/index" -> Gallop.GachaIndexResponse, or None when unknown."""
    schema = _load(path)
    if not schema:
        return None
    pas = "".join(w[:1].upper() + w[1:] for w in re.split(r"[/_]", endpoint) if w)
    # the client names some classes Load where the URL says index (gacha/index -> GachaLoadResponse)
    names = [pas]
    if pas.endswith("Index"):
        names += [pas[:-5] + "Load", pas[:-5], pas[:-5] + "List"]  # gacha/index -> GachaLoad, read_info/index -> ReadInfo, honor/index -> HonorList
    elif pas.endswith("Load"):
        names += [pas[:-4] + "Index", pas[:-4]]
    for nm in names:
        outer = f"Gallop.{nm}Response"
        for n, t in schema.get(outer, []):
            if n == "data":
                d = _default(t, schema, depth, n)
                return d if isinstance(d, dict) else None
        d = _default(f"{outer}.CommonResponse", schema, depth)
        if isinstance(d, dict):
            return d
    return None


def default_of(type_name: str, path: Path, depth: int = 4) -> Any:
    """Default value for one schema type, e.g. "Gallop.GachaInfoList"."""
    return _default(type_name, _load(path), depth)


def merge(data: Any, default: Any) -> Any:
    """Keep `data`, fill missing or null keys from `default`."""
    if isinstance(default, dict) and isinstance(data, dict):
        out = {k: merge(data.get(k), v) for k, v in default.items()}
        out.update({k: v for k, v in data.items() if k not in default})
        return out
    return default if data is None else data
