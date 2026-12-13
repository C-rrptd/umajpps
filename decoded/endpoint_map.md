# umajpps endpoint map (JP, decoded from dump.cs)

303 endpoints: 154 wired, 149 stub (schema-default reply). 16 had no class match: card/get_release_card_array, daily_legend_race_skip/race_skip, daily_race_skip/race_skip, friend/index, gacha/index, honor/index, load/index, mission/index, note/index, race_fit_assistance/users_with_recommended_support_card, read_info/index, room_match/get_preset_array, succession_deck/get_succession_deck_last_used, trial_chara/trial_chara_load, user/change_practice_partner, user/get_trophy_info.

Full nested request/reply trees: endpoint_map.json.

| endpoint | status | request fields | reply top-level fields |
|---|---|---|---|
| card/get_release_card_array | wired | - | - |
| card/rarity_upgrade | wired | card_id, new_rarity, now_rarity | card_data, piece_data |
| card/sell_piece | stub | sell_piece_data_array | reward_summary_info, piece_data |
| card/skill_upgrade | wired | card_id, skill_id, skill_level, new_skill_level | card_data, item_data_array |
| card/talent_strengthen | wired | card_id, talent_level, new_talent_level | card_data, item_data_array |
| champions/all_race_exec | stub | - | state |
| champions/entry | stub | entry_type, client_coin_num, dialog_open_time | entry_times, free_entry_times, coin_info, item_info_array, state |
| champions/final_lobby | stub | - | race_result_array, own_chara_result_array |
| champions/final_race_end | stub | - | state, total_entry_num |
| champions/final_race_start | stub | - | room_info, room_user_array, race_horse_data_array, trained_chara_array, state, played_live_flag |
| champions/final_round_end | stub | is_present | reward_array, reward_summary_info, state |
| champions/index | stub | - | champions_info, race_result_array, entry_chara_array, last_entry_chara_array, champions_mission_array, reward_array, reward_summary_info, first_check_round_flag, last_checked_time, news_rank_count_info_array, item_info_array |
| champions/lobby | stub | - | race_result_array |
| champions/paddock_index | stub | race_num | news_title_id |
| champions/poll | stub | room_id_array | room_user_array, state |
| champions/race_end | stub | - | next_tier, state |
| champions/race_entry | stub | - | room_info_array, room_user_array, state |
| champions/race_start | stub | - | room_info, room_user_array, race_horse_data_array, trained_chara_array |
| champions/round_end | stub | is_present | reward_array, reward_summary_info, state |
| champions/select_league | stub | league_type | state, league_type, reward_array, reward_summary_info |
| champions/set_entry_chara | stub | entry_chara_array | state |
| champions_stamp/poll | stub | race_num, term_id | stamp_array |
| character_story/first_clear | stub | episode_id | character_story_data, reward_array, reward_summary_info, release_item_flag |
| circle/detail | wired | circle_id, no_join_user | circle_info, circle_user_array, user_friend_array, circle_request_array, circle_scout_array, circle_ranking_this_month, circle_ranking_last_month, is_calculate, summary_user_info_array |
| circle/room_enter | wired | - | circle_info, circle_user_array, summary_user_info_array, change_leader, is_scout_able, is_show_ranking_result, circle_chat_message_array, circle_item_request_array, circle_item_donate_array, daily_donated_count, circle_ranking_this_month, circle_ranking_last_month, is_calculate, room_match_info_array, room_info_array, room_user_array, circle_post_partner_array, daily_post_partner_count, chat_polling_interval |
| circle_chat/polling | stub | - | circle_chat_message_array, circle_chat_user_array, circle_item_request_array, circle_item_donate_array, room_match_info_array, circle_post_partner_array, chat_polling_interval |
| circle_chat/post_partner | stub | trained_chara_id, comment | circle_chat_message_array, circle_chat_user_array, circle_item_request_array, circle_item_donate_array, room_match_info_array, circle_post_partner_array, chat_polling_interval |
| circle_chat/send_item_request | stub | item_id | circle_chat_message_array, circle_chat_user_array, circle_item_request_array, circle_item_donate_array, room_match_info_array, circle_post_partner_array, chat_polling_interval, item_request_end_time |
| circle_item_request/donate_multiple | stub | request_id_array, client_item_data_array | circle_item_donate_array, daily_donated_count, reward_summary_info, current_item_data_array |
| circle_item_request/get_request_data | stub | - | circle_item_request_array, circle_item_donate_array |
| circle_item_request/receive | stub | - | circle_item_donate_array, circle_user_array, reward_summary_info |
| collect_raid/get_event_info | stub | - | event_status, all_gained_collect_item_num |
| collect_raid/index | stub | - | collect_item_info, checked_all_reward_id_array, gained_individual_reward_id_array, watchable_episodes, event_status, raid_polling_interval, first_access_flag, is_first_time_watching_result, mission_flag, unique_add_collect_item_flag, all_reward_warning_flag, user_chara_dress_info, collect_raid_id, collect_raid_team_event_info |
| collect_raid/polling | stub | - | all_gained_collect_item_num, raid_polling_interval, watchable_episodes |
| collect_raid/receive_individual_reward | stub | individual_reward_id_array | reward_array, reward_summary_info |
| collect_raid/story_clear | stub | episode_id | reward_array, reward_summary_info, add_music_array |
| const_walking/check_result | stub | - | result |
| const_walking/index | stub | - | chara_walking_act_array, resume_state, resume_chara_id, resume_location_id_array, resume_campaign_id_array, is_received_daily_ticket, const_walking_login_time |
| daily_legend_race/index | stub | - | daily_legend_race_record_array, update_item_array, last_start_info |
| daily_legend_race_skip/race_skip | stub | - | - |
| daily_race_skip/race_skip | stub | - | - |
| factor_research/factor_update | stub | trained_chara_id, before_factor_id, after_factor_id | trained_chara, factor_update_item_array |
| factor_research/index | stub | - | factor_research_event_id, factor_update_item_array, all_factor_update_item, white_factor_add_item, box_id, box_item_num, box_info_array, factor_research_gauge_info, factor_research_reward_info, factor_research_display_reward, special_event_type, factor_research_task_info, factor_research_all_completed_reward_flag |
| friend/follow | stub | friend_viewer_id | friend_data |
| friend/index | stub | - | - |
| friend/search | stub | friend_viewer_id | friend_info, user_info_summary, partner_chara_info_array, directory_chara_info, directory_card_array, support_card_data_array, trophy_num_info, release_num_info, team_stadium_user, follower_num, own_follow_num, enable_circle_scout, friend_trained_chara_favorite_array |
| friend/search_support_card | stub | support_card_id, exclude_viewer_id_array | summary_user_info_array, support_card_data_array |
| gacha/exec | wired | gacha_id, draw_type, draw_num, current_num, current_stock_num, item_id, draw_guarantee_card_id | gacha_result_list, bonus_item_array, coin_info, reward_summary_info, item_list, limit_item_info, gacha_select_pickup_stampsheet_result_data, continuous_daily_gacha_state, continuous_daily_gacha_count |
| gacha/get_history | stub | - | gacha_exec_history_array, gacha_reward_history_array |
| gacha/index | wired | - | - |
| gacha/limit_exchange_ticket | stub | gacha_id, gacha_item_exchange_id, current_num, is_force_exchange | reward_summary_info, limit_item_info |
| gacha/select_pickup | stub | select_pickup_info | select_pickup_info |
| gacha/select_stepup | stub | select_stepup_info | select_stepup_info |
| generate_succession/change_support_card_deck | stub | support_card_deck_array, training_roadmap_support_card_deck | support_card_deck_array, training_roadmap_support_card_deck |
| generate_succession/exec | stub | start_chara, use_ticket_num, is_valid_factor_premium_pass | generate_succession_temp_chara_array, factor_order_info, generate_succession_chara_manage_data, use_item_info_array, candidate_priority_factor_info_array, use_continue_item_num_disp |
| generate_succession/factor_select | stub | request_type, use_coin, factor_order_array | generate_succession_temp_chara_array, coin_info, user_item |
| generate_succession/finish | stub | get_temp_chara_position_array | generate_succession_chara_array, reward_summary_info |
| generate_succession/index | stub | - | friend_support_card_data, succession_trained_chara_data, rental_support_card_info, subscription_is_valid, upgradable_succession_skill_id_array, succession_deck, scenario_factor_info_array, preset_array, reserved_race_array, support_card_deck_array, training_roadmap_support_card_deck, last_start_chara, exec_status, exec_info, continue_setting, training_roadmap_selected_info, friend_trained_chara_favorite_array |
| generate_succession/priority_factor | stub | start_chara | candidate_priority_factor_info_array |
| heroes/final_check_race | stub | group_id, race_num | reward_summary_info, next_play_info |
| heroes/final_get_race_list | stub | - | race_info_array_1, race_info_array_2 |
| heroes/final_get_race_replay | stub | next_play_info | race_result_info, first_access_race_tips_flag |
| heroes/final_get_umaine | stub | - | race_info_array_1, race_info_array_2, received_reward_group_array, first_access_umaine_tips_flag |
| heroes/final_set_umaine | stub | group_id, race_num, setting_array | reward_summary_info, received_reward_group_array |
| heroes/index | stub | - | heroes_id, own_team_info, own_chara_result_array, stage, stage_step, item_info_array, stage1_resume_state, stage1_resume_round_num, honor_chara_id, first_access_flags, first_access_stage_step_flag, first_access_final_stage1_result_flag, first_access_final_stage1_ranking_flag, first_access_final_get_honor_flag, first_access_final_get_nickname_flag, hero_gauge, hero_skill_id, option_deny_final_stage_flag, final_info, upper_rank_honor_data, ranking, perfect_league_score |
| heroes/stage1_check_round | stub | stage1_resume_round_num | Gallop.HeroesStage1CheckRoundResponse.CommonResponse |
| heroes/stage1_edit_team | stub | entry_chara_array, auto_edit_flag | team_edit_reward_array, reward_summary_info |
| heroes/stage1_finish_set | stub | - | stage1_finish_set |
| heroes/stage1_get_opponent_teams | stub | - | get_opponent_team_info |
| heroes/stage1_grand_result | stub | - | stage1_grand_result, stage1_finish_set |
| heroes/stage1_honor_select_chara | stub | chara_id | stage1_resume_state |
| heroes/stage1_honor_select_chara_list | stub | - | selectable_chara_list, unselectable_chara_list, select_honor_chara_id |
| heroes/stage1_start_set | stub | item_id_array | start_set_info |
| honor/index | stub | - | - |
| idle_single_mode/end | stub | - | progress_log_info, end_info, training_roadmap_selected_info |
| idle_single_mode/pre_start | stub | scenario_id | reserved_race_info, last_idle_single_mode_start_info |
| idle_single_mode/start | stub | single_mode_start_request_common, start_info | progress_info, tp_info, user_item_array, mission_list, story_event_mission_list, story_event_chara_bonus_list, add_trained_chara_array, training_roadmap_selected_info |
| item/check_aniv_shop | stub | - | last_checked_time |
| item/exchange | stub | exchange_id, count, current_num, get_list_time | reward_summary_info, coin_info, use_item_info |
| item/exchangeAddFrame | stub | exchange_id, count, current_num, get_list_time | updated_user_info, use_item_info, limited_shop_info |
| item/exchange_multi | stub | exchange_item_info_array, use_item_info_array, get_list_time | reward_summary_info, coin_info, use_item_info_array |
| item/exchange_multi_resource | stub | exchange_item_info_array, use_item_info_array, get_list_time | reward_summary_info, use_item_info_array |
| item/show_exchange | stub | is_not_update | limit_list, disabled_id_array, release_id_array, limited_shop_info, limited_goods_info_array, new_aniv_shop_flag, check_aniv_shop_time_latest, start_dash_exchange_array |
| item/use_recovery_item | wired | item_id, client_own_num, item_num | rp_info, tp_info |
| jobs/check_complete | stub | tp_info, jobs_reduce_tp_array, jobs_use_item_info | tp_info, jobs_result_info_array, jobs_result_limit_info, jobs_going_info_array, story_event_info, factor_research_gauge_info, training_challenge_result, jobs_limited_info_array |
| jobs/index | stub | - | jobs_going_info_array, jobs_limited_info_array, jobs_job_log_array, jobs_limited_top_new, schedule_book_setting |
| jobs/start | stub | jobs_restart_flag, jobs_start_job_info_array | jobs_going_info_array, schedule_book_setting |
| jukebox/draw_random_request | stub | - | request_history, next_random_request_time, add_music_array |
| jukebox/index | stub | - | request_history, like_count, summary_user_info, is_liked |
| jukebox/play_user_request | stub | music_id, music_size | request_id |
| legend_race/index | stub | - | legend_race_record_array, purchase_num, update_item_array, legend_race_mission_num |
| legend_race/race_entry | stub | legend_race_id, trained_chara_id | race_horse_data_array, season, weather, ground_condition, random_seed, race_instance_id, state, trained_chara_id |
| legend_race/race_start | stub | running_style, is_short | race_scenario, state, running_style |
| legend_race/reflect_item_effect | stub | item_id_array | weather, ground_condition, race_horse_data_array, item_info_array, state |
| legend_race/replay_check | stub | race_result_array | rank, first_clear_reward_array, drop_reward_array, victory_reward_array, reward_summary_info, state, add_trophy_info, trophy_reward_info, limited_shop_info, campaign_reward_array |
| load/index | wired | - | - |
| mission/index | wired | - | - |
| mission/receive | stub | mission_id_array | reward_summary_info, updated_mission_array |
| note/get_directory_card | stub | card_id | directory_card_array |
| note/get_new_chara_data | stub | chara_id | voice_data_array, dress_id, mini_dress_id, dress_color_id, mini_dress_color_id, chara_walking_act_array, valentine_special_data_array, update_user_chara_array, new_chara_profile_array |
| note/index | stub | - | - |
| note/trainer_note | stub | - | update_user_chara_array, new_chara_profile_array |
| payment/finish | stub | payment | first_time, purchased_times_data, purchase_id, before_paid_coin, before_free_coin, after_paid_coin, after_free_coin, season_pack_info, training_report_info, factor_premium_pass_info, factor_order_pass_info, factor_premium_pass_purchase_info_array, factor_order_pass_purchase_info_array, item_pack_id |
| payment/item_list | stub | - | data, season_pack_info, last_checked_time, start_dash_exchange_array, factor_premium_pass_info, factor_order_pass_info, factor_premium_pass_purchase_info_array, factor_order_pass_purchase_info_array |
| plushie/collection | stub | - | collected_plushies, last_checked_time |
| plushie/finish_claw_crane | stub | plushies | result_state, is_new_plushie_contained |
| practice_race/get_follow_user_data | stub | - | follow_user_chara_array, practice_partner_owner_info_array |
| practice_race/get_preset_array | stub | - | preset_info_array, is_expired_trial_character |
| practice_race/get_recommend_race_condition_list | stub | - | race_condition_preset_info |
| practice_race/get_saved_race_list | stub | - | saved_race_array |
| practice_race/index | stub | - | state, practice_race_id |
| practice_race/race_end | stub | is_save, overwrite_race_id | state |
| practice_race/race_start | stub | race_instance_id, season, weather, ground_condition, race_time, motivation, entry_num, race_condition_preset_id, entry_chara_array | trained_chara_array, race_result_info, entry_info_array, practice_race_id, state, practice_partner_owner_info_array |
| pre_single_mode/friend_support_card_reload | wired | exclude_viewer_id_array | summary_user_info_array, support_card_data_array |
| pre_single_mode/get_succession_trained_chara | wired | is_get_friend_info | succession_trained_chara_data, friend_load_info |
| pre_single_mode/index | wired | is_get_succession_all, saved_succession_trained_chara_array | friend_support_card_data, succession_trained_chara_data, race_add_reward_info, event_succession_trained_chara_data, training_challenge_pre_single_mode_info, scenario_record_highest_score_array, training_roadmap_support_card_deck, rental_support_card_info, subscription_is_valid, upgradable_succession_skill_id_array, succession_deck, succession_deck_last_used, succession_deck_last_used_exist_card_id_array, friend_trained_chara_favorite_array, training_roadmap_selected_info, is_part_successions, default_running_style_array |
| present/history | stub | category_filter_type, offset, limit, is_asc | present_array |
| present/index | wired | time_filter_type, category_filter_type, offset, limit, is_asc | present_array, no_receive_present_num |
| present/receive_all | stub | time_filter_type, category_filter_type, is_asc, current_rest_present_num | reward_summary_info, receive_present_num, rest_present_num, no_receive_support_card_count, no_receive_item_flg |
| race_fit_assistance/users_with_recommended_support_card | stub | - | - |
| read_info/announce | stub | add_announce_data_array | announce_data_array |
| read_info/index | wired | - | - |
| room_match/change_allow_display | stub | room_id, is_allow_display | room_info |
| room_match/create_room | stub | race_instance_id, room_name, message, entry_num, start_time_type, is_allow_watching, private_entry_type, private_entry_num, season, weather, ground_condition, race_time, motivation, restriction, restriction_type, entry_chara_array, exec_time, restrict_chara_info_array, is_allow_display_flag, max_user_num, specified_entry_num, set_easy_option_type, is_allow_trial_character, trained_chara_restriction_upper, trained_chara_restriction_lower, sp_rule_data_id, recommend_condition_id, is_disable_recommend_npc | room_info, room_user_detail_array, polling_interval |
| room_match/get_entry_room_list | stub | - | room_info_array, room_user_array |
| room_match/get_my_race_condition_list | stub | - | race_condition_preset_info |
| room_match/get_preset_array | stub | - | - |
| room_match/get_recommend_race_condition_list | stub | - | race_condition_preset_info |
| room_match/get_saved_race_result_list | stub | - | race_result_array, room_user_array |
| room_match/index | stub | - | join_watch_room_num |
| room_match/polling | stub | room_id | room_info, room_user_detail_array, polling_interval |
| room_match/room_list | stub | - | room_info_array, room_user_array, join_watch_room_num |
| schedule_book/index | stub | - | daily_race_info, daily_legend_race_info, team_stadium_info, jobs_info, schedule_book_setting, const_walking_info |
| single_mode_breeders/bc_race_entry | wired | current_turn | chara_info, home_info, unchecked_event_array, race_start_info, breeders_data_set |
| single_mode_breeders/change_short_cut | wired | single_mode_change_short_cut_request_common | chara_info, unchecked_event_array, breeders_data_set |
| single_mode_breeders/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, select_index, select_index_info_array, breeders_data_set |
| single_mode_breeders/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, breeders_data_set |
| single_mode_breeders/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_breeders/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_breeders/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_breeders/finish_team_union_event | wired | current_turn | chara_info, home_info, unchecked_event_array, breeders_data_set |
| single_mode_breeders/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, breeders_data_set |
| single_mode_breeders/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_breeders/member_bc_race | wired | current_turn | chara_info, home_info, breeders_data_set |
| single_mode_breeders/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, breeders_data_set |
| single_mode_breeders/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, breeders_data_set |
| single_mode_breeders/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, breeders_data_set |
| single_mode_breeders/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario, breeders_data_set |
| single_mode_breeders/select_bc_race | wired | current_turn, program_id | chara_info, home_info, unchecked_event_array, breeders_data_set |
| single_mode_breeders/start | wired | single_mode_start_request_common | single_mode_start_common, breeders_data_set, breeders_data_set_start |
| single_mode_breeders/team_meeting | wired | current_turn, enhance_group_level_array | chara_info, home_info, race_condition_array, unchecked_event_array, breeders_data_set, breeders_data_set_team_meeting |
| single_mode_breeders/team_review | wired | current_turn | chara_info, home_info, unchecked_event_array, breeders_data_set, breeders_data_set_team_review |
| single_mode_breeders/team_sp_training | wired | current_turn | chara_info, home_info, active_effect_ids, breeders_data_set |
| single_mode_mecha/change_short_cut | wired | single_mode_change_short_cut_request_common | chara_info, unchecked_event_array, mecha_data_set |
| single_mode_mecha/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, select_index, select_index_info_array, mecha_data_set |
| single_mode_mecha/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, mecha_data_set |
| single_mode_mecha/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_mecha/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_mecha/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_mecha/finish_claw_crane | wired | single_mode_finish_claw_crane_request_common | chara_info, unchecked_event_array, result_state, is_new_plushie_contained, mecha_data_set |
| single_mode_mecha/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, mecha_data_set |
| single_mode_mecha/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_mecha/load | wired | - | single_mode_load_common, mecha_data_set |
| single_mode_mecha/mecha_live | wired | current_turn | chara_info, home_info, unchecked_event_array, mecha_data_set, live_reward |
| single_mode_mecha/overdrive | wired | current_turn | mecha_data_set, chara_info, home_info, not_up_parameter_info |
| single_mode_mecha/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, mecha_data_set |
| single_mode_mecha/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, mecha_data_set |
| single_mode_mecha/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, mecha_data_set |
| single_mode_mecha/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario, mecha_data_set |
| single_mode_mecha/start | wired | single_mode_start_request_common | single_mode_start_common, mecha_data_set |
| single_mode_mecha/tuning | wired | current_turn, board_info_array | unchecked_event_array, mecha_data_set, chara_info, home_info |
| single_mode_mecha/upgrade_race | wired | current_turn | unchecked_event_array, chara_info, mecha_data_set, home_info |
| single_mode_onsen/assistant_exec | wired | current_turn, exec_auto_play_plan_id | chara_info, not_up_parameter_info, race_condition_array, home_info, unchecked_event_array, onsen_data_set |
| single_mode_onsen/bathing | wired | current_turn, exec_auto_play_plan_id | onsen_data_set, chara_info, home_info, not_up_parameter_info |
| single_mode_onsen/check_dug_result | wired | current_turn | unchecked_event_array, chara_info, onsen_data_set, home_info |
| single_mode_onsen/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, select_index, select_index_info_array, onsen_data_set |
| single_mode_onsen/continue | wired | single_mode_continue_request_common | chara_info, home_info, race_start_info, unchecked_event_array, user_item, onsen_data_set |
| single_mode_onsen/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, onsen_data_set |
| single_mode_onsen/factor_lottery | wired | single_mode_factor_lottery_request_common | single_mode_factor_lottery_common |
| single_mode_onsen/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_onsen/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_onsen/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_onsen/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, onsen_data_set |
| single_mode_onsen/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_onsen/load | wired | - | single_mode_load_common, onsen_data_set |
| single_mode_onsen/multi_race_reserve | wired | single_mode_multi_race_reserve_request_common | reserved_race_info |
| single_mode_onsen/onsen_live | wired | current_turn | chara_info, home_info, unchecked_event_array, onsen_data_set, live_reward |
| single_mode_onsen/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, onsen_data_set |
| single_mode_onsen/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, onsen_data_set |
| single_mode_onsen/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, onsen_data_set |
| single_mode_onsen/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario, onsen_data_set |
| single_mode_onsen/select_dig_onsen | wired | onsen_id, item_id, current_turn | onsen_data_set, unchecked_event_array, chara_info, home_info, race_condition_array |
| single_mode_onsen/start | wired | single_mode_start_request_common | single_mode_start_common, onsen_data_set |
| single_mode_pioneer/change_short_cut | wired | single_mode_change_short_cut_request_common | chara_info, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, pioneer_data_set, select_index, select_index_info_array |
| single_mode_pioneer/check_point | wired | current_turn | chara_info, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/continue | wired | single_mode_continue_request_common | chara_info, home_info, race_start_info, unchecked_event_array, user_item, pioneer_data_set |
| single_mode_pioneer/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_pioneer/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_pioneer/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_pioneer/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, pioneer_data_set |
| single_mode_pioneer/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_pioneer/load | wired | - | single_mode_load_common, pioneer_data_set, auto_planning_info |
| single_mode_pioneer/pioneer_complete | wired | current_turn | chara_info, unchecked_event_array, pioneer_data_set, check_point_facility_info_array |
| single_mode_pioneer/pioneer_live | wired | current_turn | chara_info, home_info, unchecked_event_array, pioneer_data_set, live_reward |
| single_mode_pioneer/planning | wired | planning_info_array, current_turn | chara_info, home_info, race_condition_array, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, pioneer_data_set |
| single_mode_pioneer/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, pioneer_data_set |
| single_mode_pioneer/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario |
| single_mode_pioneer/shima_training_exec | wired | current_turn, exec_auto_play_plan_id | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, race_condition_array, home_info, unchecked_event_array, result_bonus_params_inc_dec_info_array, command_result, pioneer_data_set, gain_partner_support_effect_array |
| single_mode_pioneer/start | wired | single_mode_start_request_common | single_mode_start_common, pioneer_data_set, auto_planning_info |
| single_mode_ramen/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, select_index, select_index_info_array, ramen_data_set, ramen_data_set_check_event |
| single_mode_ramen/check_point | wired | current_turn, twinkle_text_id_array | chara_info, unchecked_event_array, ramen_data_set, check_point_info_array, check_point_pt |
| single_mode_ramen/continue | wired | single_mode_continue_request_common | chara_info, home_info, race_start_info, unchecked_event_array, user_item, ramen_data_set |
| single_mode_ramen/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, ramen_data_set |
| single_mode_ramen/factor_lottery | wired | single_mode_factor_lottery_request_common | single_mode_factor_lottery_common |
| single_mode_ramen/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_ramen/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_ramen/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_ramen/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, ramen_data_set |
| single_mode_ramen/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_ramen/load | wired | - | single_mode_load_common, ramen_data_set, ramen_data_set_load |
| single_mode_ramen/multi_race_reserve | wired | single_mode_multi_race_reserve_request_common | reserved_race_info |
| single_mode_ramen/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, ramen_data_set |
| single_mode_ramen/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, ramen_data_set |
| single_mode_ramen/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, ramen_data_set |
| single_mode_ramen/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario, ramen_data_set |
| single_mode_ramen/ramen_live | wired | current_turn | chara_info, home_info, unchecked_event_array, ramen_data_set, live_reward |
| single_mode_ramen/region_select_check | wired | current_turn, region_id_array | reduce_base_turn_info_array |
| single_mode_ramen/select_region | wired | current_turn, region_id_array | chara_info, home_info, race_condition_array, unchecked_event_array, ramen_data_set, reduce_base_turn_info_array, expected_check_point_pt |
| single_mode_ramen/start | wired | single_mode_start_request_common | single_mode_start_common, ramen_data_set, ramen_data_set_start |
| single_mode_ramen/tasting | wired | current_turn, used_feeling_array | chara_info, home_info, not_up_parameter_info, ramen_data_set, last_tasting_info, check_point_pt, expected_check_point_pt |
| single_mode_ramen/uraf_effect_apply | wired | current_turn | ramen_data_set, chara_info, home_info, not_up_parameter_info |
| single_mode_venus/change_short_cut | wired | single_mode_change_short_cut_request_common | chara_info, unchecked_event_array, venus_data_set |
| single_mode_venus/check_event | wired | single_mode_check_event_request_common | chara_info, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, unchecked_event_array, event_effected_factor_array, race_condition_array, race_start_info, race_running_style, venus_data_set, select_index, select_index_info_array |
| single_mode_venus/continue | wired | single_mode_continue_request_common | chara_info, home_info, race_start_info, unchecked_event_array, user_item, venus_data_set |
| single_mode_venus/exec_command | wired | single_mode_exec_command_request_common | chara_info, race_condition_array, gain_parameter_info, not_up_parameter_info, not_down_parameter_info, gain_partner_support_effect_array, home_info, command_result, unchecked_event_array, venus_data_set |
| single_mode_venus/factor_order_load | wired | - | single_mode_factor_order_load_common |
| single_mode_venus/factor_select | wired | single_mode_factor_select_request_common | single_mode_factor_select_common, single_mode_factor_order_common |
| single_mode_venus/finish | wired | single_mode_finish_request_common | single_mode_finish_common |
| single_mode_venus/gain_skills | wired | single_mode_gain_skills_request_common | chara_info, home_info, venus_data_set |
| single_mode_venus/get_choice_reward | wired | event_id | choice_reward_array |
| single_mode_venus/load | wired | - | single_mode_load_common, venus_data_set |
| single_mode_venus/race_end | wired | single_mode_race_end_request_common | race_reward_info, chara_info, home_info, live_reward, race_history, win_saddle_id_array, race_condition_array, add_trophy_info, trophy_reward_info, reward_summary_info, race_add_reward_info, venus_data_set |
| single_mode_venus/race_entry | wired | single_mode_race_entry_request_common | chara_info, home_info, race_start_info, unchecked_event_array, venus_data_set |
| single_mode_venus/race_out | wired | single_mode_race_out_request_common | chara_info, home_info, unchecked_event_array, venus_data_set |
| single_mode_venus/race_start | wired | single_mode_race_start_request_common | race_start_info, race_scenario |
| single_mode_venus/select_succession | wired | select_succession_request_common | Gallop.SingleModeVenusSelectSuccessionResponse.CommonResponse |
| single_mode_venus/spirit_use | wired | current_turn | chara_info, home_info, venus_data_set |
| single_mode_venus/start | wired | single_mode_start_request_common | single_mode_start_common, venus_data_set |
| single_mode_venus/venus_race_end | wired | current_turn | chara_info, reward_summary_info, race_add_reward_info, venus_data_set, add_trophy_info, trophy_reward_info, win_saddle_id_array, race_history |
| single_mode_venus/venus_race_entry | wired | current_turn | chara_info, venus_data_set |
| single_mode_venus/venus_race_out | wired | current_turn | unchecked_event_array, chara_info, venus_data_set |
| single_mode_venus/venus_race_start | wired | is_short, current_turn | chara_info, venus_data_set |
| skill_set/index | stub | - | skill_set_info, training_roadmap_selected_info |
| story_event/index | stub | - | event_id, event_user_info, mission_list, story_data_list, new_story_id_list, first_access_flag |
| story_event/receive_mission | stub | mission_id_array | reward_summary_info, updated_mission_array, add_event_point, add_roulette_coin_num, new_story_id_list, get_all_point_reward |
| story_event/roulette | stub | - | event_user_info, user_roulette_order_list, roulette_reward_list, bingo_info, first_access_flag, roulette_exec_count |
| story_event/roulette_exec | stub | roulette_coin_num, continuous_setting | order_list, reward_summary_info, roulette_reward_list, new_bingo_line_array, bingo_reward_list, change_sheet_num, change_roulette_reward_list, roulette_exec_count, roulette_stop_type |
| story_event/story_clear | stub | episode_id | story_data, reward_array, reward_summary_info, new_story_id_list, add_music_array |
| succession_deck/get_succession_deck_last_used | stub | - | - |
| support_card/get_extend_master_info | wired | - | event_skill_info_array, skill_filter_info_array |
| support_card/limit_break_item | wired | support_card_id, limit_break_item_id, limit_break_count | support_card_data, item_data_array |
| support_card/sell | wired | sell_support_card_info_array | reward_summary_info, reward_info_array |
| support_card_deck/change_party | wired | support_card_deck_array, rental_deck_info, training_roadmap_support_card_deck | support_card_deck_array, rental_deck_info, training_roadmap_support_card_deck |
| support_card_deck/index | wired | - | rental_support_card_info, summary_user_info_array, support_card_data_array |
| team_stadium/all_race_end | stub | - | add_friend_point, add_fan_info_array, add_love_point, add_trainer_medal, update_user_chara_array, reward_summary_info, winning_reward_content_array, total_score_info, final_win_type, is_update_high_score, ranking_rank, mvp_chara_id, limited_shop_info, circle_point, new_chara_profile_array, ranking, border_line, campaign_id_array, campaign_walking_gauge_info, map_event_gauge_info, factor_research_gauge_info |
| team_stadium/decide_frame_order | stub | opponent_strength | frame_order_info_array, user_team_data_array_copy, user_trained_chara_array_copy, opponent_info_copy, opponent_chara_info_array_latest_copy, winning_reward_guarantee_status |
| team_stadium/index | stub | - | team_stadium_id, team_stadium_user, ranking, border_line, team_class_change_state, reward_info_array, race_status, term_state, term_limit_campaign_array |
| team_stadium/opponent_list | stub | - | opponent_info_array |
| team_stadium/start | stub | item_id_array | use_item_id_array, race_start_params_array, race_result_array, rp_info, item_info_array, is_include_unsupported_race, winning_reward_info_array, winning_reward_guarantee_status, last_checked_round, support_card_bonus, user_team_data_array_copy, user_trained_chara_array_copy, opponent_info_copy, opponent_chara_info_array_latest_copy |
| team_stadium/team_edit | stub | team_data_array, team_evaluation_point | reward_info_array, before_rank, after_rank |
| tool/get_pre_download_resource_version | wired | - | resource_version |
| tool/pre_signup | wired | attestation_type | nonce, attest |
| tool/signup | wired | credential, error_code, error_message, attestation_type | auth_key |
| tool/start_session | wired | attestation_type | is_tutorial, resource_version, attest, nonce, terms_updated, auth_key |
| trained_chara/change_nickname | stub | trained_chara_id, nickname_id | trained_chara_info |
| trained_chara/extend_save_capacity | stub | add_count, client_coin_num | coin_info, trained_chara_extend_save_num |
| trained_chara/get_succession_history_array | stub | target_viewer_id, target_trained_chara_id | succession_history_array |
| trained_chara/load | wired | - | trained_chara_array, trained_chara_favorite_array, room_match_entry_chara_id_array, compare_source_array |
| trained_chara/remove | stub | trained_chara_id_array | update_trained_chara_id_array, remove_trained_chara_id_array, reward_summary_info, transfer_event_info, transfer_rotation_info |
| trainer_skill/index | stub | - | trainer_skill_info, last_activate_id_array, new_trainer_skill_last_check_time |
| training_report/index | stub | - | training_report_info, reward_info_array, reward_summary_info, season_change_flag, premium_pass_reward_confirm_dialog_flag |
| training_roadmap/get_share_info | stub | - | same_content_share_info_array, remaining_daily_share_count, has_shared_history |
| training_roadmap/import_share_for_tutorial | stub | share_id, target_identifier | character_array, succession_character_array |
| training_roadmap/load | stub | - | plan_array, character_array, succession_plan_array, succession_character_array, selected_character_identifier, compare_source_array, compare_friend_trained_chara_array, single_mode_reserved_race_array, generate_succession_reserved_race_array, generate_succession_support_card_deck_array, tutorial_info |
| training_roadmap/pre_import_share | stub | share_id | type, title, character, succession_character_array |
| transfer/rotation_detail | stub | transfer_detail_id | transfer_rotation_reward_info, room_match_entry_chara_id_array, compare_source_array |
| transfer/rotation_exec_multi | stub | transfer_detail_id, trained_chara_ids | reward_summary_info, transfer_event_info, transfer_rotation_info, update_trained_chara_id_array, remove_trained_chara_id_array |
| transfer/rotation_index | stub | load_flag | transfer_rotation_id, transfer_rotation_detail_array |
| trial_chara/trial_chara_load | stub | - | - |
| ultimate_race/index | stub | - | ultimate_race_record_array, ultimate_race_archive_record_array, ultimate_race_top_cutin_info_array |
| ultimate_race/race_entry | stub | ultimate_race_id, trained_chara_id | race_horse_data_array, season, weather, ground_condition, random_seed, state |
| ultimate_race/race_start | stub | running_style, is_short | race_scenario, state |
| ultimate_race/reflect_item_effect | stub | item_id_array | weather, ground_condition, race_horse_data_array, item_info_array, state |
| ultimate_race/replay_check | stub | - | first_clear_reward_array, reward_summary_info, state, all_clear_flag |
| user/change_favorite_character | wired | set_position_info | home_position_info |
| user/change_practice_partner | wired | - | - |
| user/change_support_card | wired | support_card_id_array | user_info |
| user/get_profile_info | wired | add_voice_data_array, add_home_story_data_array | voice_num, act_num, good_end_num, team_stadium_win_count, single_mode_play_count, rank_score, chara_event_num, support_event_num, scenario_event_num, home_event_num, main_story_num, chara_story_num, highest_rank_score |
| user/get_trophy_info | wired | - | - |