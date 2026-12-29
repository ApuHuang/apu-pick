"""暗房的色票與尺寸：視窗元件（darkroom.py）和圖表（plot.py、detail_plot.py）用同一份。

這裡不 import tkinter、matplotlib，命令列畫圖也用得到。
"""

from __future__ import annotations


class Darkroom:
    """暗房介面的色票與尺寸：深空儀表板（APU Astro 系列同一套）。

    固定深色、不跟系統設定：星空影像的背景亮度、色偏跟周圍環境有關，淺色視窗會拉走對比的判斷。
    底色只帶一點點藍（彩度很低），影像底維持純黑 canvas；青色 accent 只用在選中、進度、焦點與保留的片，
    橘／紅／綠只用在警告、淘汰、完成。文字跟底色的對比都在 4.5:1 以上（停用的文字除外），測試會檢查。
    """
    canvas = "#000000"           # 影像底，永遠純黑
    chrome = "#0b0f16"           # 頂部列、狀態列、工具列、面板底
    rail = "#080b11"             # 左側步驟欄
    panel = "#111722"            # 面板卡片
    group_header = "#171f2d"     # 卡片標題列、說明氣泡
    control = "#1f2939"
    hover = "#2a374b"
    segment_on = "#2c4a6b"
    separator = "#1f2a3a"
    separator_strong = "#34455d"
    label = "#e6edf6"
    secondary = "#93a3b8"
    disabled = "#5d6b7f"
    accent = "#56c8f5"
    beta = "#ffb454"
    success = "#3ddc97"
    reject = "#ff7a73"
    prominent = "#1a6fd4"
    prominent_hover = "#1e74d9"
    prominent_pressed = "#1258ad"
    prominent_disabled = "#16304d"
    list_bg = "#080b11"
    selection = "#173a5e"
    selected_step = "#10263a"
    top_bar_height = 50
    status_bar_height = 30
    rail_width = 76
    panel_width = 320
    panel_max = 760             # 面板可以拖到多寬
