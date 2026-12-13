# Umamusume JP Private Server

Independently operated FastAPI + SQLite private backend for local Umamusume JP research, variable configuration, training/race simulation, and asset indexing.

## Structure
- `server/main.py` — FastAPI routes (`/umamusume/...`, `/dl/...`, `/health`, `/admin`)
- `server/codec.py` — MessagePack + JSON + `Gallop.AES256Crypt` CBC codec
- `server/db.py` — SQLite schema, migrations, backup/restore
- `server/master_data.py` — Read-only `master.mdb` and `meta_decrypted.sqlite` loader
- `server/services/` — `auth`, `player`, `gacha`, `training`, `race`, `variables`, `assets`
- `server/admin/` — Web control panel + audit log
- `client/` — Frida hook (`connect_game.ps1`), dumps (`dump_game.py cs|schema`, `dump_il2cpp.py`), recorder (`record_official.py`)
- `tools/` — `stall_report.py`, `endpoint_audit.py`, `decode_dump.py`, `rea_extract.py`, `sweep_class_endpoints.py`
- `CHANGELOG.md` — notes from past patches

## Setup & Run
```powershell
cd C:\Users\C_rrptd\.gemini\antigravity\scratch\umamusume-private-server
.\.venv\Scripts\uvicorn.exe server.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000/admin` in a browser for the control panel.

## Run Tests
```powershell
.\.venv\Scripts\pytest.exe -v
```

## Client Integration Notes & Limitations
- **Confirmed from `dump.cs`:** Requests/responses use MessagePack (`Gallop.MsgPack.Resolvers.CuteGeneratedResolver`) and `Gallop.DataHeader` envelopes; `Gallop.AES256Crypt` uses key `s%5VNQ(H$&Bqb6#3+78h29!Ft4wSg)ex`.
- **Unverified / Native Layer:** The Steam/DMM client initializes `Coneshell` (`Gallop.HttpHelper.InitializeConeshell`) and targets `https://api.games.umamusume.jp/umamusume`. Connecting the live Steam binary requires either a local proxy/Hachimi plugin redirecting endpoints and matching or bypassing Coneshell framing.
