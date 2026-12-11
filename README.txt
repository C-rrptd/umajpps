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
