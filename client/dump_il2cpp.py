"""Dump the running game's unpacked GameAssembly.dll and il2cpp global-metadata.dat from memory (Windows, stdlib only).

usage: python client/dump_il2cpp.py [--wait] [--pid N] [--out DIR] [--timeout SEC] [--force]

Reads the game with ReadProcessMemory: nothing is injected, so it can run beside the Frida hook.
Waits until the code is unpacked (low entropy) and the metadata is in memory, then writes to DIR (default data/il2cpp_dump):
  GameAssembly_dump.dll  image in memory layout, section headers fixed so Il2CppDumper/Ghidra/REA can open it
  global-metadata.dat    decrypted metadata copied from memory
  dump.log               what it is waiting on, step by step (send this when nothing gets dumped)
  dump_info.json         base address (enter it when Il2CppDumper asks for the dump address), sizes, version
Skips when this build was already dumped; --force redoes it.
The image is written FIRST, so REA/Ghidra get a dll even when the metadata cannot be found. If the metadata is not in memory
after 3 scans, the (still encrypted) global-metadata.dat from the game folder is copied instead and dump_info.json says so.
Then run client/dump_names.py to turn dump.cs into an RVA -> name table for REA.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import struct
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

GAME_EXE = "UmamusumePrettyDerby_Jpn.exe"
MODULE = "GameAssembly.dll"
MAGIC = bytes.fromhex("af1bb1fa")  # 0xFAB11BAF little endian
CHUNK = 4 << 20
PAGE = 0x1000


# ---- pure helpers (no Windows needed, unit tested) -------------------------------------------------------------

def entropy(data: bytes) -> float:
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in Counter(data).values()) if n else 0.0


def parse_pe(head: bytes) -> dict:
    if head[:2] != b"MZ":
        raise ValueError("not an MZ image")
    pe = struct.unpack_from("<I", head, 0x3C)[0]
    if head[pe:pe + 4] != b"PE\0\0":
        raise ValueError("no PE signature")
    nsec = struct.unpack_from("<H", head, pe + 6)[0]
    opt = pe + 24
    if struct.unpack_from("<H", head, opt)[0] != 0x20B:
        raise ValueError("not a PE32+ (64-bit) image")
    optsize = struct.unpack_from("<H", head, pe + 20)[0]
    size_of_image, size_of_headers = struct.unpack_from("<II", head, opt + 56)
    sections = []
    for i in range(nsec):
        o = opt + optsize + 40 * i
        vsize, va = struct.unpack_from("<II", head, o + 8)
        sections.append({"name": head[o:o + 8].rstrip(b"\0").decode("ascii", "replace"), "vsize": vsize, "va": va, "hdr": o})
    return {"opt": opt, "image_base": struct.unpack_from("<Q", head, opt + 24)[0], "size_of_image": size_of_image,
            "size_of_headers": size_of_headers, "sections": sections}


def patch_pe_for_dump(head: bytearray, info: dict, runtime_base: int) -> None:
    """A memory image has raw offset == RVA. Rewrite the headers to say so, and to the base it was really loaded at."""
    struct.pack_into("<Q", head, info["opt"] + 24, runtime_base)
    struct.pack_into("<I", head, info["opt"] + 36, struct.unpack_from("<I", head, info["opt"] + 32)[0])  # FileAlignment = SectionAlignment
    for s in info["sections"]:
        raw = min(-(-s["vsize"] // PAGE) * PAGE, info["size_of_image"] - s["va"])
        struct.pack_into("<II", head, s["hdr"] + 16, raw, s["va"])  # SizeOfRawData, PointerToRawData


def metadata_size(head: bytes) -> tuple[int, int] | None:
    """(version, total size) of the il2cpp metadata whose header is `head`, from its (offset, size) pairs; None if implausible."""
    if len(head) < 0x300 or head[:4] != MAGIC:
        return None
    version, first = struct.unpack_from("<ii", head, 4)
    if not 21 <= version <= 40 or not 0xC0 <= first <= 0x300 or first % 4:
        return None
    pairs = struct.unpack_from(f"<{(first - 8) // 4 // 2 * 2}i", head, 8)
    ends = [o + s for o, s in zip(pairs[::2], pairs[1::2]) if o >= first and 0 <= s and o + s < 1 << 30]
    if not ends or pairs[1] <= 0:
        return None
    return version, max(ends)


# ---- Windows process access ------------------------------------------------------------------------------------

class Proc:
    def __init__(self, pid: int) -> None:
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        k.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        self.k, self.pid = k, pid
        self.h = k.OpenProcess(0x0410, False, pid)  # QUERY_INFORMATION | VM_READ
        if not self.h:
            raise OSError(f"OpenProcess({pid}) failed (error {ctypes.get_last_error()}); run this as the same user as the game, or as admin")

    def read(self, addr: int, size: int) -> bytes | None:
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        ok = self.k.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        return buf.raw if ok and got.value == size else None

    def read_lenient(self, addr: int, size: int) -> bytes:
        """Whole read when possible, else page by page with zeros for pages that cannot be read."""
        data = self.read(addr, size)
        if data is not None:
            return data
        return b"".join(self.read(addr + p, min(PAGE, size - p)) or bytes(min(PAGE, size - p)) for p in range(0, size, PAGE))

    def regions(self, min_size: int):
        class MBI(ctypes.Structure):
            _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", ctypes.c_uint32),
                        ("PartitionId", ctypes.c_uint16), ("RegionSize", ctypes.c_size_t), ("State", ctypes.c_uint32),
                        ("Protect", ctypes.c_uint32), ("Type", ctypes.c_uint32)]
        mbi, addr = MBI(), 0
        while addr < 0x7FFFFFFF0000 and self.k.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if mbi.State == 0x1000 and mbi.Protect and not mbi.Protect & 0x101 and size >= min_size:  # committed, not NOACCESS/GUARD
                yield base, size
            addr = base + size

    def module(self, name: str) -> tuple[int, int, str] | None:
        from ctypes import wintypes

        class ME(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("th32ModuleID", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("GlblcntUsage", wintypes.DWORD), ("ProccntUsage", wintypes.DWORD), ("modBaseAddr", ctypes.c_void_p),
                        ("modBaseSize", wintypes.DWORD), ("hModule", wintypes.HMODULE), ("szModule", ctypes.c_wchar * 256),
                        ("szExePath", ctypes.c_wchar * 260)]
        k = self.k
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        snap = k.CreateToolhelp32Snapshot(0x18, self.pid)  # SNAPMODULE | SNAPMODULE32
        if snap in (None, wintypes.HANDLE(-1).value):
            return None
        me = ME()
        me.dwSize = ctypes.sizeof(ME)
        try:
            ok = k.Module32FirstW(ctypes.c_void_p(snap), ctypes.byref(me))
            while ok:
                if me.szModule.lower() == name.lower():
                    return me.modBaseAddr, me.modBaseSize, me.szExePath
                ok = k.Module32NextW(ctypes.c_void_p(snap), ctypes.byref(me))
        finally:
            k.CloseHandle(ctypes.c_void_p(snap))
        return None


def find_pid(exe: str) -> int | None:
    from ctypes import wintypes

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # SNAPPROCESS
    pe = PE()
    pe.dwSize = ctypes.sizeof(PE)
    try:
        ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe))
        while ok:
            if pe.szExeFile.lower() == exe.lower():
                return pe.th32ProcessID
            ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe))
    finally:
        k.CloseHandle(ctypes.c_void_p(snap))
    return None


# ---- dump steps ------------------------------------------------------------------------------------------------

def code_unpacked(proc: Proc, base: int, info: dict) -> bool:
    """Packed code is ~8 bits/byte on disk; once the game has unpacked it, a sample from .text drops under 7."""
    text = next((s for s in info["sections"] if s["name"] == ".text"), max(info["sections"], key=lambda s: s["vsize"]))
    sample = proc.read(base + text["va"] + text["vsize"] // 2, 1 << 20)
    return sample is not None and entropy(sample) < 7.0


def scan_metadata(proc: Proc) -> tuple[bytes, int, int] | None:
    """Find il2cpp metadata anywhere in the process. Returns (bytes, version, address); prefers a copy that holds readable names."""
    found = []
    for base, size in proc.regions(1 << 20):
        for off in range(0, size, CHUNK):
            data = proc.read(base + off, min(CHUNK + 3, size - off))
            i = data.find(MAGIC) if data else -1
            while i != -1:
                if i < CHUNK:
                    head = proc.read(base + off + i, 0x300)
                    meta = metadata_size(head) if head else None
                    if meta:
                        found.append((meta[1], meta[0], base + off + i))
                i = data.find(MAGIC, i + 1)
    best = None
    for total, version, addr in sorted(found, reverse=True):
        data = proc.read_lenient(addr, total)
        if b"mscorlib" in data:  # decrypted: image names are readable
            return data, version, addr
        best = best or (data, version, addr)
    return best


def dump_image(proc: Proc, base: int, info: dict, out: Path) -> None:
    with open(out, "wb") as f:
        for off in range(0, info["size_of_image"], CHUNK):
            f.write(proc.read_lenient(base + off, min(CHUNK, info["size_of_image"] - off)))
    with open(out, "r+b") as f:
        head = bytearray(f.read(PAGE))
        patch_pe_for_dump(head, info, base)
        f.seek(0)
        f.write(head)


def disk_metadata(dll_path: str) -> Path | None:
    """The game's own (encrypted) metadata file, next to GameAssembly.dll."""
    for p in Path(dll_path).parent.glob("*_Data/il2cpp_data/Metadata/global-metadata.dat"):
        return p
    return None


class Log:
    """Print and append to dump.log; a line identical to the previous one is skipped so waiting does not flood the file."""
    def __init__(self, path: Path) -> None:
        self.path, self.last = path, ""

    def __call__(self, msg: str) -> None:
        if msg != self.last:
            self.last = msg
            line = f"{time.strftime('%H:%M:%S')} [dump] {msg}"
            print(line, flush=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pid", type=int)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "il2cpp_dump")
    ap.add_argument("--wait", action="store_true", help="keep retrying until the game is up and unpacked")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if sys.platform != "win32":
        print("Windows only (reads the game process with ReadProcessMemory)")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    log = Log(args.out / "dump.log")
    log(f"started: pid={args.pid or 'auto'} wait={args.wait} python={sys.version.split()[0]}")
    stamp_file = args.out / "dump_info.json"
    deadline, last_scan, imaged, scans = time.time() + args.timeout, 0.0, False, 0
    while True:
        try:
            pid = args.pid or find_pid(GAME_EXE)
            if not pid:
                log(f"waiting: {GAME_EXE} is not running")
            proc = Proc(pid) if pid else None
            mod = proc.module(MODULE) if proc else None
            if pid and not mod:
                log(f"waiting: pid {pid} is up but {MODULE} is not loaded yet")
            if mod:
                base, size, path = mod
                disk = Path(path).stat()
                stamp = {"dll_size": disk.st_size, "dll_mtime": int(disk.st_mtime)}
                if not args.force and stamp_file.exists() and {k: json.loads(stamp_file.read_text()).get(k) for k in stamp} == stamp:
                    log("this build is already dumped (use --force to redo)")
                    return 0
                info = parse_pe(proc.read(base, PAGE) or b"")
                packed = not code_unpacked(proc, base, info)
                if packed:
                    log(f"waiting: {MODULE} at {hex(base)} still looks packed (.text entropy >= 7); get to the title screen")
                elif time.time() - last_scan > 10:
                    last_scan = time.time()
                    img = args.out / "GameAssembly_dump.dll"
                    if not imaged:
                        log("code is unpacked, dumping the image first ...")
                        dump_image(proc, base, info, img)
                        imaged = True
                        log(f"image written: {img} ({info['size_of_image']} bytes, base {hex(base)})")
                    log("scanning process memory for il2cpp metadata ...")
                    meta = scan_metadata(proc)
                    scans += 1
                    extra = {}
                    if meta:
                        data, version, addr = meta
                        (args.out / "global-metadata.dat").write_bytes(data)
                        extra = {"metadata_version": version, "metadata_address": hex(addr), "metadata_size": len(data),
                                 "metadata_readable": b"mscorlib" in data}
                    elif scans < 3:
                        log("metadata not found in memory yet")
                    else:  # ponytail: encrypted disk copy, not decrypted; REA still works from dump.cs names + the image
                        src = disk_metadata(path)
                        if src:
                            (args.out / "global-metadata.dat").write_bytes(src.read_bytes())
                        extra = {"metadata_readable": False, "metadata_source": str(src) if src else "none found"}
                        log(f"metadata is not in memory; copied the encrypted disk file: {src}")
                    if extra:
                        stamp_file.write_text(json.dumps({**stamp, "pid": pid, "base": hex(base), "size_of_image": info["size_of_image"],
                                                          "time": int(time.time()), **extra}, indent=2))
                        log(f"done: {args.out}; dump address {hex(base)}"
                            + ("" if extra.get("metadata_readable") else "; metadata NOT readable (image is fine for REA)"))
                        return 0
        except Exception:  # keep waiting, but leave the full traceback in dump.log so a crash is never silent
            log("error: " + traceback.format_exc().strip().replace("\n", " | "))
        if not args.wait or time.time() > deadline:
            log("giving up: game not ready (start it and reach the title screen, or pass --wait)")
            return 1
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
