"""Player profile, inventory, and load/index payload builder."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from server.services import pieces as pieces_svc
from server.services import upgrades
from server.db import db_session, utc_now_iso
from server.services import decks as decks_svc, veterans


# Client dereferences these without a null check (dump.cs: LoginResponse.CommonResponse), so null -> NullReferenceException.
_REQUIRED_OBJECTS: dict[str, dict[str, Any]] = {
    "rental_deck_info": {"rental_deck_id": 0, "owner_viewer_id": 0, "support_card_id": 0, "exp": 0},
    "circle_data": {"circle_info": {}, "circle_user": {}},
    "collect_raid_login_info": {},
}


def _home_positions(acc: Any, cards: list[dict[str, Any]]) -> dict[str, int]:
    # Client's WorkHomeFavoriteData.RebuildCharacterSet indexes per-position; zeroed slots -> ArgumentOutOfRange. Fill all 4 with owned charas.
    leader = int(acc["leader_chara_id"])
    dress = int(acc["leader_chara_dress_id"])
    picks = [(leader, dress)]
    for c in cards:
        cid = int(c["card_id"]) // 100
        if cid not in {p[0] for p in picks}:
            picks.append((cid, int(c["card_id"])))
    while len(picks) < 4:
        picks.append(picks[0])
    out: dict[str, int] = {}
    for i, (cid, dr) in enumerate(picks[:4], 1):
        out[f"position{i}_chara_id"] = cid
        out[f"position{i}_cloth_id"] = dr
        out[f"position{i}_cloth_color_id"] = 0
    return out


def get_player_snapshot(db_path: Path, viewer_id: int, res_version: str, master: Any = None) -> dict[str, Any]:
    from server.services.variables import get_variable

    active_banner_id = int(get_variable(db_path, "gacha.active_banner_id"))
    active_event_id = int(get_variable(db_path, "event.active_story_event_id"))
    with db_session(db_path) as conn:
        missing = conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None
    if missing and viewer_id > 0:
        # DB reset/restored but the client still holds the old id: KeyError -> HTTP 500 -> client crash
        from server.services import auth

        auth.signup(db_path, viewer_id=viewer_id)
    with db_session(db_path) as conn:
        acc = conn.execute(
            "SELECT * FROM accounts WHERE viewer_id = ?",
            (viewer_id,),
        ).fetchone()
        if acc is None:
            raise KeyError(f"Account not found: {viewer_id}")

        # Client resolves home_position_info cloth ids through WorkDressData (built from cloth_list); an unowned id -> NullReferenceException.
        dress_ids = master.list_dress_ids() if master is not None else []

        # Shop rows with condition_type 5 (49 of them, values 1001-1049) are unlocked by owning that character: list every owned
        # card's character plus any admin-granted ones, not a fixed three.
        granted = {r["chara_id"] for r in conn.execute("SELECT chara_id FROM user_charas WHERE viewer_id = ?", (viewer_id,))}
        cards = [
            {
                "card_id": r["card_id"],
                "rarity": master.valid_card_rarity(r["card_id"], r["rarity"]) if master is not None else r["rarity"],
                "talent_level": r["talent_level"],
                "skill_data_array": upgrades.card_skills(db_path, viewer_id, r["card_id"]),
                "create_time": r["created_at"],
            }
            for r in conn.execute(
                "SELECT * FROM user_cards WHERE viewer_id = ? ORDER BY card_id",
                (viewer_id,),
            ).fetchall()
        ]

        chara_ids = sorted({1001, 1002, 1003} | granted | (master.chara_ids_for_cards([c["card_id"] for c in cards]) if master is not None else set()))

        supports = [
            {
                "viewer_id": r["viewer_id"],
                "support_card_id": r["support_card_id"],
                "exp": r["exp"],
                "limit_break_count": r["limit_break_count"],
                "favorite_flag": r["favorite_flag"],
                "stock": r["stock"],
                "possess_time": r["possess_time"],
            }
            for r in conn.execute(
                "SELECT * FROM user_support_cards WHERE viewer_id = ? ORDER BY support_card_id",
                (viewer_id,),
            ).fetchall()
        ]

        known_items = master.item_ids() if master is not None else set()  # unknown id -> client NRE at login
        items = [
            {"item_id": r["item_id"], "number": r["number"]}
            for r in conn.execute(
                "SELECT * FROM user_items WHERE viewer_id = ? ORDER BY item_id",
                (viewer_id,),
            ).fetchall()
            if not known_items or r["item_id"] in known_items
        ]


        trained = veterans.trained_chara_list(db_path, viewer_id, master)

        snap = {
            "common_define": {
                "change_date_hour": 5,
                "trained_chara_default_save_num": 15,
                "max_trainer_point": 100,
                "trainer_point_recovery_time": 600,
                "trainer_point_recovery_unit_value": 1,
                "max_race_point": 5,
                "race_point_recovery_time": 7200,
                "race_point_recovery_unit_value": 1,
                "single_mode_trainer_point_use_value": 30,
                "gacha_movie_load_timeout": int(get_variable(db_path, "client.gacha_movie_load_timeout")),
            },
            "user_info": {
                "viewer_id": acc["viewer_id"],
                "name": acc["name"],
                "honor_data": None,
                "sex": 1,
                "tutorial_step": acc["tutorial_step"],
                "leader_chara_id": acc["leader_chara_id"],
                "support_card_id_array": [s["support_card_id"] for s in supports[:6]],
                "partner_chara_id_array": [],
                "bonus_follow_num": 0,
                "comment": acc["comment"],
                "birth_day": "",
                "fan": acc["fan"],
                "directory_level": 1,
                "rank_score": max((t["rank_score"] for t in trained), default=0),
                "best_team_evaluation_point": 0,
                "create_time": acc["created_at"],
                "update_time": acc["updated_at"],
                "leader_chara_dress_id": acc["leader_chara_dress_id"],
            },
            "coin_info": {
                "coin": min(2_000_000_000, max(0, int(acc["coin"]))),
                "fcoin": min(2_000_000_000, max(0, int(acc["fcoin"]))),
            },
            "trained_chara": trained,
            "trained_chara_favorite_array": [],
            "trained_chara_extend_save_num": 0,
            "chara_list": [
                {
                    "chara_id": cid,
                    "training_num": 0,
                    "love_point": 0,
                    "love_point_pool": 0,
                    "fan": 0,
                    "create_time": acc["created_at"],
                }
                for cid in chara_ids
            ],
            "card_list": cards,
            "support_card_list": supports,
            "support_card_deck_array": decks_svc.list_decks(db_path, viewer_id),
            "last_select_support_card_deck_id": 1,
            "item_list": items,
            "piece_list": pieces_svc.listing(conn, viewer_id),
            "cloth_list": [{"cloth_id": i} for i in sorted(set(dress_ids) | {acc["leader_chara_dress_id"]})],
            "card_dress_array": [],
            "music_list": [{"music_id": i, "acquisition_time": acc["created_at"]} for i in (master.music_ids() if master is not None else [])],
            "res_version": res_version,
            "tp_info": {"current_tp": acc["tp"], "max_tp": 100, "max_recovery_time": 0},
            "rp_info": {"current_rp": acc["rp"], "max_rp": 5, "max_recovery_time": 0},
            "gacha_banner_info": [{"id": active_banner_id}] if active_banner_id > 0 else [],
            "gacha_campaign_info_array": [],
            "gacha_group_info_array": [],
            "user_last_checked_time_list": [],
            "menu_badge_info": {
                "present_num": 0,
                "mission_num": 0,
                "view_limited_mission_num": 0,
                "legend_mission_num": 0,
                "champions_mission_array": [],
                "training_challenge_mission_num": 0,
                "challenge_match_mission_num": 0,
                "team_building_mission_num": 0,
                "collect_raid_mission_flag": 0,
                "new_gacha_flag": 0,
                "can_receive_tap_reward": 0,
            },
            "payment_purchased_times_list": [],
            "user_birth": "",
            "recheck_dmm_jewel": "",
            "main_story_data_list": [],
            "character_story_data_list": [],
            "circle_data": None,
            "single_mode_chara_light": None,
            "home_position_info": _home_positions(acc, cards),
            "is_linkage": 0,
            "season_pack_info": None,
            "event_data_array": [],
            "comeback_campaign_info": None,
            "chara_profile_array": [],
            "login_bonus_list": [],
            "team_data_array": [],
            "directory_card_num": len(cards),
            "add_friend_point": 0,
            "support_user_num": 0,
            "team_stadium_user": None,
            "daily_race_playing_info": None,
            "legend_race_playing_info": None,
            "daily_legend_race_playing_info": None,
            "single_mode_scenario_id_array": (master.scenario_ids(int(time.time())) if master is not None else []) or [1],
            "single_mode_rental_succession_num": 0,
            "single_mode_succession_free_rental_time": 0,
            "single_mode_difficulty_info_array": [],
            "honor_info": None,
            "login_trophy_info_array": [],
            "team_stadium_race_status": 0,
            "limited_shop_info": None,
            "release_item_flag": 0,
            "home_story_data_array": [],
            "short_episode_data_array": [],
            "home_poster_data_array": [],
            "home_banner_data_array": [],
            "ranking": None,
            "border_line": None,
            "tutorial_guide_data_array": [],
            "last_information_update_time": "",
            "champions_info": None,
            "release_card_array": [],
            "unread_announce_id_array": [],
            "released_episode_data_array": [],
            "stadium_race_chara_id_array": [],
            "extra_story_data_list": None,
            "story_event_id": active_event_id,
            "story_event_first_flag": False,
            "story_event_mission_list": [],
            "story_event_roulette_coin_num": 0,
            "notice_data": None,
            "transfer_event_info": None,
            "transfer_rotation_info": None,
            "added_gacha_stock_info": None,
            "practice_partner_chara_array": [],
            "practice_partner_owner_info_array": [],
            "practice_race_state": 0,
            "jukebox_info": None,
            "jukebox_request_history": None,
            "training_challenge_user_info": None,
            "training_challenge_exam_infos": [],
            "valentine_campaign_received_array": None,
            "valentine_campaign_special_received_array": None,
            "challenge_match_load_info": None,
            "talk_gallery_list": [],
            "team_building_load_info": None,
            "story_favorite_array": [],
            "team_rank_reward_info_array": [],
            "before_team_rank": 0,
            "after_team_rank": 0,
            "campaign_walking_load_info": None,
            "payment_maintenance_flag": False,
            "collect_raid_login_info": None,
            "raffle_campaign_response_data": None,
            "single_mode_love_point_up_campaign_response_data": None,
            "user_campaign_info_array": [],
            "map_event_load_info": None,
            "factor_research_load_info": None,
            "heroes_load_info": None,
            "available_banner_id_array": [],
            "new_plushie_exists": False,
            "factor_relottery_info_array": [],
            "option_info_array": [],
            "product_open_info_array": [],
            "ultimate_race_load_info": None,
            "lock_gacha_id_array": [],
            "gacha_limit_state_array": [],
            "user_subscription_info": None,
            "user_subscription_info_array": [],
            "subscription_item_array": [],
            "viewed_latest_op_version": 0,
            "training_report_info": None,
            "factor_premium_pass_info": None,
            "factor_order_pass_info": None,
            "factor_premium_pass_purchase_info_array": [],
            "factor_order_pass_purchase_info_array": [],
            "notify_product_info": None,
            "jobs_load_info": None,
            "term_limit_campaign_array": [],
            "notify_expiration_load_info": None,
            "race_fit_assistance": None,
            "selected_race_fit_assistance_info": None,
            "recommended_scenario_support_card_array": [],
            "cygames_id_apply_product_flag": False,
            "cygames_id_serial_code_reward_info_array": [],
            "recheck_steam_product_master_id": 0,
            "recheck_steam_order_id": "",
            "succession_deck_using_trained_chara_id_array": [],
            "schedule_book_load_info": None,
            "is_received_daily_walking_ticket": False,
            "const_walking_login_time": "",
            "generate_succession_chara": [],
            "generate_succession_chara_extend_save_num": 0,
            "generate_succession_chara_manage_data": None,
            "generate_succession_deck_using_trained_chara_id_array": [],
            "generate_succession_exec_using_trained_chara_id_array": [],
            "is_campaign_draw_enable_continuous_daily": 0,
            "idle_single_mode_load_info": None,
            "trainer_skill_info": None,
            "trainer_skill_notify_last_check_time": 0,
            "new_trainer_skill_last_check_time": 0,
            "has_refund_trainer_pt": False,
            "umaplan_cumulative_purchase_bonus_info": None,
        }
        snap.update(_REQUIRED_OBJECTS)
        # Default on (UMAPS_STUB_NULLS=0 disables): turns every remaining null object field into {} (all are class-typed per dump.cs).
        if os.getenv("UMAPS_STUB_NULLS", "1") != "0":
            snap = {k: ({} if v is None else v) for k, v in snap.items()}
        return snap


def list_accounts(db_path: Path) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT viewer_id, udid, name, coin, fcoin, fan, tp, rp, created_at FROM accounts ORDER BY viewer_id"
        ).fetchall()
        return [dict(r) for r in rows]


def update_player_currency(
    db_path: Path,
    viewer_id: int,
    coin: int | None = None,
    fcoin: int | None = None,
    tp: int | None = None,
    actor: str = "admin",
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        acc = conn.execute(
            "SELECT * FROM accounts WHERE viewer_id = ?",
            (viewer_id,),
        ).fetchone()
        if acc is None:
            raise KeyError(f"Account not found: {viewer_id}")
        new_coin = acc["coin"] if coin is None else min(2_000_000_000, max(0, int(coin)))
        new_fcoin = acc["fcoin"] if fcoin is None else min(2_000_000_000, max(0, int(fcoin)))
        new_tp = acc["tp"] if tp is None else min(9999, max(0, int(tp)))
        conn.execute(
            "UPDATE accounts SET coin = ?, fcoin = ?, tp = ?, updated_at = ? WHERE viewer_id = ?",
            (new_coin, new_fcoin, new_tp, now, viewer_id),
        )
        conn.execute(
            """
            INSERT INTO config_audit_log (actor, action, target_key, old_value, new_value, created_at)
            VALUES (?, 'update_currency', ?, ?, ?, ?)
            """,
            (
                actor,
                f"account:{viewer_id}",
                f"coin={acc['coin']},fcoin={acc['fcoin']},tp={acc['tp']}",
                f"coin={new_coin},fcoin={new_fcoin},tp={new_tp}",
                now,
            ),
        )
        return {"viewer_id": viewer_id, "coin": new_coin, "fcoin": new_fcoin, "tp": new_tp}


def grant_card(
    db_path: Path,
    viewer_id: int,
    card_id: int,
    rarity: int = 3,
    actor: str = "admin",
) -> None:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        # Trainee card ids are 6 digits (100101); support card ids are 5 digits (30013).
        # A support id in user_cards makes the client hang on the loading screen.
        if card_id < 100000:
            conn.execute(
                "INSERT OR IGNORE INTO user_support_cards (viewer_id, support_card_id, possess_time) VALUES (?, ?, ?)",
                (viewer_id, card_id, now),
            )
        else:
            conn.execute(
                """
                INSERT OR REPLACE INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (viewer_id, card_id, rarity, now),
            )
        conn.execute(
            """
            INSERT INTO config_audit_log (actor, action, target_key, old_value, new_value, created_at)
            VALUES (?, 'grant_card', ?, NULL, ?, ?)
            """,
            (actor, f"account:{viewer_id}", f"card_id={card_id},rarity={rarity}", now),
        )
