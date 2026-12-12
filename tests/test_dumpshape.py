import json
from pathlib import Path

from server.services import dumpshape

D = Path(__file__).resolve().parent.parent / "data" / "decoded"


def _walk(v, t, classes, path, bad, depth=0):
    """Every field of the game class present, no null object/array."""
    if depth > 7:  # self-referencing classes stop at the same depth as dumpshape
        return
    t, arr = dumpshape._elem(t)
    if arr:
        if not isinstance(v, list):
            bad.append(path)
        return
    k = t.replace("Gallop.", "")
    if k not in classes:
        return
    if not isinstance(v, dict):
        bad.append(path)
        return
    for n, ft in classes[k]:
        if n not in v:
            bad.append(f"{path}.{n}")
        else:
            _walk(v[n], ft, classes, f"{path}.{n}", bad, depth + 1)


def test_every_reply_type_completes_from_empty():
    types = json.loads((D / "response_types.json").read_text(encoding="utf-8"))
    classes = json.loads((D / "reply_classes.json").read_text(encoding="utf-8"))
    assert len(types) > 900
    bad = []
    for name, t in types.items():
        _walk(dumpshape._fill({}, t, classes, 0), t, classes, name, bad)
    assert not bad, bad[:5]


def test_festa_start_null_objects_are_filled_and_real_values_kept():
    data = {"single_mode_start_common": {"chara_info": {"speed": 77, "support_card_array": [{"position": 1}]},
                                         "training_roadmap_selected_info": {"character": {"speed": None}}}}
    out = dumpshape.complete("single_mode_festa/start", data)
    c = out["single_mode_start_common"]
    assert c["chara_info"]["speed"] == 77
    assert c["chara_info"]["support_card_array"][0]["training_partner_state"] == 0
    assert isinstance(c["training_roadmap_selected_info"]["character"]["speed"], dict)
    assert "festa_data_set" in out and isinstance(out["festa_data_set"]["act_info_array"], list)


def test_unknown_endpoint_untouched():
    assert dumpshape.complete("no/such_thing", {"a": None}) == {"a": None}
