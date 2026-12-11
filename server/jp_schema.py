"""Real JP reply shapes (data/jp/response_schema.json, captured from the live JP server) applied to every reply.

conform() only ever ADDS structure: a field the real reply has and ours lacks becomes an empty value of the right type,
and an empty list/dict is flipped to the dict/list the real reply uses. A value a handler set is never replaced.
"""

from __future__ import annotations

import copy
import functools
import json
import os
from pathlib import Path
from typing import Any

PATH = Path(os.getenv("UMAPS_JP_SCHEMA", str(Path(__file__).resolve().parent.parent / "data" / "jp" / "response_schema.json")))
# The captures hold two modern scenarios only (Onsen, Ramen); every scenario shares one envelope, so a call with no capture of
# its own (single_mode/*, single_mode_live/*...) borrows the same call of a captured scenario, minus that scenario's data set.
_DONORS = ("single_mode_onsen", "single_mode_ramen")


@functools.lru_cache(maxsize=1)
def _schemas() -> dict[str, Any]:
    try:
        return json.loads(PATH.read_text(encoding="utf-8")).get("endpoints") or {}
    except (OSError, ValueError):
        return {}


def schema_for(endpoint: str) -> dict[str, Any] | None:
    s = _schemas()
    if endpoint in s:
        return s[endpoint]
    family, _, call = endpoint.partition("/")
    if call and (family == "single_mode" or family.startswith("single_mode_")):
        for donor in _DONORS:
            d = s.get(f"{donor}/{call}")
            if d and d.get("t") == "map":
                return dict(d, f={k: v for k, v in d["f"].items() if not k.endswith("_data_set")})
    return None


def has(endpoint: str) -> bool:
    return schema_for(endpoint) is not None


def blank(node: dict[str, Any]) -> Any:
    t = node.get("t")
    if t == "map":
        return {k: blank(v) for k, v in node["f"].items()}
    if t == "array":
        return []
    if t == "nil":
        return None
    return copy.copy(node.get("d"))


def _conform(value: Any, node: dict[str, Any]) -> Any:
    t = node.get("t")
    if t in ("int", "float", "str", "bool"):
        return copy.copy(node.get("d")) if value is None else value
    if t == "map":
        if value is None or (isinstance(value, list) and not value):
            return blank(node)
        if not isinstance(value, dict):
            return value
        for k, sub in node["f"].items():
            value[k] = blank(sub) if k not in value else _conform(value[k], sub)
        return value
    if t == "array":
        if isinstance(value, dict) and not value:
            return []
        elem = node.get("e")
        if isinstance(value, list) and elem and elem.get("t") in ("map", "array"):
            for i, item in enumerate(value):
                value[i] = _conform(item, elem)
        return value
    return value


def default_for(endpoint: str) -> dict[str, Any] | None:
    s = schema_for(endpoint)
    out = blank(s) if s and s.get("t") == "map" else None
    return out


def conform(endpoint: str, data: Any) -> Any:
    s = schema_for(endpoint)
    if not s or s.get("t") != "map":
        return data
    return _conform(copy.deepcopy(data) if isinstance(data, dict) else {}, s)  # never mutate a handler's (possibly shared) object


if __name__ == "__main__":  # self-check: a handler's value survives, structure is filled, [] <-> {} is flipped
    sch = {"t": "map", "f": {"a": {"t": "int", "d": 0}, "m": {"t": "map", "f": {"x": {"t": "str", "d": ""}}},
                             "l": {"t": "array", "e": {"t": "map", "f": {"deck_id": {"t": "int", "d": 0}, "fr": {"t": "map", "f": {"p": {"t": "int", "d": 0}}}}}}}}
    out = _conform({"a": 5, "m": [], "l": [{"deck_id": 2, "fr": []}]}, sch)
    assert out == {"a": 5, "m": {"x": ""}, "l": [{"deck_id": 2, "fr": {"p": 0}}]}, out
    print("ok")
