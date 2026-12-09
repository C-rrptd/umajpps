"""Attach Frida to UmamusumePrettyDerby_Jpn.exe in non-intrusive record mode."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import frida

try:
    import msgpack  # type: ignore
except ImportError:
    msgpack = None

SCRIPT_PATH = Path(__file__).parent / "frida_record.js"
OUT_FILES = [
    Path(r"C:\Users\C_rrptd\Desktop\uma_official_capture.jsonl"),
    Path(__file__).resolve().parent.parent / "data" / "official_capture.jsonl",
]


def _write_record(record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
    for p in OUT_FILES:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(line)


def main() -> None:
    print("[record] Launching UmamusumePrettyDerby_Jpn via Steam (AppID 3564400)...")
    subprocess.Popen(["cmd", "/c", "start", "", "steam://rungameid/3564400"])

    pid = None
    for _ in range(60):
        try:
            for p in frida.get_local_device().enumerate_processes():
                if p.name.lower() == "umamusumeprettyderby_jpn.exe":
                    pid = p.pid
                    break
        except Exception:
            pass
        if pid:
            break
        time.sleep(0.5)

    if not pid:
        print("[record] Timed out waiting for UmamusumePrettyDerby_Jpn.exe")
        sys.exit(1)

    print(f"[record] Attaching to PID {pid}...")
    session = frida.attach(pid)
    script = session.create_script(SCRIPT_PATH.read_text(encoding="utf-8"))

    last_url = ""

    def on_message(message, data):
        nonlocal last_url
        if message.get("type") != "send":
            print("[record] msg:", message)
            return
        payload = message.get("payload", {})
        kind = payload.get("kind")
        if kind == "api_url":
            last_url = payload.get("url", "")
            print(f"[record] API -> {last_url}")
        elif kind == "cdn_url":
            print(f"[record] CDN -> {payload.get('url')}")
        elif kind == "ready":
            print(f"[record] Recorder active @ {payload.get('base')}. Play normally; Ctrl+C to stop.")
            return

        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "url": payload.get("url", last_url),
        }
        if data:
            rec["size"] = len(data)
            if msgpack is not None:
                try:
                    rec["decoded"] = msgpack.unpackb(data, raw=False)
                except Exception:
                    rec["raw_b64"] = base64.b64encode(data).decode("ascii")
            else:
                rec["raw_b64"] = base64.b64encode(data).decode("ascii")
        _write_record(rec)

    script.on("message", on_message)
    script.load()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[record] Stopped. Capture saved to Desktop\\uma_official_capture.jsonl")
        session.detach()


if __name__ == "__main__":
    main()
