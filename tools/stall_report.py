"""After a stall: python tools/stall_report.py  -> last career calls, whether the saved start reply matches the game classes, last API requests.
Also importable: check(reply, 'Gallop.SingleModeStartCommon') lists missing fields, nulls, wrong types against decoded/classes.json."""
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PRIM = {'System.Int32': int, 'System.Int64': int, 'System.Int16': int, 'System.Byte': int, 'System.UInt32': int, 'System.UInt64': int,
        'System.Single': (int, float), 'System.Double': (int, float), 'System.Boolean': (bool, int), 'System.String': str}


def check(val, t, path='', out=None):
    out = [] if out is None else out
    arr = t.endswith('[]'); t0 = t[:-2] if arr else t
    if t0.startswith('System.Collections.Generic.List`1<'): arr, t0 = True, t0[34:-1]
    if arr:
        if not isinstance(val, list): out.append(f'{path}: want array got {type(val).__name__}'); return out
        for i, v in enumerate(val[:2]): check(v, t0, f'{path}[{i}]', out)
        return out
    if t0 in PRIM:
        if val is None or not isinstance(val, PRIM[t0]): out.append(f'{path}: want {t0} got {val!r}'[:120])
        return out
    k = t0.replace('Gallop.', '')
    if not hasattr(check, 'C'): check.C = json.load(open(ROOT / 'decoded' / 'classes.json'))
    c = check.C.get(k)
    if c is None: return out
    if not isinstance(val, dict): out.append(f'{path}: want object {k} got {type(val).__name__}'); return out
    for n, ft in c['fields']:
        if n not in val: out.append(f'{path}.{n}: MISSING ({ft})')
        else: check(val[n], ft, f'{path}.{n}', out)
    return out


def main():
    c = sqlite3.connect(ROOT / "data" / "private_server.db"); c.row_factory = sqlite3.Row
    print("== career_trace (newest 10)")
    for r in c.execute("SELECT at, endpoint, reply_keys FROM career_trace ORDER BY id DESC LIMIT 10"):
        print(r["at"], r["endpoint"], "->", r["reply_keys"])
    f = ROOT / "data" / "last_career_start.json"
    if f.exists():
        from server.services import dumpshape
        d = json.loads(f.read_text(encoding="utf-8"))
        print("== last start:", d["endpoint"])
        d["data"] = dumpshape.complete(d["endpoint"], d["data"])  # the saved reply is pre-completion: check what the client really got
        print("problems:", check(d["data"].get("single_mode_start_common", {}), "Gallop.SingleModeStartCommon", "start") or "none")
    log = ROOT / "data" / "server_requests.log"
    if log.exists():
        rows = [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines() if re.match(r"\[\d{4}-", l) and "/admin/" not in l and "/dl/" not in l]
        print("== last API requests"); print("\n".join(rows[-25:]))


if __name__ == "__main__":
    main()
