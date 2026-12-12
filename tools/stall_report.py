"""After a stall: python tools/stall_report.py  -> last career calls, whether the saved start reply matches the game classes, last API requests."""
import json, sqlite3, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
db = ROOT / "data" / "private_server.db"
c = sqlite3.connect(db); c.row_factory = sqlite3.Row
print("== career_trace (newest 10)")
for r in c.execute("SELECT at, endpoint, reply_keys FROM career_trace ORDER BY id DESC LIMIT 10"):
    print(r["at"], r["endpoint"], "->", r["reply_keys"])
f = ROOT / "data" / "last_career_start.json"
if f.exists():
    from check_reply import check
    from server.services import dumpshape
    d = json.loads(f.read_text(encoding="utf-8"))
    print("== last start:", d["endpoint"])
    d["data"] = dumpshape.complete(d["endpoint"], d["data"])  # the saved reply is pre-completion: check what the client really got
    print("problems:", check(d["data"].get("single_mode_start_common", {}), "Gallop.SingleModeStartCommon", "start") or "none")
log = ROOT / "data" / "server_requests.log"
if log.exists():
    import re
    rows = [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines() if re.match(r"\[\d{4}-", l) and "/admin/" not in l and "/dl/" not in l]
    print("== last API requests"); print("\n".join(rows[-25:]))
