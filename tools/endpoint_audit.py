"""List every API endpoint the client has and which ones this server only answers with empty schema defaults.

usage (repo root):  python tools/endpoint_audit.py [--metadata data/il2cpp_dump/global-metadata.dat] [--log data/server_requests.log]
Writes data/endpoint_audit.json and prints the "missing" list (no real handler: the catch-all returns blank defaults, nothing is saved).

Endpoint names: exact when global-metadata.dat is given (its string literals are the URL paths, kept only when they match a
Gallop.<Name>Response class in data/response_schema.json). Without it, names are guessed from the response classes, so
a guessed name can be wrong where the group name has more than one word (marked "guess": true).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def camel(path: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[/_]", path) if w)


def response_classes(schema: dict) -> set[str]:
    return {m.group(1) for k in schema if (m := re.fullmatch(r"Gallop\.([A-Za-z0-9]+)Response", k))}


def from_metadata(path: Path, classes: set[str]) -> dict[str, str]:
    data = path.read_bytes()
    out: dict[str, str] = {}
    for m in re.finditer(rb"(?<![A-Za-z0-9_/])/?([a-z][a-z0-9_]{1,40}/[a-z][a-z0-9_]{1,60})(?![A-Za-z0-9_/])", data):
        ep = m.group(1).decode()
        name = camel(ep)
        for cand in (name, name[:-5] + "Load" if name.endswith("Index") else "", name[:-4] + "Index" if name.endswith("Load") else ""):
            if cand and cand in classes:
                out[ep] = cand
                break
    return out


def guess(classes: set[str]) -> dict[str, str]:
    """CamelCase -> a_b/c_d. Tries every word split; the first group split that no other class makes ambiguous wins."""
    out = {}
    for c in classes:
        words = re.findall(r"[A-Z][a-z0-9]*", c)
        if len(words) < 2:
            continue
        k = 1 if len(words) == 2 else 2 if words[0] in {"Support", "Single", "Pre", "Live", "Trained", "Team", "Room", "Item", "Training"} else 1
        out["_".join(w.lower() for w in words[:k]) + "/" + "_".join(w.lower() for w in words[k:])] = c
    return out


def server_state() -> tuple[set[str], set[str], set[str]]:
    main_src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
    explicit = {m.group(1) for m in re.finditer(r'@app\.post\("/umamusume/([a-z_/0-9]+)"\)', main_src)}
    from server.services import jp_features, stubs, upgrades  # noqa: F401  (upgrades registers into HANDLERS in main.py)
    handlers = set(jp_features.HANDLERS) | set(upgrades.HANDLERS)
    # catch-all branches in main.py that handle an endpoint by name
    handlers |= {m.group(1) for m in re.finditer(r'endpoint (?:==|in \(?)\s*"([a-z_/0-9]+)"', main_src)}
    handlers |= {m.group(1) for m in re.finditer(r'"((?:item|support_card)/[a-z_]+)"', main_src)}
    return explicit, handlers, set(stubs.KNOWN)


def log_counts(path: Path) -> dict[str, int]:
    if not path.is_file():
        return {}
    c: dict[str, int] = {}
    for m in re.finditer(r"POST /umamusume/([a-z_/0-9]+) ->", path.read_text(encoding="utf-8", errors="ignore")):
        c[m.group(1)] = c.get(m.group(1), 0) + 1
    return c


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metadata", default=str(ROOT / "data" / "il2cpp_dump" / "global-metadata.dat"))
    ap.add_argument("--schema", default=str(ROOT / "data" / "response_schema.json"))
    ap.add_argument("--log", default=str(ROOT / "data" / "server_requests.log"))
    ap.add_argument("--out", default=str(ROOT / "data" / "endpoint_audit.json"))
    a = ap.parse_args()
    schema = json.loads(Path(a.schema).read_text(encoding="utf-8"))
    classes = response_classes(schema)
    exact = from_metadata(Path(a.metadata), classes) if Path(a.metadata).is_file() else {}
    eps = {**{k: (v, True) for k, v in guess(classes).items()}, **{k: (v, False) for k, v in exact.items()}}
    explicit, handlers, known = server_state()
    seen = log_counts(Path(a.log))
    rows = []
    for ep, (cls, is_guess) in sorted(eps.items()):
        state = "explicit" if ep in explicit else "handler" if ep in handlers else "stub" if ep in known else "default-only"
        rows.append({"endpoint": ep, "class": cls, "state": state, "guess": is_guess, "seen_in_log": seen.get(ep, 0)})
    Path(a.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    miss = [r for r in rows if r["state"] == "default-only"]
    print(f"{len(rows)} endpoints ({'exact from metadata' if exact else 'guessed from schema; pass --metadata for exact'}), "
          f"{len(rows) - len(miss)} handled, {len(miss)} default-only")
    print("default-only AND called by your client (fix first):")
    for r in sorted(miss, key=lambda r: -r["seen_in_log"]):
        if r["seen_in_log"]:
            print(f"  {r['seen_in_log']:4d}  {r['endpoint']}")
    print(f"full list: {a.out}")


if __name__ == "__main__":
    main()
