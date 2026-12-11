import importlib.util
import os
import struct
from pathlib import Path

spec = importlib.util.spec_from_file_location("dump_il2cpp", Path(__file__).resolve().parent.parent / "client" / "dump_il2cpp.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def fake_pe(base: int = 0x180000000) -> bytes:
    h = bytearray(0x400)
    h[:2] = b"MZ"
    struct.pack_into("<I", h, 0x3C, 0x80)
    h[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", h, 0x84, 0x8664, 2)  # machine, 2 sections
    struct.pack_into("<H", h, 0x80 + 20, 0xF0)
    opt = 0x80 + 24
    struct.pack_into("<H", h, opt, 0x20B)
    struct.pack_into("<Q", h, opt + 24, base)
    struct.pack_into("<II", h, opt + 32, 0x1000, 0x200)  # section / file alignment
    struct.pack_into("<II", h, opt + 56, 0x5000, 0x400)  # size of image / headers
    for i, (name, vsize, va) in enumerate([(b".text", 0x2800, 0x1000), (b".data", 0x1000, 0x4000)]):
        o = opt + 0xF0 + 40 * i
        h[o:o + len(name)] = name
        struct.pack_into("<IIII", h, o + 8, vsize, va, 0x2A00, 0x400 + i * 0x2A00)  # raw values that differ from the memory layout
    return bytes(h)


def test_parse_and_patch_pe_for_memory_layout() -> None:
    head = bytearray(fake_pe())
    info = d.parse_pe(bytes(head))
    assert info["size_of_image"] == 0x5000 and [s["name"] for s in info["sections"]] == [".text", ".data"]
    d.patch_pe_for_dump(head, info, 0x7FF600000000)
    again = d.parse_pe(bytes(head))
    assert again["image_base"] == 0x7FF600000000
    for s in info["sections"]:  # raw pointer == RVA, raw size = vsize rounded up
        assert struct.unpack_from("<II", head, s["hdr"] + 16) == (-(-s["vsize"] // 0x1000) * 0x1000, s["va"])


def fake_metadata(version: int = 31, header: int = 0x110) -> bytes:
    npairs = (header - 8) // 8
    pairs, off = [], header
    for i in range(npairs):
        size = 0x40 if i < npairs - 1 else 0
        pairs += [off, size]
        off += size
    return d.MAGIC + struct.pack("<i", version) + struct.pack(f"<{len(pairs)}i", *pairs) + bytes(off - header) + b"mscorlib.dll\0"[:0]


def test_metadata_size_from_header_pairs() -> None:
    blob = fake_metadata()
    head = blob + bytes(0x300)
    version, total = d.metadata_size(head[:0x300])
    assert version == 31 and total == len(blob)
    assert d.metadata_size(bytes(0x300)) is None  # no magic
    assert d.metadata_size(d.MAGIC + struct.pack("<i", 999) + bytes(0x300)) is None  # absurd version
    assert d.metadata_size(d.MAGIC + struct.pack("<ii", 31, 8) + bytes(0x300)) is None  # absurd header size


def test_entropy_separates_code_from_packed() -> None:
    assert d.entropy(bytes(4096)) == 0
    assert d.entropy(os.urandom(1 << 16)) > 7.9
    assert d.entropy(bytes(range(16)) * 256) < 5
