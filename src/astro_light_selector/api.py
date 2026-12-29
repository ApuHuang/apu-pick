"""給其他程式呼叫用的公開介面。

這裡列出的名稱、參數、行為，還有回傳物件的欄位，都是約定好的：要改就升 minor 版號、寫進更新說明。
其他模組是內部實作，可以自由改。這個模組不能引用 matplotlib、tkinter。
"""

from __future__ import annotations

from . import i18n
from .detail import field_lines, histogram_stats, info_lines, quad_points
from .field import CORNERS, FIELD_AVERAGE_FRAMES, GRID, analyze_frame
from .field import combine as combine_field
from .grouping import EXPOSURE_TOLERANCE
from .i18n import tr, tr_metric
from .metrics import FrameMetrics, is_image
from .mover import read_move_log
from .organize import (DEFAULT_ORGANIZE_KEYS, ORGANIZE_KEYS, organize, pending_undo, plan_organize,
                       undo_organize)
from .pipeline import (REJECT_DIR_NAME, REPORT_NAME, Cancelled, Selection, collect_files, decide, frame_key,
                       measure_files, move_files, reject_dir_for, restore_files, should_recurse)
from .preview import Preview, closeup, make_preview, thumbnail
from .report import (match_frames, read_csv, read_overrides, report_subfolders, score_summary_lines,
                     write_csv)
from .scoring import DEFAULT_MAX_TRAIL, DEFAULT_WEIGHTS, METRICS, ScoreConfig
from .selector import Decision
from .settings import load_settings, save_settings

__all__ = [
    # 介面文字
    "i18n", "tr", "tr_metric",
    # 找檔案、量測、挑片
    "REJECT_DIR_NAME", "REPORT_NAME", "collect_files", "should_recurse", "is_image", "frame_key",
    "measure_files", "Cancelled", "FrameMetrics", "decide", "Selection", "Decision",
    "ScoreConfig", "METRICS", "DEFAULT_WEIGHTS", "DEFAULT_MAX_TRAIL", "EXPOSURE_TOLERANCE",
    # 搬移、還原、整理檔案
    "move_files", "restore_files", "reject_dir_for", "read_move_log",
    "ORGANIZE_KEYS", "DEFAULT_ORGANIZE_KEYS", "plan_organize", "organize", "undo_organize", "pending_undo",
    # 報表
    "read_csv", "write_csv", "read_overrides", "match_frames", "report_subfolders", "score_summary_lines",
    # 預覽、資訊、直方圖、像場
    "Preview", "make_preview", "thumbnail", "closeup", "info_lines", "histogram_stats",
    "GRID", "CORNERS", "FIELD_AVERAGE_FRAMES", "analyze_frame", "combine_field", "field_lines", "quad_points",
    # 使用者設定
    "load_settings", "save_settings",
]
