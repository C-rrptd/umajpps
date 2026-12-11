"""scan_headerless finds an il2cpp metadata blob whose magic was wiped, and restores the magic."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "client"))
import dump_metadata as dm  # noqa: E402


class FakeProc:
    def __init__(self, mem: bytes, base: int = 0x10000) -> None:
        self.mem, self.base = mem, base

    def regions(self, _min):
        yield self.base, len(self.mem)

    def read(self, addr, size):
        o = addr - self.base
        return self.mem[o:o + size] if 0 <= o < len(self.mem) else None

    read_lenient = read


def _blob() -> bytes:
    first = 0x110
    pairs = [first, 0x40, first + 0x40, 0x40] + [first + 0x80, 0x10] * ((first - 8) // 8 - 2)
    head = b"\0\0\0\0" + struct.pack("<ii", 29, first) + struct.pack(f"<{len(pairs)}i", *pairs)
    head = head[:first].ljust(first, b"\0")
    return head + b"mscorlib.dll\0" + b"x" * 0x200


def test_finds_header_without_magic():
    blob = _blob()
    mem = b"\xaa" * 0x1000 + blob + b"\0" * 0x1000
    mem += b"\0" * (0x100000 - len(mem) % 0x100000)
    got = dm.scan_headerless(FakeProc(mem))
    assert got and got[1] == 29 and got[0][:4] == dm.d.MAGIC and b"mscorlib" in got[0]
