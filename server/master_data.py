"""Read-only accessor for local master.mdb and meta_decrypted.sqlite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


class MasterDataStore:
    def __init__(self, master_mdb_path: Path, meta_sqlite_path: Path) -> None:
        self.master_mdb_path = master_mdb_path
        self.meta_sqlite_path = meta_sqlite_path

    def _connect_ro(self, path: Path) -> sqlite3.Connection | None:
        if not path.exists():
            return None
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def get_summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "master_mdb_present": self.master_mdb_path.exists(),
            "meta_sqlite_present": self.meta_sqlite_path.exists(),
            "counts": {},
        }
        conn = self._connect_ro(self.master_mdb_path)
        if conn is not None:
            try:
                for tbl in (
                    "chara_data",
                    "card_data",
                    "support_card_data",
                    "skill_data",
                    "gacha_data",
                ):
                    summary["counts"][tbl] = conn.execute(
                        f"SELECT COUNT(*) FROM {tbl}"
                    ).fetchone()[0]
            finally:
                conn.close()
        return summary

    def list_cards(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return [{"id": 100101, "chara_id": 1001, "default_rarity": 3, "running_style": 1}]
        try:
            rows = conn.execute(
                "SELECT id, chara_id, default_rarity, running_style FROM card_data ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_support_cards(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return [{"id": 30001, "chara_id": 1001, "rarity": 3, "support_card_type": 1}]
        try:
            rows = conn.execute(
                "SELECT id, chara_id, rarity, support_card_type FROM support_card_data ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_active_gacha_ids(self, now_ts: int) -> list[int]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            rows = conn.execute(
                "SELECT id FROM gacha_data WHERE start_date <= ? AND end_date >= ? ORDER BY disp_order, id",
                (now_ts, now_ts),
            ).fetchall()
            return [int(r[0]) for r in rows]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def latest_gacha_id(self, card_type: int, now_ts: int) -> int | None:
        """Newest running regular banner (types 3/5/11/15) of a card type; ticket/free/old banners (1, 2, 13) have no assets."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return None
        try:
            r = conn.execute(
                "SELECT id FROM gacha_data WHERE card_type = ? AND type IN (3, 5, 11, 15) AND start_date <= ? AND end_date >= ? "
                "ORDER BY start_date DESC, id DESC LIMIT 1",
                (card_type, now_ts, now_ts),
            ).fetchone()
            return int(r[0]) if r else None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def gacha_movie_ids(self) -> set[int]:
        """Banner ids with an intro movie (movie/m/gacha/<id>/...) in the manifest; a listed banner without one -> client "video load failed"."""
        import re

        conn = self._connect_ro(self.meta_sqlite_path)
        if conn is None:
            return set()
        try:
            names = [r[0] for r in conn.execute("SELECT n FROM a WHERE n LIKE 'movie/m/gacha/%'")]
        except sqlite3.Error:
            return set()
        finally:
            conn.close()
        return {int(m.group(1)) for n in names if (m := re.match(r"movie/m/gacha/(\d+)/", n))}

    def running_gacha_with_movie(self, now_ts: int, limit: int = 6) -> list[int]:
        """Running regular banners (types 3/5/11/15; stamp-sheet/ticket/free types need extra client data and hang) with a manifest movie, newest first."""
        movies = self.gacha_movie_ids()
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None or not movies:
            return []
        try:
            rows = conn.execute(
                "SELECT id FROM gacha_data WHERE type IN (3, 5, 11, 15) AND start_date <= ? AND end_date >= ? ORDER BY start_date DESC, id DESC",
                (now_ts, now_ts),
            ).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        return [int(r[0]) for r in rows if int(r[0]) in movies][:limit]

    def gacha_movies(self) -> list[dict[str, Any]]:
        """Movies a banner plays, each row tagged with its banner id "g", newest banner first.

        movie/m/gacha/<id>/... is the banner intro; movie/m/announce/announce_<id 7 digits>_<n>_<n>.usm is the new-character
        PV the gacha top also plays. Either one missing from dat -> "video load failed -> back to title".
        """
        import re

        conn = self._connect_ro(self.meta_sqlite_path)
        if conn is None:
            return []
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT n, h, l FROM a WHERE n LIKE 'movie/m/gacha/%' OR n LIKE 'movie/m/announce/announce_%'")]
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        out = []
        for r in rows:
            if m := re.match(r"movie/m/(?:gacha/(\d+)/|announce/announce_(\d+)_)", r["n"]):
                out.append({**r, "g": int(m.group(1) or m.group(2))})
        out.sort(key=lambda r: -r["g"])
        return out

    def regular_gacha_ids(self) -> set[int]:
        """Banners of the types that need no extra client data (see running_gacha_with_movie), running or not."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return set()
        try:
            return {int(r[0]) for r in conn.execute("SELECT id FROM gacha_data WHERE type IN (3, 5, 11, 15)")}
        except sqlite3.Error:
            return set()
        finally:
            conn.close()

    def ticket_gacha_ids(self) -> set[int]:
        """Ticket/free banners (types 1, 2, 13) have no assets and hang the client (seen: listing 20032 killed the session)."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return set()
        try:
            return {int(r[0]) for r in conn.execute("SELECT id FROM gacha_data WHERE type IN (1, 2, 13)")}
        except sqlite3.Error:
            return set()
        finally:
            conn.close()

    def stampsheet_gacha_ids(self) -> set[int]:
        """Stamp-sheet banners hang the client (we send no sheet data).
        ponytail: table name not confirmed against a real master.mdb; matches any gacha*stamp* table with gacha_id."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return set()
        try:
            ids: set[int] = set()
            for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE '%gacha%stamp%'").fetchall():
                if any(c[1] == "gacha_id" for c in conn.execute(f'PRAGMA table_info("{t}")')):
                    ids |= {int(r[0]) for r in conn.execute(f'SELECT gacha_id FROM "{t}"')}
            return ids
        except sqlite3.Error:
            return set()
        finally:
            conn.close()

    def exchange_row(self, exchange_id: int) -> dict[str, Any] | None:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return None
        try:
            r = conn.execute("SELECT * FROM item_exchange WHERE id = ?", (exchange_id,)).fetchone()
            return dict(r) if r else None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def gacha_card_type(self, gacha_id: int) -> int | None:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return None
        try:
            r = conn.execute("SELECT card_type FROM gacha_data WHERE id = ?", (gacha_id,)).fetchone()
            return int(r[0]) if r else None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def get_gacha_pool(self, gacha_id: int) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return [
                {"card_id": 100101, "card_type": 1, "rarity": 3, "odds": 30000},
                {"card_id": 100201, "card_type": 1, "rarity": 2, "odds": 180000},
                {"card_id": 100301, "card_type": 1, "rarity": 1, "odds": 790000},
            ]
        try:
            rows = conn.execute(
                "SELECT card_id, card_type, rarity, odds, is_pickup FROM gacha_available WHERE gacha_id = ? LIMIT 500",
                (gacha_id,),
            ).fetchall()
            if not rows:
                # Fallback to top cards if gacha_id isn't in gacha_available
                cards = conn.execute(
                    "SELECT id AS card_id, 1 AS card_type, default_rarity AS rarity, 1000 AS odds, 0 AS is_pickup FROM card_data LIMIT 30"
                ).fetchall()
                return [dict(r) for r in cards]
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_dress_ids(self) -> list[int]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [r[0] for r in conn.execute("SELECT id FROM dress_data ORDER BY id")]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def chara_ids_for_cards(self, card_ids: list[int]) -> set[int]:
        """chara_id of each trainee card_id, from master card_data. No master -> empty set."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None or not card_ids:
            return set()
        try:
            marks = ",".join("?" * len(card_ids))
            return {int(r[0]) for r in conn.execute(f"SELECT DISTINCT chara_id FROM card_data WHERE id IN ({marks})", card_ids)}
        except sqlite3.Error:
            return set()
        finally:
            conn.close()

    def all_chara_ids(self) -> list[int]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [int(r[0]) for r in conn.execute("SELECT id FROM chara_data ORDER BY id")]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def support_card_ids(self, limit: int) -> list[int]:
        """First `limit` SSR support card ids in master.mdb; [] when there is no master file."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [int(r[0]) for r in conn.execute("SELECT id FROM support_card_data WHERE rarity = 3 ORDER BY id LIMIT ?", (limit,))]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def has_id(self, table: str, row_id: int) -> bool:
        """True if master.mdb has `table`.id == row_id. No master file or table -> True (cannot judge). `table` is a code constant, never user input."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return True
        try:
            return conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone() is not None
        except sqlite3.Error:
            return True
        finally:
            conn.close()

    def trained_card_info(self, card_id: int, rank_score: int) -> dict[str, int]:
        """Rarity, aptitudes, running style and rank for a trained character; empty when master.mdb is missing."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return {}
        try:
            row = conn.execute(
                "SELECT r.*, d.running_style FROM card_rarity_data r JOIN card_data d ON d.id = r.card_id"
                " WHERE r.card_id = ? ORDER BY r.rarity LIMIT 1", (card_id,)).fetchone()
            rank = conn.execute("SELECT id FROM single_mode_rank WHERE ? BETWEEN min_value AND max_value", (rank_score,)).fetchone()
            info = dict(row) if row else {}
            if rank:
                info["rank"] = int(rank[0])
            return info
        except sqlite3.Error:
            return {}
        finally:
            conn.close()

    def duplicate_pieces(self, card_id: int, rarity: int | None = None) -> int:
        """Pieces a duplicate trainee card turns into: gacha_piece.piece_num for its rarity (1 / 3 / 20 in master.mdb).
        The piece id is the card id (piece_data ids equal card_data ids). Rarity defaults to card_data.default_rarity."""
        fallback = {1: 1, 2: 3, 3: 20}
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return fallback.get(rarity or 3, 1)
        try:
            if rarity is None:
                r = conn.execute("SELECT default_rarity FROM card_data WHERE id = ?", (card_id,)).fetchone()
                rarity = int(r[0]) if r else 3
            row = conn.execute("SELECT piece_num FROM gacha_piece WHERE rarity = ?", (rarity,)).fetchone()
            return int(row[0]) if row else fallback.get(rarity, 1)
        except sqlite3.Error:
            return fallback.get(rarity or 3, 1)
        finally:
            conn.close()

    def valid_card_rarity(self, card_id: int, rarity: int) -> int:
        """Client's CalcCardStatus looks up card_rarity_data(card_id, rarity); a missing row -> NullReferenceException."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return rarity
        try:
            rows = [r[0] for r in conn.execute("SELECT rarity FROM card_rarity_data WHERE card_id = ?", (card_id,))]
        except sqlite3.Error:
            return rarity
        finally:
            conn.close()
        return rarity if not rows or rarity in rows else min(rows, key=lambda x: abs(x - rarity))

    def lookup_asset(self, asset_name: str) -> dict[str, Any] | None:
        conn = self._connect_ro(self.meta_sqlite_path)
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT i, n, d, g, l, c, h, m, k, s FROM a WHERE n = ? OR h = ? LIMIT 1",
                (asset_name, asset_name),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def list_manifests(self, limit: int = 20) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.meta_sqlite_path)
        if conn is None:
            return []
        try:
            rows = conn.execute("SELECT n, h FROM c LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_gacha_banners(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return [{"id": 1, "name": "Default Banner", "card_type": 1, "start_date": 0, "end_date": 0}]
        try:
            rows = conn.execute(
                """
                SELECT g.id, g.card_type, g.start_date, g.end_date, COALESCE(t.text, 'Banner #' || g.id) AS name
                FROM gacha_data g
                LEFT JOIN text_data t ON t.category = 26 AND t.[index] = g.id
                ORDER BY g.id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def list_story_events(self, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            rows = conn.execute(
                """
                SELECT s.story_event_id AS id, s.start_date, s.end_date,
                       COALESCE(t.text, 'Story Event #' || s.story_event_id) AS name
                FROM story_event_data s
                LEFT JOIN text_data t ON t.category = 189 AND t.[index] = s.story_event_id
                ORDER BY s.story_event_id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def _load_title_maps(self) -> tuple[dict[int, str], dict[int, str], set[str]]:
        chara_names: dict[int, str] = {}
        card_names: dict[int, str] = {}
        cuesheets: set[str] = set()
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return chara_names, card_names, cuesheets
        try:
            for r in conn.execute(
                "SELECT category, [index], text FROM text_data WHERE category IN (4, 6)"
            ).fetchall():
                if r["category"] == 6:
                    chara_names[int(r["index"])] = r["text"]
                elif r["category"] == 4:
                    card_names[int(r["index"])] = r["text"]
            for r in conn.execute("SELECT cue_sheet FROM audio_cuesheet").fetchall():
                cuesheets.add(r["cue_sheet"])
        finally:
            conn.close()
        return chara_names, card_names, cuesheets

    def search_assets(
        self,
        query: str = "",
        category: str = "all",
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        import re

        conn = self._connect_ro(self.meta_sqlite_path)
        if conn is None:
            return []

        where_parts = ["n NOT LIKE '//%'"]
        params: list[Any] = []

        if category == "audio":
            where_parts.append("(m = 'sound' OR n LIKE '%.acb' OR n LIKE '%.awb')")
        elif category == "model":
            where_parts.append("(n LIKE '3d/%' OR m IN ('chara', '_3d_cutt', 'mob'))")
        elif category == "texture":
            where_parts.append("(n LIKE '%utx_%' OR n LIKE '%Texture%' OR n LIKE '%texture%')")

        chara_names, card_names, cuesheets = self._load_title_maps()

        if query.strip():
            q_str = query.strip()
            q_low = q_str.lower()
            matching_ids = [
                str(cid) for cid, title in chara_names.items() if q_low in title.lower()
            ] + [
                str(cid) for cid, title in card_names.items() if q_low in title.lower()
            ]
            or_clauses = ["n LIKE ?", "h LIKE ?"]
            params.extend([f"%{q_str}%", f"%{q_str}%"])
            for mid in matching_ids[:15]:
                or_clauses.append("n LIKE ?")
                params.append(f"%{mid}%")
            where_parts.append(f"({' OR '.join(or_clauses)})")

        sql = f"SELECT n, h, m, l FROM a WHERE {' AND '.join(where_parts)} ORDER BY n LIMIT ?"
        params.append(limit)
        try:
            rows = conn.execute(sql, params).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                name = r["n"]
                game_title = ""
                # Resolve character/card title from 4-digit chara_id or 6-digit card_id in path
                m6 = re.search(r"(?<!\d)(\d{6})(?!\d)", name)
                m4 = re.search(r"(?<!\d)(1\d{3})(?!\d)", name)
                if m6 and int(m6.group(1)) in card_names:
                    game_title = card_names[int(m6.group(1))]
                elif m4 and int(m4.group(1)) in chara_names:
                    game_title = chara_names[int(m4.group(1))]
                else:
                    stem = name.rsplit("/", 1)[-1].split(".")[0]
                    if stem in cuesheets:
                        game_title = f"CueSheet: {stem}"
                results.append(
                    {
                        "name": name,
                        "hash": r["h"],
                        "category": r["m"],
                        "size_bytes": r["l"],
                        "game_title": game_title,
                    }
                )
            return results
        finally:
            conn.close()

    # ---- admin helpers -------------------------------------------------
    def _names(self, category: int) -> dict[int, str]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return {}
        try:
            return {int(r[0]): r[1] for r in conn.execute("SELECT [index], text FROM text_data WHERE category = ?", (category,))}
        except sqlite3.Error:
            return {}
        finally:
            conn.close()

    def list_items(self, q: str = "", limit: int = 80) -> list[dict[str, Any]]:
        """Items with in-game names (text_data category 23 = item name)."""
        names = self._names(23)
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return [{"id": i, "name": n} for i, n in list(names.items())[:limit]]
        try:
            ids = [int(r[0]) for r in conn.execute("SELECT id FROM item_data ORDER BY id")]
        except sqlite3.Error:
            ids = sorted(names)
        finally:
            conn.close()
        ql = q.strip().lower()
        out = []
        for i in ids:
            n = names.get(i, "")
            if ql and ql not in n.lower() and ql not in str(i):
                continue
            out.append({"id": i, "name": n or f"item {i}"})
            if len(out) >= limit:
                break
        return out

    def rows(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        """Any read-only master query; [] when master.mdb or the table is missing."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def row(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        r = self.rows(sql, args)
        return r[0] if r else None

    def gacha_piece(self, rarity: int) -> dict[str, Any]:
        """What a duplicate trainee of `rarity` converts into. master gacha_piece: piece_type 2 = common item (category 97,
        item 115 = 女神像 goddess statue) x piece_num (1 / 3 / 20); piece_type 1 would be pieces of the card itself."""
        return self.row("SELECT * FROM gacha_piece WHERE rarity = ?", (rarity,)) or {
            "piece_type": 2, "piece_num": {1: 1, 2: 3, 3: 20}.get(rarity, 1), "item_category": 97, "item_id": 115}

    def gacha_additional_pieces(self, gacha_id: int, card_type: int, card_id: int, rarity: int) -> int:
        """Bonus pieces every pull of this card earns on this banner (gacha_data.additional_piece_*_1..6; id/rarity 0 = any)."""
        g = self.row("SELECT * FROM gacha_data WHERE id = ?", (gacha_id,))
        if not g:
            return 0
        n = 0
        for i in range(1, 7):
            if (g.get(f"additional_piece_num_{i}") and g.get(f"additional_piece_target_card_type_{i}") == card_type
                    and g.get(f"additional_piece_target_card_id_{i}") in (0, card_id)
                    and g.get(f"additional_piece_target_rarity_{i}") in (0, rarity)):
                n += int(g[f"additional_piece_num_{i}"])
        return n

    def card_default_rarity(self, card_id: int) -> int | None:
        r = self.row("SELECT default_rarity FROM card_data WHERE id = ?", (card_id,))
        return int(r["default_rarity"]) if r else None

    def support_max_exp(self, support_card_id: int, limit_break_count: int = 4) -> int | None:
        """total_exp of the highest level this card reaches at `limit_break_count` (support_card_limit.limit_N)."""
        r = self.row("SELECT l.limit_0, l.limit_1, l.limit_2, l.limit_3, l.limit_4, s.rarity FROM support_card_data s "
                     "JOIN support_card_limit l ON l.rarity = s.rarity WHERE s.id = ?", (support_card_id,))
        if not r:
            return None
        lv = r[f"limit_{max(0, min(4, limit_break_count))}"]
        e = self.row("SELECT total_exp FROM support_card_level WHERE rarity = ? AND level = ?", (r["rarity"], lv))
        return int(e["total_exp"]) if e else None

    def _ids(self, sql: str) -> list[int]:
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [int(r[0]) for r in conn.execute(sql)]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def music_ids(self) -> list[int]:
        return self._ids("SELECT DISTINCT music_id FROM live_data ORDER BY music_id")

    def scenario_ids(self, now: int) -> list[int]:
        """Started single_mode_scenario ids (URA, Aoharu, ...); empty when master.mdb is missing."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            return [int(r[0]) for r in conn.execute("SELECT id FROM single_mode_scenario WHERE start_date <= ? ORDER BY id", (now,))]
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def item_ids(self) -> set[int]:
        """All item_data ids; empty when master.mdb is missing (cannot judge)."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return set()
        try:
            return {int(r[0]) for r in conn.execute("SELECT id FROM item_data")}
        except sqlite3.Error:
            return set()
        finally:
            conn.close()

    def find_money_item_ids(self) -> list[int]:
        # exact names only: substring matching also hit ~20 chocolates and GOLD coins (e.g. ゴールドシップの手作りチョコ)
        keys = {"お金", "ゴールド", "マニー", "Money", "Gold"}
        known = self.item_ids()  # a name without an item_data row would make the client NRE at login
        return [i for i, n in self._names(23).items() if n.strip() in keys and (not known or i in known)]

    def search_cards(self, q: str = "", kind: str = "chara", limit: int = 60) -> list[dict[str, Any]]:
        charas = self._names(6)
        card_names = self._names(4)
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return []
        try:
            if kind == "support":
                rows = conn.execute("SELECT id, chara_id, rarity FROM support_card_data ORDER BY id").fetchall()
            else:
                rows = conn.execute("SELECT id, chara_id, default_rarity AS rarity FROM card_data ORDER BY id").fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        ql = q.strip().lower()
        out = []
        for r in rows:
            cn = charas.get(int(r["chara_id"]), "")
            title = card_names.get(int(r["id"]), "") if kind != "support" else ""
            label = f"{title} {cn}".strip() or f"chara {r['chara_id']}"
            if ql and ql not in label.lower() and ql not in str(r["id"]) and ql not in str(r["chara_id"]):
                continue
            out.append({"id": int(r["id"]), "chara_id": int(r["chara_id"]), "rarity": int(r["rarity"]), "name": label})
            if len(out) >= limit:
                break
        return out

    def limit_break_cost(self, support_card_id: int) -> tuple[int, int] | None:
        """(item_id, item_num) for one limit break of this card's rarity; None when there is no item (R cards)."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return None
        try:
            r = conn.execute("SELECT l.item_id, l.item_num FROM support_card_limit_break l "
                             "JOIN support_card_data s ON s.rarity = l.rarity WHERE s.id = ?", (support_card_id,)).fetchone()
            return (int(r[0]), int(r[1])) if r else None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def release_card_ids(self) -> list[int]:
        """Trainee cards the note/scout screens treat as released: every card_data id below the 9M trial-card band."""
        return self._ids("SELECT id FROM card_data WHERE id < 9000000 ORDER BY id")

    def all_support_card_ids(self) -> list[int]:
        return self._ids("SELECT id FROM support_card_data ORDER BY id")

    def list_charas(self) -> list[dict[str, Any]]:
        return [{"id": i, "name": n} for i, n in sorted(self._names(6).items())]

    def resolve_chara_id(self, any_id: int) -> int | None:
        """A character id, or a trainee card id (-> that card's character). None when it is neither."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return any_id
        try:
            if conn.execute("SELECT 1 FROM chara_data WHERE id = ?", (any_id,)).fetchone():
                return any_id
            r = conn.execute("SELECT chara_id FROM card_data WHERE id = ?", (any_id,)).fetchone()
            return int(r[0]) if r else None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def resolve_gacha_target(self, target_id: int) -> dict[str, Any] | None:
        """Accept a trainee card id, support card id, or a chara id (-> that chara's first trainee card)."""
        conn = self._connect_ro(self.master_mdb_path)
        if conn is None:
            return {"card_type": 1, "card_id": target_id, "rarity": 3}
        try:
            r = conn.execute("SELECT id, default_rarity FROM card_data WHERE id = ?", (target_id,)).fetchone()
            if r:
                return {"card_type": 1, "card_id": int(r[0]), "rarity": int(r[1])}
            r = conn.execute("SELECT id, rarity FROM support_card_data WHERE id = ?", (target_id,)).fetchone()
            if r:
                return {"card_type": 2, "card_id": int(r[0]), "rarity": int(r[1])}
            r = conn.execute("SELECT id, default_rarity FROM card_data WHERE chara_id = ? ORDER BY id LIMIT 1", (target_id,)).fetchone()
            if r:
                return {"card_type": 1, "card_id": int(r[0]), "rarity": int(r[1])}
        except sqlite3.Error:
            return None
        finally:
            conn.close()
        return None
