"""Dump the running game's il2cpp global-metadata.dat from memory (Windows, stdlib only).

usage: python client/dump_metadata.py [--wait] [--timeout SEC] [--pid N] [--out DIR] [--allow-encrypted]
Start the game, get to the title screen, run this. Writes DIR/global-metadata.dat (default data/il2cpp_dump) and DIR/metadata_info.json.
It ignores dump_il2cpp.py's "already dumped" stamp, so it works even when the image was dumped earlier without metadata.
Exit 0 = readable metadata written (contains class names). Exit 1 = not found. Exit 3 = only the encrypted disk copy exists:
it is NOT written unless --allow-encrypted, because a file REA/Il2CppDumper cannot read looks like a success.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dump_il2cpp as d  # noqa: E402  (Proc, find_pid, scan_metadata, disk_metadata)


# version int32 at +4, first section offset (0xC0..0x3FF) at +8, 4 bytes of anything (the scrambled magic) before
_HDR = re.compile(rb"(?s)(?=.{4}([\x15-\x28])\x00\x00\x00[\x00-\xff][\x00-\x03]\x00\x00)")


def scan_headerless(proc: "d.Proc") -> tuple[bytes, int, int] | None:
    """Same job as d.scan_metadata, but the magic bytes are ignored: some builds wipe them after loading. Finds the header by its
    version + (offset, size) pair table, then puts the magic back. Returns (bytes, version, address) of the largest readable copy."""
    best = None
    for base, size in proc.regions(1 << 20):
        for off in range(0, size, d.CHUNK):
            data = proc.read(base + off, min(d.CHUNK + 0x20, size - off))
            if not data:
                continue
            for m in _HDR.finditer(data, 0, min(len(data), d.CHUNK)):
                i = m.start()
                if i % 4:
                    continue
                head = proc.read(base + off + i, 0x300)
                meta = d.metadata_size(d.MAGIC + head[4:]) if head and len(head) >= 0x300 else None
                if not meta:
                    continue
                addr = base + off + i
                blob = d.MAGIC + proc.read_lenient(addr, meta[1])[4:]
                if b"mscorlib" in blob and (best is None or len(blob) > len(best[0])):
                    best = (blob, meta[0], addr)
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", action="store_true", help="keep retrying until the game is up and the metadata is in memory")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "il2cpp_dump")
    ap.add_argument("--allow-encrypted", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    log = d.Log(a.out / "dump.log")
    deadline, disk_src = time.time() + a.timeout, None
    while True:
        try:
            pid = a.pid or d.find_pid(d.GAME_EXE)
            mod = d.Proc(pid).module(d.MODULE) if pid else None
            if not mod:
                log(f"waiting: {d.GAME_EXE} / {d.MODULE} not loaded")
            else:
                proc = d.Proc(pid)
                disk_src = d.disk_metadata(mod[2])
                log("scanning process memory for il2cpp metadata ...")
                meta = d.scan_metadata(proc)
                if not meta or b"mscorlib" not in meta[0]:
                    log("no readable header with magic; scanning for the header without magic ...")
                    meta = scan_headerless(proc) or meta
                if meta:
                    data, version, addr = meta
                    readable = b"mscorlib" in data
                    if readable or a.allow_encrypted:
                        (a.out / "global-metadata.dat").write_bytes(data)
                    (a.out / "metadata_info.json").write_text(json.dumps(
                        {"version": version, "address": hex(addr), "size": len(data), "readable": readable, "pid": pid}, indent=2))
                    log(f"found v{version} at {hex(addr)}, {len(data)} bytes, readable={readable}")
                    if readable:
                        log(f"written: {a.out / 'global-metadata.dat'}")
                        return 0
                    log("metadata in memory is still encrypted: load a scene past the title screen (the game decrypts it on use) and retry")
                else:
                    log("no metadata header in memory yet")
        except Exception:
            log("error: " + traceback.format_exc().strip().replace("\n", " | "))
        if not a.wait or time.time() > deadline:
            if disk_src and a.allow_encrypted:
                (a.out / "global-metadata.dat").write_bytes(disk_src.read_bytes())
                log(f"copied the encrypted disk file {disk_src}; Il2CppDumper cannot read it")
                return 3
            log("giving up: no readable metadata. Reach the title screen with the game running, then use --wait")
            return 1
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
