"""Server configuration loaded from environment variables with safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("UMAPS_HOST", "127.0.0.1")
    port: int = int(os.getenv("UMAPS_PORT", "8000"))
    db_path: Path = Path(os.getenv("UMAPS_DB_PATH", str(PROJECT_ROOT / "data" / "private_server.db")))
    backup_dir: Path = Path(os.getenv("UMAPS_BACKUP_DIR", str(PROJECT_ROOT / "data" / "backups")))
    asset_override_dir: Path = Path(
        os.getenv("UMAPS_ASSET_OVERRIDE_DIR", str(PROJECT_ROOT / "data" / "asset_overrides"))
    )
    asset_backup_dir: Path = Path(
        os.getenv("UMAPS_ASSET_BACKUP_DIR", str(PROJECT_ROOT / "data" / "asset_backups"))
    )
    master_mdb_path: Path = Path(
        os.getenv(
            "UMAPS_MASTER_MDB_PATH",
            "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby_Jpn/UmamusumePrettyDerby_Jpn_Data/Persistent/master/master.mdb",
        )
    )
    meta_sqlite_path: Path = Path(
        os.getenv(
            "UMAPS_META_SQLITE_PATH",
            "C:/Users/C_rrptd/Desktop/hach/meta_decrypted.sqlite",
        )
    )
    asset_dir: Path = Path(
        os.getenv(
            "UMAPS_ASSET_DIR",
            "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby_Jpn/UmamusumePrettyDerby_Jpn_Data/Persistent/dat",
        )
    )
    codec_mode: str = os.getenv("UMAPS_CODEC_MODE", "auto")
    default_seed: int = int(os.getenv("UMAPS_DEFAULT_SEED", "42"))
    resource_version: str = os.getenv("UMAPS_RESOURCE_VERSION", "00000000")
    # Real CDN resource version (8 hex chars from the official game). When set, /dl/ misses are proxied+cached from the CDN.
    cdn_version: str = os.getenv("UMAPS_CDN_VERSION", "")
    cdn_host: str = os.getenv("UMAPS_CDN_HOST", "https://prd-storage-game-umamusume.akamaized.net")


def get_settings() -> Settings:
    return Settings()
