import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import rea_extract as rea  # noqa: E402


def test_extract_master_meta_metadata(tmp_path):
    m = tmp_path / "m.mdb"
    c = sqlite3.connect(m)
    c.execute("CREATE TABLE gacha_piece (id INTEGER, rarity INTEGER, item_id INTEGER, b BLOB)")
    c.execute("INSERT INTO gacha_piece VALUES (1, 3, 115, x'ff')")
    c.commit(); c.close()
    meta = tmp_path / "meta.sqlite"
    c = sqlite3.connect(meta); c.execute("CREATE TABLE a (i INTEGER, n TEXT)"); c.commit(); c.close()
    dat = tmp_path / "global-metadata.dat"
    dat.write_bytes(b"\x00\x01gacha/exec\x00item/show_exchange\x00noise_only\x00\xff")
    eps = tmp_path / "endpoints.json"
    eps.write_text(json.dumps({"GachaExec": {}, "ItemShowExchange": {}}))
    out = tmp_path / "out"
    assert rea.dump_master(m, out / "master") == 1
    assert json.loads((out / "master" / "gacha_piece.json").read_text())[0] == {"id": 1, "rarity": 3, "item_id": 115, "b": "ff"}
    assert rea.dump_meta(meta, out / "meta") == 1
    n, exact = rea.dump_metadata(dat, out, eps)
    assert exact == 2 and json.loads((out / "endpoints_exact.json").read_text())["gacha/exec"] == "GachaExec"
