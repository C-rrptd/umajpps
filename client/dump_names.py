"""dump.cs -> names for REA: usage: python client/dump_names.py [data/il2cpp_dump]
Writes names.json {"rva": "Class.Method"} and names.csv (address,name; address = base + rva from dump_info.json when known).
Paste names.csv rows into REA set_addresses_names, or read names.json by hand."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

CLASS = re.compile(r"^namespace (\S*) (?:class|struct|enum|interface) ([^\s:{]+)")
RVA = re.compile(r"^\s*// RVA (0x[0-9a-fA-F]+)")
METHOD = re.compile(r"([^\s(]+)\(")


def parse(lines) -> dict[str, str]:
    out, cls, rva = {}, "", None
    for ln in lines:
        m = CLASS.match(ln)
        if m:
            cls = (m.group(1) + "." if m.group(1) else "") + m.group(2)
        elif (r := RVA.match(ln)):
            rva = r.group(1)
        elif rva:
            mm = METHOD.search(ln)
            if mm and rva not in out:
                out[rva] = f"{cls}.{mm.group(1)}"
            rva = None
    return out


def main() -> int:
    d = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "il2cpp_dump")
    with open(d / "dump.cs", encoding="utf-8", errors="replace") as f:
        names = parse(f)
    (d / "names.json").write_text(json.dumps(names, indent=0), encoding="utf-8")
    info = d / "dump_info.json"
    base = int(json.loads(info.read_text())["base"], 16) if info.exists() else 0
    with open(d / "names.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        for rva, n in names.items():
            w.writerow([hex(base + int(rva, 16)), n])
    print(f"{len(names)} names -> {d}\\names.json, names.csv" + ("" if base else " (no dump_info.json: addresses are plain RVAs)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
