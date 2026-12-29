"""使用者設定（介面語言、面板狀態、權重、門檻…），存在系統的應用程式設定資料夾。"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .fileio import atomic_write

# 設定資料夾的名稱（畫面上顯示的名稱在 i18n.APP_NAME）；整合版會改成 APU Astro 底下的一個區段
APP_NAME = "APU Pick"


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME


def settings_path() -> Path:
    return config_dir() / "settings.json"


def load_settings() -> dict:
    """讀設定檔；沒有、壞掉、或內容不是一組設定（例如被改成別的東西）時當作還沒設定過。"""
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(**values: object) -> None:
    """合併寫入；存不進去就算了，只是下次要重選。"""
    data = load_settings()
    data.update(values)
    try:
        settings_path().parent.mkdir(parents=True, exist_ok=True)
        with atomic_write(settings_path()) as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2))
    except OSError:
        pass
