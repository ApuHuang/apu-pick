"""使用者設定（介面語言、面板狀態、權重、門檻…），存在系統的應用程式設定資料夾。"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable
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


# 設定檔可能被手動改過，內容不一定是程式寫的：下面三個讀出來的一定能用，型別不對、超出範圍就當作沒設定過。
# data 是 load_settings() 或其中一組設定，是什麼型別都可以


def number(data: object, key: str, default: float, low: float, high: float) -> float:
    """設定裡的一個數字，要在 low～high 之間。"""
    try:
        v = float(data.get(key, default))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return default
    return v if low <= v <= high else default


def choice(data: object, key: str, options: Iterable[str], default: str | None) -> str | None:
    """設定裡的一個選項，要是 options 其中一個。"""
    v = data.get(key) if isinstance(data, dict) else None
    return v if v in tuple(options) else default


def section(data: object, key: str) -> dict:
    """設定裡的一組設定，例如各項權重、每個資料夾的淘汰片資料夾。"""
    v = data.get(key) if isinstance(data, dict) else None
    return v if isinstance(v, dict) else {}
