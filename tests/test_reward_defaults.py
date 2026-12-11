"""Schema defaults must not expand self-referencing types, and exchange must read the client's real request keys."""

from __future__ import annotations

import json
from pathlib import Path

from server import schema
from server.services.items import _exchange_entries

REAL = Path(__file__).resolve().parent.parent / "data" / "response_schema.json"


def test_self_referencing_type_is_null() -> None:
    sch = {"A": [["x", "System.Int32"], ["child", "A"], ["other", "B"]], "B": [["back", "A"], ["y", "System.Int32"]]}
    d = schema._default("A", sch, 6)
    assert d["child"] is None and d["other"] == {"back": None, "y": 0}


def test_real_reward_summary_has_no_nested_bonus_info() -> None:
    if not REAL.is_file():
        return
    d = schema.default_of("Gallop.RewardSummaryInfo", REAL)
    assert d["add_card_bonus_info"] is None
    assert d["add_card_list"] == [] and d["add_piece_list"] == []


def test_exchange_reads_count_not_current_num() -> None:
    assert _exchange_entries({"current_num": 999999999, "exchange_id": 3302, "count": 25}) == [(3302, 25)]
    assert _exchange_entries({"exchange_id": 5523199, "count": 1, "current_num": 999}) == [(5523199, 1)]
