"""List every manifest file a gacha banner needs (intro movie, announce PV, gachaselect art) and whether dat has it.

usage: python client/check_banner_assets.py META_SQLITE DAT_DIR [banner_id ...]
No ids = every banner that has an intro movie. Prints MISSING / WRONG-SIZE lines, then a per-banner verdict.
"""
import re
import sqlite3
import sys
from pathlib import Path

meta, dat, want = Path(sys.argv[1]), Path(sys.argv[2]), {int(x) for x in sys.argv[3:]}
pat = re.compile(r"(?:movie/m/gacha/(\d+)/|movie/m/announce/announce_(\d+)_|gachaselect/(\d+)/)")
need: dict[int, list[tuple[str, str, int]]] = {}
for n, h, l in sqlite3.connect(meta).execute(
        "SELECT n, h, l FROM a WHERE n LIKE 'movie/m/gacha/%' OR n LIKE 'movie/m/announce/announce_%' OR n LIKE 'gachaselect/%'"):
    if m := pat.match(n):
        need.setdefault(int(next(g for g in m.groups() if g)), []).append((n, h, l))
movie_ids = {b for b, rows in need.items() if any(n.startswith("movie/m/gacha/") for n, _, _ in rows)}
for b in sorted(want or movie_ids):
    bad = []
    for n, h, l in need.get(b, []):
        f = dat / h[:2] / h
        f = f if f.exists() else dat / h
        if not f.is_file():
            bad.append(f"  MISSING    {n}")
        elif f.stat().st_size != l:
            bad.append(f"  WRONG-SIZE {n} (dat {f.stat().st_size}, manifest {l})")
    print(f"{b}: {'OK' if not bad else 'BROKEN'}" + ("" if b in movie_ids else "  (no intro movie in manifest)"))
    print("\n".join(bad))
