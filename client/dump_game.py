"""Attach to the RUNNING hooked game and dump its class data. Two modes:

    python client\\dump_game.py cs       -> data/dump.cs (readable) + data/script_methods.json (RVA map for REA / Ghidra / IDA)
    python client\\dump_game.py schema   -> data/response_schema.json (reply field types, read by server/schema.py)

Start the game with connect_game.ps1 (private server up), wait for the lobby, then run it.
Never start the game without the hook for this: an unhooked client talks to the real servers.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import frida

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
PROC = "UmamusumePrettyDerby_Jpn.exe"

mode = sys.argv[1] if len(sys.argv) > 1 else ""
if mode not in ("cs", "schema"):
    sys.exit(__doc__)

classes: list[dict] = []
schema: dict = {}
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
        if mode == "cs":
            classes.extend(p["data"])
        else:
            schema.update(p["data"])
    elif p["t"] == "done":
        base = p.get("base", base)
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
    script = session.create_script((HERE / ("frida_dump_cs.js" if mode == "cs" else "frida_dump_schema.js")).read_text(encoding="utf-8"))
    script.on("message", on_message)
    script.load()
    if not done.wait(900 if mode == "cs" else 300):
        print("[dump] timed out")
    session.detach()
    if not (classes or schema):
        sys.exit("[dump] nothing dumped, see messages above")
    DATA.mkdir(parents=True, exist_ok=True)
    if mode == "schema":
        out = DATA / "response_schema.json"
        out.write_text(json.dumps(schema, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[dump] wrote {len(schema)} classes -> {out}")
        return
    (DATA / "dump.cs").write_text(f"// GameAssembly.dll base at dump time: {base}\n\n" + "\n".join(render(c) for c in classes), encoding="utf-8")
    rows = [
        {"name": f"{c['name']}$${m['n']}", "rva": m["rva"], "sig": f"{m['r']} {m['n']}({', '.join(m['p'])})"}
        for c in classes for m in c["methods"] if m["rva"]
    ]
    (DATA / "script_methods.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"[dump] {len(classes)} classes, {len(rows)} methods -> {DATA / 'dump.cs'}, {DATA / 'script_methods.json'}")


if __name__ == "__main__":
    main()
