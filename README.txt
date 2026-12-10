Extract into the repo root (the folder that contains server\ and client\), overwriting when asked.
Stop the server first. These files were built on commit 9b5be9b; commit or back up your own edits first.

Changed files:
  server\admin\routes.py              POST /admin/api/accounts/{id}/charas (grant one or all characters)
  server\admin\templates\dashboard.html   Characters row in Card giver (Grant / Grant all)
  server\db.py                        user_charas table
  server\master_data.py               all_chara_ids, chara_ids_for_cards
  server\services\player.py           chara_list = owned cards' characters + granted ones (was fixed at 1001-1003)
  server\services\movie_fetch.py      banner movie download failures print a warning with the URL
  server\main.py                      unhandled endpoints echo the SID header
  server\schema.py                    honor/index gets HonorListResponse defaults
  tests\test_server.py                new tests
  .gitignore                          ignores pytest_tmp, *.fixed.db, *.crdownload, __pycache__

Then: restart, Ctrl+F5 on /admin, press "Grant all" in the Characters row.
Optional cleanup (cannot be done by a zip):
  git rm --cached -r data/pytest_tmp data/private_server.fixed.db "client/Unconfirmed 25493.crdownload"
