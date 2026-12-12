"""REA extraction: turn master.mdb, meta sqlite and global-metadata.dat into readable files under decoded/.

usage (repo root, on the PC that has the game):
    python tools/rea_extract.py [--master PATH] [--meta PATH] [--metadata PATH] [--out decoded]

Writes (existing files are overwritten):
  decoded/master/_tables.md           every master table: columns, row count
  decoded/master/<table>.json         every row of every master table (list of objects)
  decoded/meta/_tables.md             meta sqlite tables and columns, row counts (rows are NOT dumped: 192 MB catalog)
  decoded/metadata_strings.txt        every printable string literal of global-metadata.dat (UTF-8, length >= 4)
  decoded/endpoints_exact.json        URL-looking literals (a_b/c_d) that match a response class in decoded/endpoints.json
Nothing is sent anywhere. Read-only on the inputs.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME = "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby_Jpn"
DEF_MASTER = f"{GAME}/UmamusumePrettyDerby_Jpn_Data/Persistent/master/master.mdb"
DEF_META = "C:/Users/C_rrptd/Desktop/hach/meta_decrypted.sqlite"
DEF_DAT = str(ROOT / "data" / "il2cpp_dump" / "global-metadata.dat")


def _ro(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _tables(c: sqlite3.Connection) -> list[str]:
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def dump_master(path: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    md = ["# master.mdb tables (rows in <table>.json)\n", "| table | rows | columns |", "|---|---|---|"]
    n = 0
    with _ro(path) as c:
        for t in _tables(c):
            cols = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")')]
            rows = [dict(r) for r in c.execute(f'SELECT * FROM "{t}"')]
            for r in rows:  # blobs are not JSON
                for k, v in r.items():
                    if isinstance(v, (bytes, bytearray)):
                        r[k] = v.hex()
            (out / f"{t}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            md.append(f"| {t} | {len(rows)} | {', '.join(cols)} |")
            n += 1
    (out / "_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return n


def dump_meta(path: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    md = ["# meta sqlite tables\n"]
    n = 0
    with _ro(path) as c:
        for t in _tables(c):
            cols = [f"{r[1]} {r[2]}" for r in c.execute(f'PRAGMA table_info("{t}")')]
            cnt = c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            md.append(f"- {t}: {cnt} rows; {', '.join(cols)}")
            n += 1
    (out / "_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return n


def camel(path: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[/_]", path) if w)


def dump_metadata(path: Path, out: Path, endpoints_json: Path) -> tuple[int, int]:
    data = path.read_bytes()
    strings = sorted({m.group(0).decode("utf-8", "ignore") for m in re.finditer(rb"[\x20-\x7e]{4,200}", data)})
    (out / "metadata_strings.txt").write_text("\n".join(strings), encoding="utf-8")
    known = set(json.loads(endpoints_json.read_text(encoding="utf-8"))) if endpoints_json.is_file() else set()
    exact = {}
    for s in strings:
        if re.fullmatch(r"/?[a-z][a-z0-9_]{1,40}/[a-z][a-z0-9_]{1,60}", s):
            name = camel(s.lstrip("/"))
            for cand in (name, name[:-5] + "Load" if name.endswith("Index") else "", name[:-4] + "Index" if name.endswith("Load") else ""):
                if cand and cand in known:
                    exact[s.lstrip("/")] = cand
                    break
    (out / "endpoints_exact.json").write_text(json.dumps(exact, indent=1, sort_keys=True), encoding="utf-8")
    return len(strings), len(exact)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", default=DEF_MASTER)
    ap.add_argument("--meta", default=DEF_META)
    ap.add_argument("--metadata", default=DEF_DAT)
    ap.add_argument("--out", default=str(ROOT / "decoded"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for label, p, fn in (("master", Path(a.master), lambda p: dump_master(p, out / "master")),
                         ("meta", Path(a.meta), lambda p: dump_meta(p, out / "meta")),
                         ("metadata", Path(a.metadata), lambda p: dump_metadata(p, out, out / "endpoints.json"))):
        if not p.is_file():
            print(f"[skip] {label}: not found: {p}")
            continue
        print(f"[ok] {label}: {fn(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
