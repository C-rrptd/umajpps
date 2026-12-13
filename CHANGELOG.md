# Change notes

Merged from the old patch-zip notes (README.txt, FIX_NOTES.txt, CHANGES*.txt). Verbatim, no ordering by date: the zips were not dated.

## README

```
Extract into the repo root (the folder that contains server\ and client\), overwriting when asked.
Stop the server first. Built on commit 28e7073; commit or back up your own edits first.

Changed files:
  server\services\decks.py        NEW  10 support-card decks per account, persisted (support_card_decks table)
  server\jp_schema.py             NEW  completes every reply to the real JP shape (data\jp\response_schema.json)
  data\jp\response_schema.json    NEW  299 JP endpoint shapes captured from the live JP server (AGPL-3.0, from maplehugs/umamusume_apworld)
  server\db.py                    support_card_decks table
  server\main.py                  support_card_deck/index|change_party|change_name, single_mode/load, JP shape on every reply
  server\services\player.py       load/index serves the 10 decks (was [])
  server\services\training.py     real command ids (101 spd, 105 sta, 102 pow, 103 gut, 106 wiz, 301 outing, 701 rest), home_info commands, support cards in chara_info
  server\services\movie_fetch.py  tries the sibling CDN host, reuses data\dl_cache
  server\admin\routes.py          GET /admin/api/banners/diagnose
  tests\test_decks_career.py      new tests

Then restart. Banner "no movie": open http://127.0.0.1:8000/admin/api/banners/diagnose and look for a row with disk=false.
Optional cleanup (a zip cannot delete): git rm fix3.patch movies.patch server\movie_fetch.py
```

## FIX NOTES

```
Extract into the repo root (folder with server\ and client\), overwrite when asked. Stop the server first. Restart the game via connect_game.ps1 (frida script changed).

server\services\career.py      NEW  every career call of every scenario (single_mode/*, single_mode_festa/*, ramen, onsen, ...) -> real chara_info/home_info.
                                    Cause of "game doesn't start": single_mode_festa/start fell to the stub and returned an all-zero chara.
server\services\upgrades.py    NEW  card/talent_strengthen, rarity_upgrade, unlock, skill_upgrade, support_card/sell, change_lock (costs from master.mdb)
server\services\gacha.py       duplicate trainee -> 女神像 goddess statue (item 115 x1/3/20 per master gacha_piece) + banner bonus pieces; reward_summary_info filled so counts update at once
server\services\items.py       maxout_support(): MLB cards get the exp of max level (was limit_break_count 4 with exp 0 = level 1)
server\services\pieces.py      add_item, trainee_duplicate
server\services\training.py    skills + owned card rarity/talent + support exp in careers
server\master_data.py          rows/row/gacha_piece/gacha_additional_pieces/support_max_exp
server\admin\routes.py         MLB givers set max exp
server\main.py                 routes career + upgrades; MLB healing of existing cards at startup
client\frida_connect.js        Application.runInBackground forced true (background freeze)
tests\test_upgrades_career.py  NEW; tests\test_decks_career.py  load reply is nested (single_mode_load_common), as the client expects
Optional cleanup (a zip cannot delete): git rm fix3.patch movies.patch
```

## misc

```
Extract into the repo root (the folder that contains server\ and tests\), overwriting when asked. Stop the server first.

server\services\gacha.py       duplicate trainee now also pays out the goddess statue (item 115, x1/x3/x20 by rarity, from master gacha_piece),
                               adds it to your items, and fills common_item_*/convert_common_item_num/item_list in the gacha reply
server\master_data.py          gacha_piece_item()
server\services\upgrades.py    NEW  card/rarity_upgrade, card/talent_strengthen, card/skill_upgrade, card/unlock, card/sell_piece,
                               item/sell, support_card/sell, support_card/change_lock: saved to the DB instead of empty defaults
server\services\player.py      login sends each card's saved skill levels
server\main.py                 registers the upgrade handlers
tests\test_upgrades.py         NEW

Not verified: request key names for the upgrade calls (no request classes in the schema dump) and the client's reaction. If an upgrade
still fails, send the newest lines of data\server_requests.log for that call.
Not fixed yet: game start stall, background freeze, MLB display. See the chat reply.

Extract into the repo root (the folder that contains server\ and client\), overwriting when asked.
Close the game, Frida and the server first. Built on commit 57e3075.

client\frida_connect.js     crash diagnostics off by default (DEBUG = false); game keeps running in background
start_private_server.ps1    il2cpp dump is opt-in (-Dump) instead of running on every launch

Not tested against the game. If it breaks, restore both files with: git checkout 57e3075 -- client/frida_connect.js start_private_server.ps1

Career Start fix (restart the server after extracting).

server\main.py                 single_mode_<scenario>/start, load, exec_command now reach the career code
server\services\training.py    exec_command finds the active run when the client sends no run id
tests\test_scenario_start.py   new test

Not tested against the game. Scenario mechanics are not simulated.
```

## wire all

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

server\main.py                   replies of endpoints the JP capture lacks are completed from the game class dump (no missing fields);
                                 save/set/update calls are remembered (persist)
server\services\persist.py NEW   setter calls (set_/save_/update_/change_/register/add_) store their request fields per category;
                                 get/load/index calls of that category replay them
tests\test_every_endpoint.py     + persist test
tests\sweep_class_endpoints.py.txt  the sweep used: all 721 class-dump endpoints answer 200 (rename to .py, run with PYTHONPATH=.)
```

## dumpshape

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

Career stall after the prologue (Legacy passed on!): your career_trace shows the last call was single_mode_festa/start and nothing after it,
so the client froze while reading the start reply. The reply had null objects the client dereferences
(training_roadmap_selected_info.character.speed/stamina/power/guts/wiz, succession_character.identifier) and no support_card_array[].training_partner_state.

server\services\dumpshape.py  NEW   last pass on EVERY reply: fills missing/null fields to the game's own class layout (zero values), real values untouched
server\main.py                      calls dumpshape.complete after conform/merge
data\decoded\response_types.json, reply_classes.json   endpoint -> reply class, and the classes it reaches (1006 endpoints)
decoded\                            full decode of dump.cs: endpoints.json (request fields + reply tree), classes.json (52380 classes), enums.json (3415, names only)
tools\decode_dump.py                python tools\decode_dump.py <dump.cs> decoded   (rerun after a game update; copy response_types.json + reply_classes.json into data\decoded)
tools\check_reply.py                compare any reply dict with a class: check(reply, "Gallop.SingleModeStartCommon")
tests\test_dumpshape.py NEW, tests\test_jp_features.py (live theater test compares the saved fields only)

NOT done: global-metadata.dat is not on disk in this build (il2cpp_data\Metadata is empty), so dump.cs is the decoded source; GameAssembly.dll is not in il2cpp_dump.
Zero values keep the client from crashing; real values for events, races, festa gauges still need captures (see ponytail notes in career.py).

client\frida_connect.js   TRACE=false (top of file): the per-exception Thread.backtrace + method-map lookup and the per-file-call DAT MISS hook ran on the game
                          thread for every exception / CreateFileW; they are now diagnostics only (set TRACE = true while chasing a crash). Frida was not
                          available to me, so the launch stall / background freeze fix is by reading the code, NOT measured: please test.
decoded\meta_schema.md    meta is already decrypted (asset catalog); schema written down.
Already in your repo (checked): gacha duplicate -> goddess statue (item 115), start script dump off by default.
Festa: master single_mode_15_act_info maps act_type 1..5 -> command_id 5101..5105. act_effect has no gauge threshold column, so need_act_gauge stays a placeholder.
```

## login

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart it.

server\services\player.py  load/index crashed (500 -> "Communication error"): upgrades.card_skills was given db_path, it needs the open connection.
server\main.py             MLB exp healing at startup turned back on (was disabled while bisecting).
tests\test_upgrades.py     removed a stale test of the old upgrade API (superseded by tests\test_upgrades_career.py).
```

## festa

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

server\services\career.py        single_mode_festa/* now carries a real festa_data_set (act types, commands, members from master single_mode_15_*).
                                 Cause of the stall: the JP capture has no festa calls, so the client got an all-zero festa_data_set.
                                 need_act_gauge=100, max_act_level=5 and gauge gains=0 are placeholders (no master column found).
tests\test_every_endpoint.py     + festa_data_set test
```

## parents

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

server\services\career.py     start: inheritance parents (own, borrowed, rental) now sent in add_trained_chara_array; unknown parent id zeroed.
                              Cause of "career stalls after starting inspiration": career_trace showed single_mode_festa/start and nothing after,
                              the reply named parents 1 and 2 but the array that carries them was empty.
tests\test_start_parents.py   NEW
```

## career trace

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first.

server\services\career.py        trace(): every career call is recorded in table career_trace of data\private_server.db
server\main.py                   calls career.trace
tests\test_every_endpoint.py     all 303 JP endpoints answer 200 with the real reply shape (career included)
```

## rea

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

server\services\career.py   START no longer subtracts TP (it never recovered, so after a few careers the client refused START by itself);
                            every career call is also written in full (request + reply) to data\career_trace.jsonl
tools\rea_extract.py  NEW   run once on your PC: python tools\rea_extract.py
                            -> decoded\master\<table>.json (every master.mdb table), decoded\meta\_tables.md,
                               decoded\metadata_strings.txt + decoded\endpoints_exact.json (from global-metadata.dat)
tests\test_career_tp.py, tests\test_rea_extract.py  NEW

NOT fixed, cause not found: stall at the inspiration step. After a stall send data\career_trace.jsonl.
```

## route

```
Extract into the repo root (folder with server\ and tests\), overwrite when asked. Stop the server first, then restart.

server\services\training.py   career replies now carry route_id and route_race_id_array (the character's career goals) from
                              master.mdb single_mode_route / single_mode_route_race. They were 0 / [] before.
tests\test_career_route.py    NEW

NOT verified against the game. This is a hypothesis for the stall after "Legacy passed on", not a proven cause.
Still empty: unchecked_event_array (the captured real start reply has events), festa_data_set, finals of scenarios other than URA.
```
