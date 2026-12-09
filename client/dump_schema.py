"""Attach to the RUNNING hooked game and dump response schemas to data/response_schema.json.

Start the game with connect_game.ps1 (private server up), wait for the lobby, then run:
    .\\.venv\\Scripts\\python.exe client\\dump_schema.py
Never start the game without the hook for this: an unhooked client talks to the real servers.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import frida

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "data" / "response_schema.json"
PROC = "UmamusumePrettyDerby_Jpn.exe"

schema: dict = {}
done = threading.Event()


def on_message(msg, _data) -> None:
    if msg["type"] == "error":
        print(msg.get("stack") or msg)
        done.set()
        return
    p = msg["payload"]
    if p["t"] == "log":
        print("[dump]", p["m"])
    elif p["t"] == "classes":
        schema.update(p["data"])
    elif p["t"] == "done":
        done.set()


def main() -> None:
    session = frida.attach(PROC)
    script = session.create_script((HERE / "frida_dump_schema.js").read_text(encoding="utf-8"))
    script.on("message", on_message)
    script.load()
    if not done.wait(300):
        print("[dump] timed out")
    session.detach()
    if not schema:
        sys.exit("[dump] nothing dumped, see messages above")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(schema, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[dump] wrote {len(schema)} classes -> {OUT}")


if __name__ == "__main__":
    main()
