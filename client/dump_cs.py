"""Attach to the RUNNING hooked game and write a dump.cs-style listing plus an RVA map for REA / Ghidra / IDA.

Start the game with connect_game.ps1 (private server up), wait for the lobby, then run:
    .\\.venv\\Scripts\\python.exe client\\dump_cs.py
Writes data/dump.cs (readable) and data/script_methods.json ([{"name": "Gallop.Foo$$Bar", "rva": 123456, "sig": "..."}, ...]).
Never start the game without the hook for this: an unhooked client talks to the real servers.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import frida

HERE = Path(__file__).resolve().parent
OUT_CS = HERE.parent / "data" / "dump.cs"
OUT_MAP = HERE.parent / "data" / "script_methods.json"
PROC = "UmamusumePrettyDerby_Jpn.exe"

classes: list[dict] = []
done = threading.Event()
base = "0"


def on_message(msg, _data) -> None:
    global base
    if msg["type"] == "error":
        print(msg.get("stack") or msg)
        done.set()
        return
    p = msg["payload"]
    if p["t"] == "log":
        print("[dump]", p["m"])
    elif p["t"] == "classes":
        classes.extend(p["data"])
    elif p["t"] == "done":
        base = p["base"]
        done.set()


def render(c: dict) -> str:
    head = f"// {c['name']}\n{'enum' if c['enum'] else 'class'} {c['name']}" + (f" : {c['parent']}" if c["parent"] else "") + "\n{\n"
    body = []
    for f in c["fields"]:
        if c["enum"]:
            body.append(f"    {f['n']} = {f['v']}," if "v" in f else f"    // {f['t']} {f['n']}")
        else:
            body.append(f"    {'static ' if f['s'] else ''}{f['t']} {f['n']};" + ("" if f["s"] else f" // 0x{f.get('o', 0):X}"))
    for m in c["methods"]:
        body.append(f"    {'static ' if m['s'] else ''}{m['r']} {m['n']}({', '.join(m['p'])}); // RVA 0x{m['rva']:X}")
    return head + "\n".join(body) + "\n}\n"


def main() -> None:
    session = frida.attach(PROC)
    script = session.create_script((HERE / "frida_dump_cs.js").read_text(encoding="utf-8"))
    script.on("message", on_message)
    script.load()
    if not done.wait(900):
        print("[dump] timed out")
    session.detach()
    if not classes:
        sys.exit("[dump] nothing dumped, see messages above")
    OUT_CS.parent.mkdir(parents=True, exist_ok=True)
    OUT_CS.write_text(f"// GameAssembly.dll base at dump time: {base}\n\n" + "\n".join(render(c) for c in classes), encoding="utf-8")
    rows = [
        {"name": f"{c['name']}$${m['n']}", "rva": m["rva"], "sig": f"{m['r']} {m['n']}({', '.join(m['p'])})"}
        for c in classes for m in c["methods"] if m["rva"]
    ]
    OUT_MAP.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"[dump] {len(classes)} classes, {len(rows)} methods -> {OUT_CS}, {OUT_MAP}")


if __name__ == "__main__":
    main()
