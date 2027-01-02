"""視窗介面，跟 APU Astro 同一套介面語言：深空儀表板的深色主題、頂部列、左側步驟欄（趨勢圖／清單／門檻細節）、
右側可收合的參數卡片、底部狀態列。

流程：開啟資料夾 → 量測 → 調門檻（即時更新）→ 搬移淘汰片 / 全部還原。
啟動：python -m astro_light_selector.gui [資料夾]，或打包好的 APUPick（把資料夾拖到 exe 上也可以）。
介面文字都在 i18n.py，可以切換繁體中文 / English。
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from PIL import Image, ImageTk

from . import __version__, errorlog, update
from .darkroom import (IS_MAC, Darkroom, EmptySky, Fonts, KeepGauge, MetricRow, PanelGroup, ParameterSlider,
                       ParameterToggle, ProgressTrack, Segmented, StepRail, Tooltip, _on_keys, _short_path, _trace,
                       corner_brackets, dark_title_bar, enable_dpi_awareness, setup_style, smooth)
from .detail import field_lines, histogram_stats, info_lines
from .detail_plot import draw_field, draw_histogram
from .field import FIELD_AVERAGE_FRAMES, analyze_frame, combine
from .grouping import DEFAULT_GROUP_KEYS, EXPOSURE_TOLERANCE, GROUP_KEYS, assign_nights, short_labels
from .i18n import APP_NAME, APP_SUBTITLE, LANGUAGES, get_language, set_language, tr, tr_metric
from .metrics import FrameMetrics, is_image
from .mover import read_move_log
from .organize import (DEFAULT_ORGANIZE_KEYS, ORGANIZE_KEYS, ORGANIZE_LOG, organize, pending_undo, plan_organize,
                       undo_organize)
from .pipeline import (REJECT_DIR_NAME, REPORT_NAME, Cancelled, Selection, collect_files, decide, frame_key,
                       measure_files, move_files, reject_dir_for, restore_files, should_recurse)
from .plot import draw_decisions
from .preview import Preview, closeup, closeup_box, make_preview, thumbnail
from .report import (format_duration, kept_exposure, match_frames, read_csv, read_overrides, report_subfolders,
                     score_summary_lines, write_csv)
from .scoring import DEFAULT_WEIGHTS, METRICS, ScoreConfig
from .settings import choice, load_settings, number, save_settings, section

ASSETS = Path(__file__).parent / "assets"
ICON = ASSETS / "app.ico"
LOGO = ASSETS / "icon_128.png"
# 開啟資料夾的快捷鍵（說明文字用）；Mac 的 ⌘O 照慣例放在選單列，見 _build_menubar
OPEN_SHORTCUT = "⌘O" if IS_MAC else "Ctrl+O"
# 清單多選時按住的鍵（Mac 的 Control+點是右鍵）
MULTI_SELECT_KEY = "⌘" if IS_MAC else "Ctrl"
# 清單上的快速挑片鍵（K 保留、X 淘汰、A 改回自動）只在沒按修飾鍵時才算：Control、Mac 的 ⌘ / Option、Windows 的 Alt
MODIFIER_MASK = 0x4 | 0x8 | 0x10 if IS_MAC else 0x4 | 0x20000


# 清單欄位：(key, 標題的翻譯代號, 寬度 px, 對齊)
COLUMNS = [
    ("file", "gui.col.file", 330, "w"),  # 實際寬度照檔名長短調，見 _fill_table
    ("folder", "gui.col.folder", 160, "w"),  # 只在包含子資料夾時顯示
    ("result", "gui.col.result", 60, "center"),
    ("score", "gui.col.score", 55, "e"),
    ("fwhm", "gui.col.fwhm", 55, "e"),
    ("ecc", "gui.col.ecc", 60, "e"),
    ("stars", "gui.col.stars", 60, "e"),
    ("bkg", "gui.col.bkg", 60, "e"),
    ("snr", "gui.col.snr", 55, "e"),
    ("alt", "gui.col.alt", 50, "e"),
    ("moon", "gui.col.moon", 75, "e"),
    ("group", "gui.col.group", 170, "w"),
    ("reason", "gui.col.reason", 360, "w"),
]


def default_workers() -> int:
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def _fmt(v: float | None, spec: str) -> str:
    return "-" if v is None or v != v else format(v, spec)


def common_head(names: list[str]) -> int:
    """一批檔名開頭共同的部分有幾個字（切在分隔符號後面）；太短就不值得省略，回傳 0。

    拍攝軟體的檔名開頭都一樣（例如 Light_NGC7635_300.0s_Bin1_gain111_），欄寬只放得下開頭時，每一列看起來都相同。
    """
    if len(names) < 2:
        return 0
    head = os.path.commonprefix(names)
    cut = max(head.rfind(c) for c in "_- ") + 1
    return cut if cut >= 12 else 0


def _fit(text: str, font, width: int) -> str:
    """文字超過 width 像素就從後面截掉、加「…」。"""
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text + "…"


# ---------------------------------------------------------------------- 元件


class DarkToolbar(NavigationToolbar2Tk):
    """趨勢圖下面 matplotlib 的工具列，按鈕換成暗房樣式的 ttk 按鈕。

    matplotlib 用 tk.Button：Mac 上 tk.Button 一律畫成系統的淺色按鈕、不理背景色，
    matplotlib 又看背景是深色就把圖示換成白色，白色圖示畫在白色按鈕上就看不見了。
    ttk 按鈕照 clam 主題自己畫，Windows、Mac 長得一樣。
    """

    # 說明換成自己的（跟著介面語言、深色）；調邊距的「Subplots」不放：這裡用自動排版，調了沒作用
    toolitems = tuple((name, None, image, method) for name, _help, image, method in NavigationToolbar2Tk.toolitems
                      if name in (None, "Home", "Back", "Forward", "Pan", "Zoom", "Save"))

    def __init__(self, canvas: FigureCanvasTkAgg, master: tk.Misc, app: "PickView"):
        D = Darkroom
        super().__init__(canvas, master, pack_toolbar=False)
        self.configure(background=D.chrome, borderwidth=0, height=app.px(36))
        for child in self.winfo_children():
            if isinstance(child, tk.Label):
                child.configure(background=D.chrome, foreground=D.secondary, font=app.fonts.small)
            elif isinstance(child, tk.Frame):
                child.configure(background=D.separator, relief="flat", width=1)
        for name, button in self._buttons.items():
            Tooltip(button, tr(f"plot.tool.{name.lower()}"), app)
        self.update()

    def _Button(self, text, image_file, toggle, command):  # noqa: N802  覆寫 matplotlib 的方法
        path = Path(image_file)
        large = path.with_name(f"{path.stem}_large.png")
        size = self.winfo_pixels("18p")
        with Image.open(large if size > 24 and large.exists() else path) as im:
            shape = im.convert("RGBA").resize((size, size)).getchannel("A")

        def icon(color: str) -> ImageTk.PhotoImage:
            img = Image.new("RGBA", shape.size, color)
            img.putalpha(shape)
            return ImageTk.PhotoImage(img, master=self)

        images = (icon(Darkroom.label), icon(Darkroom.disabled))
        spec = (images[0], "disabled", images[1])
        if toggle:
            button = _ToolToggle(self, image=spec, command=command, style="Pick.Tool.Toolbutton")
        else:
            button = ttk.Button(self, image=spec, command=command, style="Pick.Tool.TButton", takefocus=False)
        button.images = images  # 留著參照，不然圖會被回收
        button.pack(side="left")
        return button


class _ToolToggle(ttk.Checkbutton):
    """平移、放大這種切換鈕；matplotlib 會呼叫 select / deselect 同步狀態。"""

    def __init__(self, master: tk.Misc, **kw: object):
        self.var = tk.IntVar(master=master)
        super().__init__(master, variable=self.var, takefocus=False, **kw)

    def select(self) -> None:
        self.var.set(1)

    def deselect(self) -> None:
        self.var.set(0)


# ---------------------------------------------------------------------- 主視窗


class PickView(tk.Frame):
    """APU Pick 的主畫面。可以單獨放在視窗裡（main），也可以嵌進整合版的分頁。

    不碰整個視窗：標題、大小、選單列、快捷鍵、關閉詢問都由 main() 負責。
    on_language：按下頂部列的語言切換時呼叫（由外面換語言、重建 View 與選單列）；沒給就自己換語言並 rebuild()。
    show_language=False 時頂部列不顯示語言切換。
    """

    def __init__(self, parent: tk.Misc, root: tk.Tk, folder: str | None = None, *,
                 on_language: Callable[[str], None] | None = None, show_language: bool = True):
        super().__init__(parent, bg=Darkroom.canvas)
        self.root = root
        self.on_language = on_language
        self.show_language = show_language
        self.frames: list[FrameMetrics] = []
        self.selection: Selection | None = None
        self.worker: threading.Thread | None = None
        self._single_note = False   # 這次量測開不出子行程、改成一張一張量（量完狀態列補一句）
        self.cancel = threading.Event()
        self.events: queue.Queue = queue.Queue()
        self._apply_job: str | None = None
        self._report_job: str | None = None    # 按 K／X 之後，晚一點才存報表（_save_report_soon）
        self._sort = ("", False)
        self._order: dict[str, int] = {}       # 清單照目前這一欄排序之前的先後：值一樣的照這個排
        self._found = 0                        # 開啟的資料夾裡有幾張影像（還沒量測時，歡迎畫面顯示）
        self._progress = (0, 0, 0.0)           # 量測到第幾張、共幾張、約剩幾秒
        self._progress_dirty = False
        self._file_width = 0                   # 清單「檔名」欄上次自動算的寬度
        self._exposure_rows: list[tuple[MetricRow, str]] = []
        self._viewfinder: ImageTk.PhotoImage | None = None
        self._thumb_image: ImageTk.PhotoImage | None = None
        self._preview_message = ""             # 沒有預覽可看時，取景框裡的說明
        self._preview_shown = 0                # 預覽目前是照多寬畫的
        self._started = 0.0
        self.popover: tk.Toplevel | None = None
        self.popover_owner: tk.Widget | None = None
        # 新版本：check_for_updates() 查到比目前新的版本時才有，頂部版號旁邊出現下載鍵
        self.update_info: update.Update | None = None
        # 狀態列存成函式，切換語言時可以用新語言重新產生
        self._status_fn: Callable[[], str] = lambda: tr("gui.status.start")

        self.lang_var = tk.StringVar(value=get_language())
        # 門檻方式與數值、分組開關：記住上次用的（settings.json 的 threshold、group_keys）
        saved = load_settings()
        th = section(saved, "threshold")
        self.method_var = tk.StringVar(value=choice(th, "method", ("auto", "min_score", "keep_best"), "auto"))
        self.pass_var = tk.DoubleVar(value=number(th, "pass", 80, 50, 100))
        self.min_score_var = tk.DoubleVar(value=number(th, "min_score", 85, 0, 100))
        self.keep_best_var = tk.DoubleVar(value=number(th, "keep_best", 70, 10, 100))
        keys = saved.get("group_keys")
        keys = [k for k in keys if k in GROUP_KEYS] if isinstance(keys, list) else list(DEFAULT_GROUP_KEYS)
        self.group_filter_var = tk.BooleanVar(value="filter" in keys)
        self.group_exposure_var = tk.BooleanVar(value="exposure" in keys)
        self.group_night_var = tk.BooleanVar(value="night" in keys)
        self.group_gain_var = tk.BooleanVar(value="gain" in keys)
        self.group_folder_var = tk.BooleanVar(value="folder" in keys)
        # 包含子資料夾：開資料夾時自動判斷（本身沒影像、子資料夾有；或上次的報表有子資料夾），也可以自己切換
        self.recursive_var = tk.BooleanVar(value=False)
        self._setting_folder = False
        self.exposure_tol_var = tk.DoubleVar(value=number(saved, "exposure_tolerance", EXPOSURE_TOLERANCE, 0, 1e6))
        self.workers_var = tk.IntVar(value=default_workers())
        # 監看資料夾：拍攝時定時檢查，新檔案寫完就量測；每次開資料夾都從關閉開始
        self.watch_var = tk.BooleanVar(value=False)
        self._watch_job: str | None = None
        self._watch_sizes: dict[str, int] = {}
        self.only_reject_var = tk.BooleanVar(value=False)
        # 「開啟時檢查新版本」：按版號跳出的選單，Mac 的「說明」選單也有
        self.update_check_var = tk.BooleanVar(value=update.enabled())
        self.update_check_var.trace_add("write", lambda *_: self.set_update_check(bool(self.update_check_var.get())))
        # 整理檔案：依哪些參數分資料夾（記住上次勾的）
        keys = saved.get("organize_keys")
        keys = [k for k in ORGANIZE_KEYS if k in keys] if isinstance(keys, list) else []
        self.organize_vars = {k: tk.BooleanVar(value=k in (keys or DEFAULT_ORGANIZE_KEYS)) for k in ORGANIZE_KEYS}
        # 趨勢圖只在看得到時才畫（清單上連按 K / X 時不用每次重畫）；_plot_order 是圖上第 i 個點是哪一張
        self._plot_dirty = False
        self._plot_order: list = []
        # 使用者在清單上手動覆寫的結果：{檔名: "keep" / "reject"}，存在報表的 override 欄
        self.overrides: dict[str, str] = {}
        # 預覽：最近看過的幾張留在記憶體，上下鍵切換比較快
        self._previews: OrderedDict[str, Preview] = OrderedDict()
        self._preview_name: str | None = None
        self._preview_center = (0.5, 0.5)
        self._preview_job: str | None = None
        # 預覽區的分頁（預覽／資訊／直方圖），直方圖看拉伸後或拉伸前、分色或合成亮度；都記住上次選的
        self.pane_var = tk.StringVar(value=choice(saved, "preview_pane", ("preview", "info", "hist", "field"),
                                                  "preview"))
        self.hist_stretch_var = tk.StringVar(value=choice(saved, "hist_stretch", ("stretched", "linear"), "stretched"))
        self.hist_channel_var = tk.StringVar(value=choice(saved, "hist_channels", ("rgb", "lum"), "rgb"))
        # 像場：看單張或最好幾張保留片的平均；量過的留著（換資料夾才清掉）
        self.field_mode_var = tk.StringVar(value=choice(saved, "field_mode", ("single", "average"), "single"))
        # 像場怎麼畫：實際照片的九宮格，或像場四邊形
        self.field_view_var = tk.StringVar(value=choice(saved, "field_view", ("grid", "quad"), "grid"))
        self._field_cache: dict[str, object] = {}
        self._field_running: set[str] = set()
        self.folder_var = tk.StringVar()
        self.reject_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.summary_var = tk.StringVar()
        self.panel_state: dict[str, bool] = dict(section(saved, "panel"))
        # 權重滑桿存 0~100 的相對值；上次自訂過就沿用
        weights = section(saved, "weights")
        self.weight_vars = {m: tk.DoubleVar(value=number(weights, m, DEFAULT_WEIGHTS[m] * 100, 0, 1e6))
                            for m in METRICS}

        self._scale = root.winfo_fpixels("1i") / 96.0
        self.fonts = Fonts(root)
        self._setup_style()
        # 這個 View 專用的事件標籤：加在自己底下每個元件上，不用 bind_all，
        # 跟別的畫面放在同一個視窗時（整合版的分頁）不會互相搶事件
        self._tag = f"ApuPickView{id(self)}"
        self.bind_class(self._tag, "<Button-1>", self._maybe_close_popover, add="+")
        self.bind_class(self._tag, "<Escape>", lambda _e: self.close_popover())
        self.bind_class(self._tag, "<MouseWheel>", self._scroll_panel, add="+")
        self._build()
        for var in (self.method_var, self.pass_var, self.min_score_var, self.keep_best_var,
                    self.group_filter_var, self.group_exposure_var, self.group_night_var,
                    self.group_gain_var, self.group_folder_var,
                    self.exposure_tol_var, *self.weight_vars.values()):
            var.trace_add("write", lambda *_: self._schedule_apply())
        self.recursive_var.trace_add("write", lambda *_: self._recursive_changed())
        for var in self.weight_vars.values():
            var.trace_add("write", lambda *_: self._update_weight_view())
        self.only_reject_var.trace_add("write", lambda *_: self._fill_table())
        self.pane_var.trace_add("write", lambda *_: self._pane_changed())
        self.hist_stretch_var.trace_add("write", lambda *_: self._hist_option_changed())
        self.hist_channel_var.trace_add("write", lambda *_: self._hist_option_changed())
        self.field_mode_var.trace_add("write", lambda *_: self._field_mode_changed())
        self.field_view_var.trace_add("write", lambda *_: self._field_mode_changed())
        for var in self.organize_vars.values():
            var.trace_add("write", lambda *_: save_settings(organize_keys=list(self._organize_keys())))
        self.watch_var.trace_add("write", lambda *_: self._toggle_watch())
        # 延到事件處理完再換：換語言會重建介面，包含正在處理點擊的那個切換鈕
        self.lang_var.trace_add("write", lambda *_: self.after_idle(self._language_clicked))
        self._refresh_all()
        self._poll_job: str | None = self.after(100, self._poll)
        if folder:
            self._set_folder(Path(folder))

    def px(self, v: float) -> int:
        return int(round(v * self._scale))

    # ------------------------------------------------------------------ 樣式與版面

    def _setup_style(self) -> None:
        setup_style(self.root, self.px, self.fonts)
        D = Darkroom
        style = ttk.Style(self.root)
        # 趨勢圖工具列的圖示按鈕：平的，滑過去才有底色，切換鈕按下去維持亮一階
        tool_colors = [("disabled", D.chrome), ("pressed", D.segment_on), ("selected", D.segment_on),
                       ("active", D.hover)]
        for name in ("Pick.Tool.TButton", "Pick.Tool.Toolbutton"):
            style.configure(name, background=D.chrome, bordercolor=D.chrome, lightcolor=D.chrome,
                            darkcolor=D.chrome, focuscolor=D.chrome, relief="flat", padding=self.px(3))
            style.map(name, background=tool_colors, bordercolor=tool_colors, lightcolor=tool_colors,
                      darkcolor=tool_colors)

    def _build(self) -> None:
        self._build_top_bar()
        self._build_status_bar()
        body = tk.Frame(self, bg=Darkroom.canvas)
        body.pack(fill="both", expand=True)
        self._build_panel(body)
        self._build_panel_handle(body)
        self._build_canvas_area(body)
        self._tag_widgets(self)

    def _tag_widgets(self, widget: tk.Misc) -> None:
        """把這個 View 的事件標籤加到自己和底下每個元件（放在 'all' 之前；重建介面後要再做一次）。"""
        tags = list(widget.bindtags())
        if self._tag not in tags:
            tags.insert(max(0, len(tags) - 1), self._tag)
            widget.bindtags(tuple(tags))
        for child in widget.winfo_children():
            if not isinstance(child, tk.Toplevel):
                self._tag_widgets(child)

    def _text_target(self) -> tk.Misc:
        """拷貝、全選的對象：門檻細節的文字是唯讀的，點了不會拿到焦點，所以沒有焦點時就是它。"""
        widget = self.root.focus_get()
        return widget if isinstance(widget, tk.Text) and str(widget).startswith(str(self)) else self.summary_text

    def copy(self) -> None:
        """選單「編輯 → 拷貝」。"""
        self._text_target().event_generate("<<Copy>>")

    def select_all(self) -> None:
        """選單「編輯 → 全選」。"""
        self._text_target().event_generate("<<SelectAll>>")

    def _build_top_bar(self) -> None:
        D = Darkroom
        bar = tk.Frame(self, bg=D.chrome, height=self.px(D.top_bar_height))
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Frame(self, bg=D.separator, height=1).pack(fill="x")

        identity = tk.Frame(bar, bg=D.chrome)
        identity.pack(side="left", padx=(self.px(14), 0))
        if LOGO.is_file():
            with Image.open(LOGO) as im:
                n = self.px(26)
                self._logo = ImageTk.PhotoImage(im.convert("RGBA").resize((n, n), Image.LANCZOS), master=self)
            tk.Label(identity, image=self._logo, bg=D.chrome, bd=0).pack(side="left", padx=(0, self.px(9)))
        tk.Label(identity, text=APP_NAME, font=self.fonts.title, fg=D.label, bg=D.chrome).pack(side="left")
        # 版號按一下：要不要檢查新版本、開下載頁面（Windows 沒有選單列，放這裡；Mac 另外在「說明」選單）
        self.version_badge, version = self._badge(identity, D.separator_strong, D.secondary, self._version_menu)
        version.configure(text=f"v{__version__}")
        self.version_badge.pack(side="left", padx=(self.px(7), 0))
        Tooltip(version, tr("gui.version.help"), self)
        # 有新版才出現：跟版號同樣的小框（藍色），按一下用瀏覽器下載
        self.update_badge, self.update_label = self._badge(identity, D.accent, D.accent, self.open_update)
        self._update_tooltip = Tooltip(self.update_label, "", self)
        self._show_update(self.update_info)

        actions = tk.Frame(bar, bg=D.chrome)
        actions.pack(side="right", padx=(0, self.px(14)))
        if self.show_language:
            Segmented(actions, self, [("zh", "繁中"), ("en", "EN")], self.lang_var).pack(side="left")
            tk.Frame(actions, bg=D.separator, width=1, height=self.px(18)).pack(side="left", padx=self.px(10))
        self.open_btn = ttk.Button(actions, text=tr("gui.btn.open"), style="Dark.TButton",
                                   command=self._browse_folder)
        self.open_btn.pack(side="left")
        Tooltip(self.open_btn, tr("gui.btn.open.help", shortcut=OPEN_SHORTCUT), self)
        self.measure_btn = ttk.Button(actions, style="Dark.TButton", command=self._measure_or_stop)
        self.measure_btn.pack(side="left", padx=(self.px(6), 0))
        Tooltip(self.measure_btn, tr("gui.btn.measure.help"), self)
        self.move_btn = ttk.Button(actions, text=tr("gui.btn.move"), style="Prominent.TButton", command=self._move)
        self.move_btn.pack(side="left", padx=(self.px(6), 0))
        Tooltip(self.move_btn, tr("gui.btn.move.help"), self)

        # 中間：目前的資料夾名稱，對應 APU Astro 的檔名
        self.folder_title = tk.Label(bar, font=self.fonts.target, bg=D.chrome)
        self.folder_title.pack(side="left", expand=True, fill="x", padx=self.px(16))
        self._folder_tip = Tooltip(self.folder_title, "", self)  # 完整路徑
        self.folder_title.bind("<Configure>", lambda _e: self._show_folder())

    def _badge(self, parent: tk.Widget, edge: str, color: str, action: Callable[[], object]
               ) -> tuple[tk.Frame, tk.Label]:
        """名稱旁邊可以按的小框（外框、文字）；用 Tab 移過去時外框變亮，按空白鍵或 Enter 等於點一下。"""
        D = Darkroom
        box = tk.Frame(parent, bg=edge, padx=1, pady=1)
        label = tk.Label(box, font=self.fonts.badge, fg=color, bg=D.chrome, padx=self.px(4), cursor="hand2",
                         takefocus=1)
        label.pack()
        label.bind("<Button-1>", lambda _e: action())
        _on_keys(label, action)
        for sequence, widget, bg in (("<Enter>", label, D.hover), ("<Leave>", label, D.chrome),
                                     ("<FocusIn>", box, D.label), ("<FocusOut>", box, edge)):
            label.bind(sequence, lambda _e, w=widget, c=bg: w.configure(bg=c), add="+")
        return box, label

    def _show_folder(self) -> None:
        folder = self._folder()
        self._fit_label(self.folder_title, folder.name if folder else tr("gui.no_folder"), self.fonts.target)
        self.folder_title.configure(fg=Darkroom.label if folder else Darkroom.secondary)
        self._folder_tip.text = str(folder) if folder else ""

    def _fit_label(self, label: tk.Label, text: str, font) -> bool:
        """照標籤現在的寬度顯示文字，放不下就截短加「…」；回傳有沒有截短。"""
        room = label.winfo_width() - self.px(4)
        shown = _fit(text, font, room) if room > self.px(40) else text  # 還沒排版時寬度是 1
        label.configure(text=shown)
        return shown != text

    def _build_status_bar(self) -> None:
        D = Darkroom
        bar = tk.Frame(self, bg=D.chrome, height=self.px(D.status_bar_height))
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        tk.Frame(self, bg=D.separator, height=1).pack(side="bottom", fill="x")
        self.indicator = tk.Frame(bar, bg=D.chrome)
        self.indicator.pack(side="left", padx=(self.px(14), 0))
        self.status_dot = tk.Canvas(self.indicator, width=self.px(7), height=self.px(7), bg=D.chrome,
                                    highlightthickness=0)
        self.progress = ProgressTrack(self.indicator, self, D.chrome)
        tk.Label(bar, textvariable=self.summary_var, font=self.fonts.small, fg=D.label, bg=D.chrome
                 ).pack(side="right", padx=self.px(14))
        self.status_label = tk.Label(bar, font=self.fonts.small, fg=D.secondary, bg=D.chrome, anchor="w")
        self.status_label.pack(side="left", fill="x", expand=True, padx=self.px(8))
        self._status_tip = Tooltip(self.status_label, "", self)
        self.status_label.bind("<Configure>", lambda _e: self._fit_status())
        _trace(self.status_label, self.status_var, self._fit_status)

    def _fit_status(self) -> None:
        """狀態列放不下整句時截短，滑鼠停在上面看得到完整的內容。"""
        text = self.status_var.get()
        self._status_tip.text = text if self._fit_label(self.status_label, text, self.fonts.small) else ""

    def _panel_width(self) -> float:
        """右側面板寬度（未乘縮放），拖曳調整過的記在設定檔 panel_width。"""
        D = Darkroom
        return max(D.panel_width, min(D.panel_max, number(load_settings(), "panel_width", D.panel_width, 0, 1e6)))

    def set_panel_width(self, width: float, save: bool = True) -> None:
        self._panel_wanted = max(Darkroom.panel_width, min(Darkroom.panel_max, float(width)))
        self._fit_panel()
        if save:
            save_settings(panel_width=round(self._panel_wanted))

    def _fit_panel(self) -> None:
        """面板照使用者選的寬度；視窗比較窄時面板先縮，左邊至少留 740 給步驟欄、趨勢圖和清單。"""
        room = self.panel_outer.master.winfo_width() / self._scale - 740
        self._panel_shown = min(self._panel_wanted, max(Darkroom.panel_width, room))
        self.panel_outer.configure(width=self.px(self._panel_shown))
        self._fit_exposure_rows()

    def _build_panel_handle(self, body: tk.Frame) -> None:
        """面板左邊的分隔線：拖曳調整面板寬度，也可以用 Tab 移過去按左右鍵；點兩下恢復預設。"""
        D = Darkroom
        handle = tk.Frame(body, bg=D.chrome, width=self.px(5), takefocus=1,
                          cursor="resizeleftright" if IS_MAC else "sb_h_double_arrow")
        handle.pack(side="right", fill="y")
        tk.Frame(handle, bg=D.separator, width=1).place(relx=1.0, x=-1, rely=0, relheight=1)

        def drag(event: tk.Event) -> None:
            right = self.panel_outer.winfo_rootx() + self.panel_outer.winfo_width()
            self.set_panel_width((right - event.x_root) / self._scale, save=False)

        handle.bind("<B1-Motion>", drag)
        handle.bind("<ButtonRelease-1>", lambda _e: self.set_panel_width(self._panel_shown))
        handle.bind("<Double-Button-1>", lambda _e: self.set_panel_width(D.panel_width))
        handle.bind("<Left>", lambda _e: self.set_panel_width(self._panel_shown + 20))
        handle.bind("<Right>", lambda _e: self.set_panel_width(self._panel_shown - 20))
        for sequence, color in (("<Enter>", D.separator), ("<Leave>", D.chrome),
                                ("<FocusIn>", D.accent), ("<FocusOut>", D.chrome)):
            handle.bind(sequence, lambda _e, c=color: handle.configure(bg=c))

    def _build_panel(self, body: tk.Frame) -> None:
        D = Darkroom
        self._panel_wanted = self._panel_shown = self._panel_width()
        outer = tk.Frame(body, bg=D.chrome, width=self.px(self._panel_shown))
        outer.pack(side="right", fill="y")
        outer.pack_propagate(False)
        self.panel_outer = outer
        body.bind("<Configure>", lambda _e: self._fit_panel())
        # 分組一多，矮螢幕放不下：內容放在可捲動的 Canvas 裡，超出高度才出現捲軸
        canvas = tk.Canvas(outer, bg=D.chrome, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview, style="Dark.Vertical.TScrollbar")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        panel = tk.Frame(canvas, bg=D.chrome)
        window = canvas.create_window((0, 0), window=panel, anchor="nw")
        self.panel_canvas = canvas

        def relayout(_event: object = None) -> None:
            canvas.itemconfigure(window, width=canvas.winfo_width())
            canvas.configure(scrollregion=(0, 0, 0, panel.winfo_reqheight()))
            if panel.winfo_reqheight() > canvas.winfo_height() > 1:
                scrollbar.pack(side="right", fill="y", before=canvas)
            else:
                scrollbar.pack_forget()
                canvas.yview_moveto(0)

        panel.bind("<Configure>", relayout)
        canvas.bind("<Configure>", relayout)
        self._relayout_panel = relayout

        group = PanelGroup(panel, self, "result", tr("gui.group.result"), tr("gui.group.result.info"))
        # 左邊是保留比例的圓環，右邊是張數；其他數字排在下面
        top = tk.Frame(group.body, bg=D.panel)
        top.pack(fill="x", pady=(0, self.px(8)))
        self.gauge = KeepGauge(top, self, D.panel)
        self.gauge.pack(side="left")
        counts = tk.Frame(top, bg=D.panel)
        counts.pack(side="left", fill="x", expand=True, padx=(self.px(16), 0))
        self.metrics = {key: MetricRow(parent, self, tr(f"gui.metric.{key}"))
                        for parent, keys in ((counts, ("frames", "kept", "rejected", "manual")),
                                             (group.body, ("threshold", "ref_fwhm", "kept_exposure")))
                        for key in keys}
        self.metrics["kept"].value.configure(fg=D.accent)      # 跟圓環、趨勢圖的顏色對得起來
        self.metrics["rejected"].value.configure(fg=D.reject)
        # 保留片總曝光：超過一組、一晚時，每組、每晚各一行
        self.exposure_rows = tk.Frame(group.body, bg=D.panel)
        self.exposure_rows.pack(fill="x")

        group = PanelGroup(panel, self, "threshold", tr("gui.group.threshold"), tr("gui.group.threshold.info"))
        Segmented(group.body, self, [("auto", tr("gui.method.auto")), ("min_score", tr("gui.method.min_score")),
                                     ("keep_best", tr("gui.method.keep_best"))],
                  self.method_var, stretch=True).pack(fill="x", pady=(0, self.px(8)))
        points = lambda v: tr("gui.value.points", v=v)  # noqa: E731
        self.sliders = {
            "auto": ParameterSlider(group.body, self, tr("gui.slider.pass_line"), self.pass_var, 50, 100, points),
            "min_score": ParameterSlider(group.body, self, tr("gui.slider.min_score"), self.min_score_var,
                                         0, 100, points),
            "keep_best": ParameterSlider(group.body, self, tr("gui.slider.keep_best"), self.keep_best_var,
                                         10, 100, lambda v: f"{v:.0f}%"),
        }

        group = PanelGroup(panel, self, "weights", tr("gui.group.weights"), tr("gui.group.weights.info"))
        row = tk.Frame(group.body, bg=D.panel)
        row.pack(fill="x", pady=(0, self.px(6)))
        self.weight_badge = tk.Label(row, font=self.fonts.small, bg=D.panel)
        self.weight_badge.pack(side="left")
        self.reset_weights_btn = ttk.Button(row, text=tr("gui.btn.reset_weights"), style="Dark.TButton",
                                            command=self._reset_weights)
        self.reset_weights_btn.pack(side="right")
        # 右邊顯示換算後的百分比；四個滑桿互相影響，所以由 _update_weight_view 一起更新
        self.weight_sliders = {
            m: ParameterSlider(group.body, self, tr(key), self.weight_vars[m], 0, 100,
                               lambda _v, m=m: self._weight_share_text(m),
                               edit_text=lambda m=m: self._weight_share_number(m),
                               on_entry=lambda v, m=m: self._set_weight_share(m, v))
            for m, key in (("fwhm", "gui.col.fwhm"), ("eccentricity", "gui.col.ecc"),
                           ("n_stars", "gui.col.stars"), ("background", "gui.col.bkg"), ("snr", "gui.col.snr"))
        }
        for slider in self.weight_sliders.values():
            slider.pack(fill="x", pady=(0, self.px(4)))

        group = PanelGroup(panel, self, "grouping", tr("gui.group.grouping"), tr("gui.group.grouping.info"))
        for key, var in (("filter", self.group_filter_var), ("exposure", self.group_exposure_var),
                         ("gain", self.group_gain_var), ("night", self.group_night_var),
                         ("folder", self.group_folder_var)):
            ParameterToggle(group.body, self, tr(f"gui.toggle.{key}"), var).pack(fill="x", pady=self.px(2))
        ParameterSlider(group.body, self, tr("gui.slider.exposure_tolerance"), self.exposure_tol_var, 0, 30,
                        lambda v: tr("gui.value.seconds", v=v)).pack(fill="x", pady=(self.px(6), 0))

        group = PanelGroup(panel, self, "measure", tr("gui.group.measure"), tr("gui.group.measure.info"))
        ParameterSlider(group.body, self, tr("gui.slider.workers"), self.workers_var, 1,
                        max(2, os.cpu_count() or 2), lambda v: f"{v:.0f}").pack(fill="x")
        ParameterToggle(group.body, self, tr("gui.toggle.recursive"), self.recursive_var).pack(
            fill="x", pady=(self.px(6), 0))
        ParameterToggle(group.body, self, tr("gui.toggle.watch"), self.watch_var).pack(fill="x", pady=(self.px(2), 0))
        self.load_btn = ttk.Button(group.body, text=tr("gui.btn.load"), style="Dark.TButton",
                                   command=self._load_report)
        self.load_btn.pack(anchor="w", pady=(self.px(10), 0))
        self.new_btn = ttk.Button(group.body, text=tr("gui.btn.measure_new"), style="Dark.TButton",
                                  command=self._measure_new)
        self.new_btn.pack(anchor="w", pady=(self.px(6), 0))
        Tooltip(self.new_btn, tr("gui.btn.measure_new.help"), self)

        group = PanelGroup(panel, self, "rejects", tr("gui.group.rejects"), tr("gui.group.rejects.info"))
        tk.Label(group.body, text=tr("gui.reject_folder"), font=self.fonts.small, fg=D.secondary,
                 bg=D.panel).pack(anchor="w")
        self.reject_label = tk.Label(group.body, font=self.fonts.small, fg=D.label, bg=D.panel, anchor="w",
                                     justify="left")
        self.reject_label.pack(fill="x", pady=(self.px(2), self.px(8)))
        self._reject_tip = Tooltip(self.reject_label, "", self)
        row = tk.Frame(group.body, bg=D.panel)
        row.pack(fill="x")
        self.change_btn = ttk.Button(row, text=tr("gui.btn.change"), style="Dark.TButton",
                                     command=self._browse_reject)
        self.change_btn.pack(side="left")
        self.default_reject_btn = ttk.Button(row, text=tr("gui.btn.default_reject"), style="Dark.TButton",
                                             command=lambda: self._set_reject(None))
        self.default_reject_btn.pack(side="left", padx=(self.px(6), 0))
        self.restore_btn = ttk.Button(group.body, text=tr("gui.btn.restore"), style="Dark.TButton",
                                      command=self._restore)
        self.restore_btn.pack(anchor="w", pady=(self.px(6), 0))

        group = PanelGroup(panel, self, "organize", tr("gui.group.organize"), tr("gui.group.organize.info"))
        for key in ORGANIZE_KEYS:
            ParameterToggle(group.body, self, tr(f"gui.organize.{key}"), self.organize_vars[key]).pack(
                fill="x", pady=self.px(2))
        row = tk.Frame(group.body, bg=D.panel)
        row.pack(fill="x", pady=(self.px(8), 0))
        self.organize_btn = ttk.Button(row, text=tr("gui.btn.organize"), style="Dark.TButton", command=self._organize)
        self.organize_btn.pack(side="left")
        self.undo_organize_btn = ttk.Button(row, text=tr("gui.btn.undo_organize"), style="Dark.TButton",
                                            command=self._undo_organize)
        self.undo_organize_btn.pack(side="left", padx=(self.px(6), 0))
        tk.Frame(panel, bg=D.chrome, height=self.px(8)).pack()  # 最後一張卡片下面的留白

    def _build_canvas_area(self, body: tk.Frame) -> None:
        D = Darkroom
        self.rail = StepRail(body, self, [(key, tr(f"gui.tab.{key}")) for key in ("plot", "list", "details")],
                             lambda i: self.nb.select(i))
        self.rail.pack(side="left", fill="y")
        tk.Frame(body, bg=D.separator, width=1).pack(side="left", fill="y")
        area = tk.Frame(body, bg=D.list_bg)
        area.pack(side="left", fill="both", expand=True)

        # 還沒有結果時的畫面：星空、下一步的按鈕，量測時是進度環（內容見 _update_welcome）
        self.welcome = EmptySky(area, self, APP_NAME, "", tr("gui.menu.open"), self.ask_open)

        self.nb = ttk.Notebook(area, style="Dark.TNotebook")
        plot_tab = ttk.Frame(self.nb, style="Canvas.TFrame")
        self.nb.add(plot_tab, text=tr("gui.tab.plot"))
        self.fig = Figure(figsize=(10, 6), layout="constrained", facecolor=D.list_bg)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_tab)
        self.toolbar = DarkToolbar(self.canvas, plot_tab, self)
        self.toolbar.pack(side="bottom", fill="x")
        tk.Frame(plot_tab, bg=D.separator, height=1).pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().configure(bg=D.list_bg, highlightthickness=0)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._plot_clicked)
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self._tab_changed())

        list_tab = ttk.Frame(self.nb, style="Canvas.TFrame")
        self.nb.add(list_tab, text=tr("gui.tab.list"))
        top = tk.Frame(list_tab, bg=D.chrome)
        top.pack(fill="x")
        tk.Frame(list_tab, bg=D.separator, height=1).pack(fill="x")
        ParameterToggle(top, self, tr("gui.only_reject"), self.only_reject_var, bg=D.chrome).pack(
            side="left", padx=self.px(12), pady=self.px(6))
        self.override_btns = []
        for key, choice in (("gui.btn.clear_override", None), ("gui.btn.force_reject", "reject"),
                            ("gui.btn.force_keep", "keep")):
            btn = ttk.Button(top, text=tr(key), style="Dark.TButton",
                             command=lambda c=choice: self._set_override(c))
            btn.pack(side="right", padx=(0, self.px(12) if choice is None else self.px(6)))
            Tooltip(btn, tr("gui.override.help", shortcut=MULTI_SELECT_KEY), self)
            self.override_btns.append(btn)
        self.row_menu = self._dark_menu()
        for key, choice in (("gui.btn.force_keep", "keep"), ("gui.btn.force_reject", "reject"),
                            ("gui.btn.clear_override", None)):
            self.row_menu.add_command(label=tr(key), command=lambda c=choice: self._set_override(c))
        split = tk.Frame(list_tab, bg=D.list_bg)
        split.pack(fill="both", expand=True)
        self._build_preview_pane(split)
        table = tk.Frame(split, bg=D.list_bg)
        table.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=[c[0] for c in COLUMNS], show="headings", style="Dark.Treeview")
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, command=lambda k=key: self._sort_by(k))
            # 標題要放得下，含排序的箭頭
            width = max(self.px(width), self.fonts.ui.measure(tr(title) + " ▲") + self.px(12))
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("file", "reason"))
        self._show_sort()
        self.tree.tag_configure("reject", foreground=D.reject)
        # 右鍵：Windows / Linux 是 Button-3，macOS 觸控板是 Button-2 或 Control-點
        for sequence in ("<Button-3>", "<Button-2>", "<Control-Button-1>"):
            self.tree.bind(sequence, self._show_row_menu)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._selection_changed())
        # 快速挑片：K 強制保留、X 強制淘汰、A 改回自動
        for letter, choice in (("k", "keep"), ("x", "reject"), ("a", None)):
            for key in (letter, letter.upper()):
                self.tree.bind(f"<KeyPress-{key}>", lambda e, c=choice: self._key_override(e, c))
        ys = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview, style="Dark.Vertical.TScrollbar")
        xs = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview, style="Dark.Horizontal.TScrollbar")
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.list_empty = tk.Label(table, text=tr("gui.list.no_rejects"), font=self.fonts.ui, fg=D.secondary,
                                   bg=D.list_bg)
        self._selection_changed()

        details_tab = ttk.Frame(self.nb, style="Canvas.TFrame")
        self.nb.add(details_tab, text=tr("gui.tab.details"))
        self.summary_text = tk.Text(details_tab, wrap="word", relief="flat", bg=D.list_bg, fg=D.label,
                                    font=self.fonts.ui, padx=self.px(20), pady=self.px(14), highlightthickness=0,
                                    insertbackground=D.label, selectbackground=D.segment_on,
                                    selectforeground=D.label, spacing1=self.px(2), spacing3=self.px(2))
        self.summary_text.tag_configure("head", font=self.fonts.bold, foreground=D.accent, spacing1=self.px(12))
        self.summary_text.tag_configure("dim", foreground=D.secondary)
        self.summary_text.pack(fill="both", expand=True)
        self.summary_text.configure(state="disabled")

    def _dark_menu(self) -> tk.Menu:
        """右鍵選單、版號選單：跟著暗房配色（系統的選單是淺色的）。"""
        D = Darkroom
        return tk.Menu(self, tearoff=False, bg=D.group_header, fg=D.label, activebackground=D.hover,
                       activeforeground=D.label, selectcolor=D.label, font=self.fonts.ui, bd=0)

    def _version_menu(self) -> None:
        """按版號：要不要在開啟時檢查新版本、開下載頁面。"""
        menu = self._dark_menu()
        menu.add_checkbutton(label=tr("gui.menu.check_updates"), variable=self.update_check_var)
        menu.add_command(label=tr("gui.menu.releases"), command=lambda: webbrowser.open(update.RELEASES_URL))
        badge = self.version_badge
        try:
            menu.tk_popup(badge.winfo_rootx(), badge.winfo_rooty() + badge.winfo_height() + self.px(4))
        finally:
            menu.grab_release()

    def _tab_changed(self) -> None:
        self.rail.select(self.nb.index("current"))
        self._draw_plot()

    def _scroll_panel(self, event: tk.Event) -> None:
        """滑鼠在右側面板上時，滾輪捲動面板（其他地方的滾輪照原本的行為）。"""
        canvas = self.panel_canvas
        if not canvas.winfo_exists():
            return
        widget = event.widget if isinstance(event.widget, tk.Misc) else None
        if widget is None or not str(widget).startswith(str(canvas)):
            return
        if canvas.yview() == (0.0, 1.0):
            return
        # Windows 一格是 120，macOS 是 ±1 起跳的小數字
        steps = -int(event.delta / 120) if abs(event.delta) >= 120 else -event.delta
        canvas.yview_scroll(steps, "units")

    # ------------------------------------------------------------------ 預覽

    def _build_preview_pane(self, parent: tk.Widget) -> None:
        D = Darkroom
        pane = tk.Frame(parent, bg=D.list_bg, width=self.px(440))
        pane.pack(side="right", fill="y")
        pane.pack_propagate(False)
        tk.Frame(parent, bg=D.separator, width=1).pack(side="right", fill="y")
        self.preview_pane = pane
        # 視窗窄的時候預覽區縮小一點，清單才看得到檔名以外的欄位
        parent.bind("<Configure>", lambda e: pane.configure(
            width=max(self.px(340), min(self.px(440), round(e.width * 0.5)))))
        pane.bind("<Configure>", lambda _e: self._preview_resized())
        # 完整檔名（清單裡省略了共同的開頭），太長就換行
        self.preview_title = tk.Label(pane, font=self.fonts.small, fg=D.label, bg=D.list_bg, anchor="w",
                                      justify="left")
        self.preview_title.pack(fill="x", padx=self.px(10), pady=(self.px(8), 0))
        self.preview_sky = tk.Label(pane, font=self.fonts.small, fg=D.secondary, bg=D.list_bg, anchor="w")
        self.preview_sky.pack(fill="x", padx=self.px(10), pady=(0, self.px(4)))
        Segmented(pane, self, [("preview", tr("gui.pane.preview")), ("info", tr("gui.pane.info")),
                               ("hist", tr("gui.pane.hist")), ("field", tr("gui.pane.field"))], self.pane_var,
                  stretch=True).pack(fill="x", padx=self.px(10), pady=(self.px(2), self.px(8)))
        self.pane_frames = {key: tk.Frame(pane, bg=D.list_bg) for key in ("preview", "info", "hist", "field")}

        page = self.pane_frames["preview"]
        self.preview_thumb = tk.Canvas(page, bg=D.list_bg, highlightthickness=0, bd=0)
        self.preview_thumb.pack(padx=self.px(10))
        for sequence in ("<Button-1>", "<B1-Motion>"):
            self.preview_thumb.bind(sequence, self._move_closeup)
        self.preview_caption = tk.Label(page, font=self.fonts.small, fg=D.secondary, bg=D.list_bg, anchor="w")
        self.preview_caption.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(4)))
        self.preview_closeup = tk.Label(page, bg=D.list_bg, bd=0)
        self.preview_closeup.pack(padx=self.px(10))
        page.bind("<Configure>", lambda _e: self._show_closeup())  # 放大圖填滿剩下的高度

        # 資訊：唯讀的文字，標籤在左、值在右（用 Tab 對齊）
        page = self.pane_frames["info"]
        self.info_text = tk.Text(page, wrap="word", relief="flat", bg=D.list_bg, fg=D.label, font=self.fonts.small,
                                 padx=self.px(10), pady=self.px(2), highlightthickness=0, cursor="arrow",
                                 tabs=(self.px(96),), spacing1=self.px(1), spacing3=self.px(1))
        self.info_text.tag_configure("head", font=self.fonts.bold, foreground=D.label, spacing1=self.px(4))
        self.info_text.tag_configure("dim", foreground=D.secondary)
        self.info_text.tag_configure("bad", foreground=D.reject)
        self.info_text.tag_configure("row", lmargin2=self.px(96))  # 值太長換行時對齊值，不要跑到標籤下面
        self.info_text.pack(fill="both", expand=True)
        self.info_text.configure(state="disabled")

        # 直方圖：這一張照片的；上面切換拉伸後／拉伸前、分色／亮度，下面列每個通道的數字
        page = self.pane_frames["hist"]
        row = tk.Frame(page, bg=D.list_bg)
        row.pack(fill="x", padx=self.px(10))
        Segmented(row, self, [("stretched", tr("gui.hist.stretched")), ("linear", tr("gui.hist.linear"))],
                  self.hist_stretch_var).pack(side="left")
        Segmented(row, self, [("rgb", tr("gui.hist.rgb")), ("lum", tr("gui.hist.lum"))],
                  self.hist_channel_var).pack(side="right")
        self.hist_stats = tk.Text(page, height=6, wrap="none", relief="flat", bg=D.list_bg, fg=D.label,
                                  font=self.fonts.mono, padx=self.px(10), highlightthickness=0, cursor="arrow")
        self.hist_stats.tag_configure("dim", foreground=D.secondary, font=self.fonts.small)
        self.hist_stats.pack(side="bottom", fill="x", pady=(0, self.px(6)))
        self.hist_stats.configure(state="disabled")
        self.hist_fig = Figure(figsize=(4.2, 3.6), facecolor=D.list_bg)
        self.hist_canvas = FigureCanvasTkAgg(self.hist_fig, master=page)
        self.hist_canvas.get_tk_widget().configure(bg=D.list_bg, highlightthickness=0)
        self.hist_canvas.get_tk_widget().pack(fill="both", expand=True, padx=self.px(4), pady=(self.px(4), 0))

        # 像場：實際照片的九宮格（每格標星點大小）或像場四邊形，下面是傾斜、場曲的數字
        page = self.pane_frames["field"]
        row = tk.Frame(page, bg=D.list_bg)
        row.pack(fill="x", padx=self.px(10))
        Segmented(row, self, [("single", tr("field.single")),
                              ("average", tr("field.average", n=FIELD_AVERAGE_FRAMES))],
                  self.field_mode_var).pack(side="left")
        Segmented(row, self, [("grid", tr("field.view.grid")), ("quad", tr("field.view.quad"))],
                  self.field_view_var).pack(side="right")
        self.field_text = tk.Text(page, height=11, wrap="word", relief="flat", bg=D.list_bg, fg=D.label,
                                  font=self.fonts.small, padx=self.px(10), highlightthickness=0, cursor="arrow",
                                  tabs=(self.px(96),))
        # 中文說明逐字換行：照空格斷的話，數字、英文前後會提早換行，變得很碎
        self.field_text.tag_configure("dim", foreground=D.secondary,
                                      wrap="char" if get_language() == "zh" else "word")
        self.field_text.tag_configure("bad", foreground=D.reject)
        self.field_text.tag_configure("row", lmargin2=self.px(96))
        self.field_text.bind("<Configure>", lambda _e: self._fit_field_text())
        self.field_text.pack(side="bottom", fill="x", pady=(0, self.px(6)))
        self.field_text.configure(state="disabled")
        self.field_fig = Figure(figsize=(4.2, 4.2), facecolor=D.list_bg)
        self.field_canvas = FigureCanvasTkAgg(self.field_fig, master=page)
        self.field_canvas.get_tk_widget().configure(bg=D.list_bg, highlightthickness=0)
        self.field_canvas.get_tk_widget().pack(fill="both", expand=True, padx=self.px(4), pady=(self.px(4), 0))
        self._clear_preview(tr("gui.preview.hint"))
        self._show_pane()

    def _hist_option_changed(self) -> None:
        save_settings(hist_stretch=self.hist_stretch_var.get(), hist_channels=self.hist_channel_var.get())
        self._refresh_detail()

    def _field_mode_changed(self) -> None:
        save_settings(field_mode=self.field_mode_var.get(), field_view=self.field_view_var.get())
        self._refresh_detail()

    def _field_targets(self, key: str | None) -> tuple[str, list[str]] | None:
        """像場要量哪幾張：(快取代號, [片的代號…])。單張是選到的那張；平均是分數最高的幾張保留片。"""
        if self.field_mode_var.get() != "average":
            return (key, [key]) if key else None
        if self.selection is None:
            return None
        folder = self._folder()
        kept = sorted((d for d in self.selection.decisions if d.keep and d.score is not None),
                      key=lambda d: -d.score)[:FIELD_AVERAGE_FRAMES]
        keys = [frame_key(d.metrics.file, folder) for d in kept]
        return ("avg:" + "|".join(keys), keys) if keys else None

    def _show_field(self, key: str | None) -> None:
        """「像場」頁：量過就畫出來，還沒量就在背景量（單張幾秒，平均要多等一下）。"""
        targets = self._field_targets(key)
        result, message = None, tr("gui.preview.hint")
        if targets is None and self.field_mode_var.get() == "average":
            message = tr("field.no_frames")
        elif targets is not None:
            cache_key, keys = targets
            result = self._field_cache.get(cache_key)
            if isinstance(result, str):  # 量測失敗的訊息
                result, message = None, result
            elif result is None:
                message = tr("field.measuring")
                if cache_key not in self._field_running:
                    self._start_field(cache_key, keys)
        view = self.field_view_var.get()
        draw_field(self.field_fig, result, message, view)
        self.field_canvas.draw_idle()
        self._write(self.field_text, field_lines(result, view))
        self._fit_field_text()

    def _fit_field_text(self) -> None:
        """說明有幾行就留幾行的高度（窄的時候會多換幾行），最後面的提醒才不會被切掉；其他空間都給圖。"""
        text = self.field_text
        if text.winfo_width() < self.px(100):  # 還沒排版
            return
        lines = int(text.tk.call(text, "count", "-update", "-displaylines", "1.0", "end-1c"))
        height = min(16, max(9, lines))
        if height != int(text.cget("height")):
            text.configure(height=height)

    @staticmethod
    def _write(text: tk.Text, lines: list[tuple[str, str]]) -> None:
        """換掉唯讀文字框的內容；「標籤\t值」的那幾行加上 row 樣式。"""
        text.configure(state="normal")
        text.delete("1.0", "end")
        for line, tag in lines:
            text.insert("end", line, ("row", tag) if "\t" in line else tag)
        text.configure(state="disabled")

    def _start_field(self, cache_key: str, keys: list[str]) -> None:
        paths = [self._current_path(k) for k in keys]
        paths = [p for p in paths if p is not None]
        if not paths:
            self._field_cache[cache_key] = tr("gui.preview.missing")
            return
        self._field_running.add(cache_key)

        def work() -> None:
            try:
                results = [analyze_frame(p) for p in paths]
                self.events.put(("field", cache_key, results[0] if len(results) == 1 and not
                                 cache_key.startswith("avg:") else combine(results)))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("field", cache_key, tr("field.failed", error=exc)))

        threading.Thread(target=work, daemon=True).start()

    def _pane_changed(self) -> None:
        save_settings(preview_pane=self.pane_var.get())
        self._show_pane()

    def _show_pane(self) -> None:
        """預覽區只顯示選到的那一頁；資訊和直方圖切過去時才產生內容。"""
        current = self.pane_var.get() if self.pane_var.get() in self.pane_frames else "preview"
        for key, frame in self.pane_frames.items():
            if key == current:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        self._refresh_detail()

    def _decision(self, key: str):
        folder = self._folder()
        if self.selection is None:
            return None
        return next((d for d in self.selection.decisions if frame_key(d.metrics.file, folder) == key), None)

    def _refresh_detail(self) -> None:
        """更新「資訊」或「直方圖」頁（看得到的那一頁）。"""
        pane = self.pane_var.get()
        if pane not in ("info", "hist", "field"):
            return
        key = self._preview_name
        if pane == "field":
            self._show_field(key)
            return
        d = self._decision(key) if key else None
        sel = self.selection
        group = [x for x in sel.decisions if x.group == d.group] if d is not None and sel is not None else []
        result = sel.results.get(d.group) if d is not None and sel is not None else None
        threshold = sel.thresholds.get(d.group) if d is not None and sel is not None else None
        preview = self._previews.get(key) if key else None
        if pane == "info":
            lines = [(tr("gui.preview.hint"), "dim")]
            if d is not None:
                weights = self._weights() or {}
                total = sum(weights.values()) or 1.0
                lines = info_lines(d, result, {m: w / total for m, w in weights.items()}, group, preview,
                                   self._sky_text(key), threshold)
            self._write(self.info_text, lines)
        else:
            draw_histogram(self.hist_fig, preview if key else None, stretched=self.hist_stretch_var.get() != "linear",
                           luminance=self.hist_channel_var.get() == "lum")
            self.hist_canvas.draw_idle()
            self._write(self.hist_stats, histogram_stats(preview))

    def _schedule_preview(self) -> None:
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(120, self._load_preview)

    def _current_path(self, key: str) -> Path | None:
        """這張片（key 是相對於開啟資料夾的路徑）現在在哪：還在 light 資料夾，或已經被搬到淘汰片資料夾。"""
        folder = self._folder()
        if folder is None:
            return None
        home = folder / key
        if home.exists():
            return home
        moved = read_move_log(reject_dir_for(home.parent, folder, self._reject_dir(), self._recursive()))
        target = moved.get(home.resolve())
        return target if target is not None and target.exists() else None

    def _load_preview(self) -> None:
        self._preview_job = None
        selected = self.tree.selection()
        if not selected:  # 只看淘汰片而清單空了：右邊留著剛才那一張，判定換成新的
            self._refresh_detail()
            return
        name = selected[0]
        self._preview_name = name
        folder, slash, file = name.rpartition("/")
        title = f"{folder}/\n{file}" if slash else file
        self.preview_title.configure(text=title.replace(" ", "\u00a0"))  # 換行時排滿一行，不要只在空格斷
        self.preview_sky.configure(text=self._sky_text(name))
        self._refresh_detail()
        if name in self._previews:
            self._previews.move_to_end(name)
            self._show_preview()
            return
        path = self._current_path(name)
        if path is None:
            self._clear_preview(tr("gui.preview.missing"))
            return
        self._clear_preview(tr("gui.preview.loading"))

        def work() -> None:
            try:
                self.events.put(("preview", name, make_preview(path)))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("preview_error", name, str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _sky_text(self, key: str) -> str:
        """拍攝當下的天空，一行字；header 沒有座標、地點時是空的。"""
        folder = self._folder()
        m = next((d.metrics for d in self.selection.decisions if frame_key(d.metrics.file, folder) == key), None) \
            if self.selection else None
        if m is None or m.altitude is None:
            return ""
        illum = (m.moon_illum or 0) * 100
        if m.moon_alt is not None and m.moon_alt > 0:
            return tr("gui.preview.sky_moon_up", alt=m.altitude, moon=m.moon_alt, illum=illum, sep=m.moon_sep or 0)
        return tr("gui.preview.sky_moon_down", alt=m.altitude, illum=illum)

    def _clear_preview(self, text: str) -> None:
        """沒有預覽可以看：畫一個空的取景框，說明寫在裡面。"""
        D, px = Darkroom, self.px
        w = self._fit_preview_width()
        h = w * 2 // 3
        self._preview_message = text
        if self._viewfinder is None or self._viewfinder.width() != w:
            def draw(d, k: int) -> None:
                m, cx, cy, r = px(4) * k, w * k / 2, h * k * 0.42, px(26) * k
                corner_brackets(d, (m, m, w * k - m, h * k - m), px(18) * k, D.separator_strong, k)
                d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=D.separator_strong, width=k)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    d.line((cx + dx * r * 0.55, cy + dy * r * 0.55, cx + dx * r * 1.4, cy + dy * r * 1.4),
                           fill=D.separator_strong, width=k)

            self._viewfinder = smooth(self, w, h, D.list_bg, draw)
        thumb = self.preview_thumb
        thumb.delete("all")
        thumb.configure(cursor="arrow", height=h)
        thumb.create_image(0, 0, image=self._viewfinder, anchor="nw")
        thumb.create_text(w / 2, h * 0.66, text=text, font=self.fonts.small, fill=D.secondary, anchor="n",
                          justify="center", width=w - px(60))
        self._thumb_image = None
        self.preview_closeup.configure(image="")
        self.preview_caption.configure(text="")

    def _preview_width(self) -> int:
        return max(self.px(200), self.preview_pane.winfo_width() - self.px(20))

    def _fit_preview_width(self) -> int:
        """縮圖、標題、直方圖下面的數字表照預覽區現在的寬度排；回傳這個寬度。"""
        width = self._preview_shown = self._preview_width()
        self.preview_thumb.configure(width=width)
        self.preview_title.configure(wraplength=width - self.px(8))  # 扣掉標籤自己的邊，不然最後一個字會被切到
        self.hist_stats.configure(tabs=tuple(v for x in (0.31, 0.51, 0.71, 0.96) for v in (round(width * x), "right")))
        return width

    def _preview_resized(self) -> None:
        if self._preview_width() == self._preview_shown:
            return
        if self._thumb_image is None:
            self._clear_preview(self._preview_message)
        else:
            self._show_preview()

    def _show_preview(self) -> None:
        preview = self._previews.get(self._preview_name or "")
        if preview is None:
            return
        width = self._fit_preview_width()
        thumb = thumbnail(preview, width, self.px(300))
        self._thumb_image = ImageTk.PhotoImage(thumb, master=self.root)
        canvas = self.preview_thumb
        canvas.delete("all")
        canvas.configure(cursor="crosshair", height=thumb.height)
        canvas.create_image((width - thumb.width) // 2, 0, image=self._thumb_image, anchor="nw")
        canvas.create_rectangle(0, 0, 0, 0, outline=Darkroom.accent, width=max(1, self.px(1)), tags="marker")
        self.preview_caption.configure(text=tr("gui.preview.closeup"))
        self._show_closeup()

    def _show_closeup(self) -> None:
        """縮圖下面的放大圖，填滿剩下的高度；縮圖上的框標出放大的是哪一塊。"""
        preview, thumb = self._previews.get(self._preview_name or ""), self._thumb_image
        if preview is None or thumb is None:
            return
        width = self._preview_width()
        room = self.pane_frames["preview"].winfo_height() - self.preview_closeup.winfo_y() - self.px(10)
        across = max(40, width // 2)
        down = max(40, min(width, room) // 2) if room > 1 else across
        self._closeup_image = ImageTk.PhotoImage(closeup(preview, *self._preview_center, across, 2, down),
                                                 master=self.root)
        self.preview_closeup.configure(image=self._closeup_image)
        x0, y0, x1, y1 = closeup_box(preview, *self._preview_center, across, down)
        w, h = thumb.width(), thumb.height()
        left = (self._preview_shown - w) // 2
        self.preview_thumb.coords("marker", left + x0 * w, y0 * h, left + x1 * w - 1, y1 * h - 1)

    def _move_closeup(self, event: tk.Event) -> None:
        """在縮圖上點一下或拖曳：放大圖換到那個位置。"""
        image = self._thumb_image
        if image is None or self._preview_name not in self._previews:
            return
        x = (event.x - (self._preview_shown - image.width()) // 2) / image.width()
        y = event.y / image.height()
        self._preview_center = (min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))
        self._show_closeup()

    # ------------------------------------------------------------------ 說明氣泡

    def show_popover(self, owner: tk.Widget, text: str) -> None:
        D = Darkroom
        self.close_popover()
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.configure(bg=D.separator_strong)
        tk.Label(top, text=text, font=self.fonts.ui, fg=D.label, bg=D.group_header, justify="left",
                 wraplength=self.px(360), padx=self.px(16), pady=self.px(14)).pack(padx=1, pady=1)
        top.update_idletasks()
        # 面板在右邊，說明往左邊開
        x = owner.winfo_rootx() - top.winfo_reqwidth() - self.px(8)
        bottom = self.root.winfo_rooty() + self.root.winfo_height()
        y = min(owner.winfo_rooty() - self.px(6), bottom - top.winfo_reqheight() - self.px(8))  # 不超出視窗下緣
        top.geometry(f"+{max(x, self.root.winfo_rootx())}+{max(y, self.root.winfo_rooty())}")
        self.popover, self.popover_owner = top, owner

    def close_popover(self) -> None:
        if self.popover is not None:
            try:
                self.popover.destroy()
            except tk.TclError:
                pass
        self.popover, self.popover_owner = None, None

    def _maybe_close_popover(self, event: tk.Event) -> None:
        if self.popover is None or event.widget is self.popover_owner:
            return
        if str(event.widget).startswith(str(self.popover)):
            return
        self.close_popover()

    # ------------------------------------------------------------------ 語言

    def _set_language(self, lang: str) -> None:
        self.lang_var.set(lang)

    def _language_clicked(self) -> None:
        lang = self.lang_var.get()
        if lang not in LANGUAGES or lang == get_language():
            return
        if self.is_busy():  # 量測中不換：重建介面會打斷進度顯示
            self.lang_var.set(get_language())
            return
        if self.on_language is not None:
            self.on_language(lang)
        else:
            set_language(lang)
            save_settings(language=lang)
            self.rebuild()

    def rebuild(self) -> None:
        """照目前語言重建自己的介面，已經量好的結果、設定都保留，也留在原本那一頁、選著原本那一張。"""
        if self.lang_var.get() != get_language():
            self.lang_var.set(get_language())
        self.close_popover()
        page, selected = self.nb.index("current"), self.tree.selection()
        for child in self.winfo_children():
            child.destroy()
        self._file_width, self._exposure_rows = 0, []
        self._viewfinder = self._thumb_image = None
        self._build()
        self.nb.select(page)
        self.rail.select(page)
        if self.frames:
            self._apply()
        self._refresh_all()
        self.tree.selection_set([key for key in selected if self.tree.exists(key)])
        # Mac：在已經顯示的視窗裡重建，Canvas 裡的面板要等整個畫面排完再排一次才會畫出來，不然整片空白
        self.update_idletasks()
        self._relayout_panel()

    # ------------------------------------------------------------------ 狀態

    def _status(self, fn: Callable[[], str]) -> None:
        self._status_fn = fn
        self.status_var.set(fn())

    def _folder(self) -> Path | None:
        text = self.folder_var.get().strip().strip('"')
        return Path(text) if text else None

    def _reject_dir(self) -> Path | None:
        """自訂的淘汰片資料夾；沒自訂時，只開一層是 <資料夾>/rejected，子資料夾模式是 None（各資料夾裡的 rejected）。"""
        folder = self._folder()
        text = self.reject_var.get().strip().strip('"')
        if text:
            return Path(text)
        if self._recursive():
            return None
        return folder / REJECT_DIR_NAME if folder else None

    def _recursive(self) -> bool:
        """包含子資料夾：淘汰片預設搬到每張自己所在資料夾的 rejected；自訂時照子資料夾結構放進去。"""
        return bool(self.recursive_var.get())

    def is_busy(self) -> bool:
        """有量測在跑（關閉視窗前要詢問）。"""
        return self.worker is not None and self.worker.is_alive()

    # ------------------------------------------------------------------ 新版本

    def check_for_updates(self) -> None:
        """有沒有新版：先用上次查到的結果顯示，一天沒查過才在背景連 GitHub（沒網路就算了）。
        獨立版的 main() 開窗後呼叫；嵌在別的程式裡時由外面決定要不要呼叫。"""
        st = load_settings()
        if not update.enabled(st):
            self._show_update(None)
            return
        self._show_update(update.newer(update.cached(st)))
        if update.due(st):
            events = self.events

            def work() -> None:
                try:
                    events.put(("update", update.fetch_latest()))
                except Exception:  # noqa: BLE001  沒網路、被擋、格式不對：不打擾使用者
                    pass

            threading.Thread(target=work, daemon=True).start()

    def set_update_check(self, on: bool) -> None:
        save_settings(check_updates=bool(on))
        if on:
            self.check_for_updates()
        else:
            self._show_update(None)

    def _show_update(self, info: update.Update | None) -> None:
        self.update_info = info
        if not hasattr(self, "update_badge"):
            return
        if info is None:
            self.update_badge.pack_forget()
        else:
            self.update_label.configure(text=tr("gui.update.badge", version=info.version))
            self._update_tooltip.text = tr("gui.update.help", version=info.version, current=__version__,
                                           file=info.file or tr("gui.update.page"))
            self.update_badge.pack(side="left", padx=(self.px(5), 0))

    def open_update(self) -> None:
        if self.update_info is not None:
            webbrowser.open(self.update_info.url)

    def _refresh_all(self) -> None:
        """依目前狀態更新所有跟語言、資料有關的顯示。"""
        self.status_var.set(self._status_fn())
        self._update_buttons()
        self._update_method_state()
        self._update_weight_view()
        self._update_result_view()

    def _update_buttons(self) -> None:
        busy = self.is_busy()
        folder = self._folder()
        has_folder = folder is not None and folder.is_dir()
        idle = "disabled" if busy else "!disabled"
        self.open_btn.state([idle])
        if busy:
            self.measure_btn.configure(text=tr("gui.btn.stop"))
            self.measure_btn.state(["!disabled"])
        else:
            self.measure_btn.configure(text=tr("gui.btn.remeasure") if self.frames else tr("gui.btn.measure"))
            self.measure_btn.state(["!disabled" if has_folder else "disabled"])
        self.move_btn.state([idle if self.selection is not None else "disabled"])
        has_report = has_folder and (folder / REPORT_NAME).is_file()
        self.load_btn.state([idle if has_report else "disabled"])
        self.new_btn.state([idle if has_folder and self.frames else "disabled"])
        self.restore_btn.state([idle if has_folder else "disabled"])
        self.change_btn.state([idle if has_folder else "disabled"])
        custom = self.reject_var.get().strip()
        self.default_reject_btn.state([idle if has_folder and custom else "disabled"])
        self.organize_btn.state([idle if self.frames and has_folder else "disabled"])
        self.undo_organize_btn.state([idle if has_folder and (folder / ORGANIZE_LOG).is_file() else "disabled"])

        D = Darkroom
        self._show_folder()
        reject_dir = self._reject_dir()
        if self._recursive():
            self.reject_label.configure(text=f"{_short_path(custom)}\n{tr('gui.reject_mirror')}" if custom
                                        else tr("gui.reject_each"))
        else:
            self.reject_label.configure(text=_short_path(str(reject_dir)) if reject_dir else "—")
        self._reject_tip.text = custom or str(reject_dir or "")  # 上面的路徑可能省略了中間
        if busy:
            self.status_dot.pack_forget()
            self.progress.pack(side="left")
        else:
            self.progress.pack_forget()
            self.status_dot.pack(side="left")
            self.status_dot.delete("all")
            color = D.success if self.selection is not None else D.secondary
            self.status_dot.create_oval(0, 0, self.px(6), self.px(6), fill=color, outline=color)
        self.rail.set_enabled(self.selection is not None, tr("gui.rail.locked"))
        self._update_welcome()

    def _update_welcome(self) -> None:
        """還沒有結果時的畫面：依做到哪一步換說明和按鈕（開啟資料夾 → 量測 → 進度與停止）。"""
        if self.selection is not None:
            return
        if self.is_busy():
            i, n, eta = self._progress
            share = i / n if n else 0.0
            self.welcome.show(f"{int(share * 100)}%", tr("gui.welcome.progress", i=i, n=n) + self._eta_text(i, n, eta),
                              tr("gui.btn.stop"), self._stop, progress=share)
        elif self._found:
            self.welcome.show(APP_NAME, tr("gui.welcome.ready", n=self._found), tr("gui.btn.measure"),
                              self._start_measure)
        else:
            self.welcome.show(APP_NAME, f"{APP_SUBTITLE}\n{tr('gui.welcome.hint')}", tr("gui.menu.open"),
                              self.ask_open)

    def _weights(self) -> dict[str, float] | None:
        """目前的權重（相對值）；讀不到或全部是 0 時回傳 None。"""
        try:
            weights = {m: max(0.0, float(var.get())) for m, var in self.weight_vars.items()}
        except (tk.TclError, ValueError):
            return None
        return weights if sum(weights.values()) > 0 else None

    def _weights_are_recommended(self, weights: dict[str, float]) -> bool:
        total = sum(weights.values())
        return all(abs(weights[m] / total - DEFAULT_WEIGHTS[m]) < 0.005 for m in METRICS)

    def _weight_share_text(self, metric: str) -> str:
        weights = self._weights()
        return f"{weights[metric] / sum(weights.values()) * 100:.0f}%" if weights else "—"

    def _weight_share_number(self, metric: str) -> str:
        weights = self._weights()
        return f"{weights[metric] / sum(weights.values()) * 100:.0f}" if weights else ""

    def _set_weight_share(self, metric: str, pct: float) -> None:
        """在權重滑桿上直接打百分比：調這一項讓它佔 pct%，其他幾項維持彼此的比例。"""
        pct = min(max(pct, 0.0), 100.0)
        try:
            weights = {m: max(0.0, float(var.get())) for m, var in self.weight_vars.items()}
        except (tk.TclError, ValueError):
            return
        others = sum(w for m, w in weights.items() if m != metric)
        if pct >= 100:
            weights = {m: 100.0 if m == metric else 0.0 for m in weights}
        elif others <= 0:
            weights[metric] = 100.0 if pct > 0 else 0.0
        else:
            weights[metric] = pct / (100 - pct) * others
        peak = max(weights.values())
        if peak > 100:  # 滑桿最多 100：整組等比例縮小，百分比不變
            weights = {m: w * 100 / peak for m, w in weights.items()}
        for m, w in weights.items():
            self.weight_vars[m].set(round(w, 2))

    def _update_weight_view(self) -> None:
        """每個滑桿右邊顯示換算後的百分比，上面標示建議 / 自訂。"""
        weights = self._weights()
        for m, slider in self.weight_sliders.items():
            slider.value.configure(text=self._weight_share_text(m))
        recommended = weights is not None and self._weights_are_recommended(weights)
        self.weight_badge.configure(
            text=tr("gui.weights.recommended") if recommended else tr("gui.weights.custom"),
            fg=Darkroom.accent if recommended else Darkroom.beta)
        self.reset_weights_btn.state(["disabled" if recommended else "!disabled"])

    def _reset_weights(self) -> None:
        for m, var in self.weight_vars.items():
            var.set(DEFAULT_WEIGHTS[m] * 100)

    def _update_method_state(self) -> None:
        method = self.method_var.get()
        for key, slider in self.sliders.items():
            if key == method:
                slider.pack(fill="x")
            else:
                slider.pack_forget()

    def _update_result_view(self) -> None:
        """有結果顯示分頁，沒有就顯示歡迎畫面。"""
        if self.selection is not None:
            self.welcome.pack_forget()
            self.nb.pack(fill="both", expand=True)
        else:
            self.nb.pack_forget()
            self.welcome.pack(fill="both", expand=True)
            for row in self.metrics.values():
                row.set("—")
            self.gauge.set(None, 0)
            for child in self.exposure_rows.winfo_children():
                child.destroy()
            self._exposure_rows = []
            self.summary_var.set("")

    # ------------------------------------------------------------------ 資料夾

    def _browse_folder(self) -> None:
        if self.is_busy():
            return
        initial = self._folder()
        path = filedialog.askdirectory(title=tr("gui.pick_folder"),
                                       initialdir=str(initial) if initial and initial.is_dir() else None)
        if path:
            self._set_folder(Path(path))

    def _browse_reject(self) -> None:
        path = filedialog.askdirectory(title=tr("gui.pick_reject"))
        if path:
            self._set_reject(Path(path))

    def _set_reject(self, path: Path | None) -> None:
        """自訂淘汰片資料夾（None 改回預設）；每個資料夾分開記住，下次開同一個資料夾才找得到搬過去的片。"""
        self.reject_var.set(str(path) if path else "")
        folder = self._folder()
        if folder is not None:
            saved = section(load_settings(), "reject_dirs")
            if path:
                saved[str(folder.resolve())] = str(path)
            else:
                saved.pop(str(folder.resolve()), None)
            save_settings(reject_dirs=saved)
        self._update_buttons()

    def open_folder(self, path: str | Path) -> None:
        """開檔入口：開啟放 light frames 的資料夾（拖一張影像進來也行）。"""
        self._set_folder(Path(path))

    def ask_open(self) -> None:
        """選單「開啟資料夾…」與快捷鍵：跳出選資料夾的對話框。"""
        self._browse_folder()

    def _set_folder(self, folder: Path, recursive: bool | None = None) -> None:
        """開啟資料夾。recursive=None 時自動判斷要不要包含子資料夾。"""
        self._flush_report()  # 上一個資料夾剛改的手動決定
        if folder.is_file() and is_image(folder):
            folder = folder.parent  # 拖一張 FITS 進來也行
        if recursive is None:
            # 報表是子資料夾模式存的、而且那些子資料夾還在；檔案被搬回同一層時照資料夾現在的樣子判斷
            recursive = folder.is_dir() and (report_subfolders(folder / REPORT_NAME, folder) or should_recurse(folder))
        self._setting_folder = True
        try:
            self.recursive_var.set(recursive)
        finally:
            self._setting_folder = False
        self.watch_var.set(False)  # 換資料夾就停止監看，要監看新的資料夾再自己打開
        self.folder_var.set(str(folder))
        saved = section(load_settings(), "reject_dirs").get(str(folder.resolve())) if folder.is_dir() else None
        self.reject_var.set(saved if isinstance(saved, str) else "")
        self.frames, self.selection = [], None
        self.overrides = read_overrides(folder / REPORT_NAME) if folder.is_dir() else {}
        self._previews.clear()
        self._field_cache.clear()
        self._preview_name = None
        self._clear_preview(tr("gui.preview.hint"))
        self._fill_table()
        self._set_summary_text([])
        self.preview_title.configure(text="")
        self.preview_sky.configure(text="")
        self._found = 0
        if not folder.is_dir():
            self._status(lambda: tr("gui.status.no_folder", folder=folder))
        elif (folder / REPORT_NAME).is_file():
            self._load_report()
            if self.selection is None:  # 報表讀不懂，或一張都對不上：還是可以重新量測
                self._found = len(collect_files(folder, self._reject_dir(), recursive)[0])
        else:
            files, home_of = collect_files(folder, self._reject_dir(), recursive)
            self._found = n = len(files)
            k = len({Path(home_of.get(str(p), p)).resolve().parent for p in files})
            if recursive and n:
                self._status(lambda: tr("gui.status.found_dirs", n=n, k=k))
            else:
                self._status(lambda: tr("gui.status.found", n=n) if n else tr("gui.status.no_fits"))
        self._update_result_view()
        self._update_buttons()

    def _recursive_changed(self) -> None:
        """使用者切換「包含子資料夾」：檔案範圍變了，照新的範圍重新開一次同一個資料夾。"""
        folder = self._folder()
        if self._setting_folder or folder is None:
            return
        if self.is_busy():  # 量測中不能換範圍，開關切回去
            self._setting_folder = True
            try:
                self.recursive_var.set(not self._recursive())
            finally:
                self._setting_folder = False
            return
        self._set_folder(folder, self._recursive())

    def _load_report(self) -> None:
        self._flush_report()
        folder, reject_dir = self._folder(), self._reject_dir()
        if folder is None:
            return
        try:
            frames = read_csv(folder / REPORT_NAME, folder)
            files, home_of = collect_files(folder, reject_dir, self._recursive())
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, tr("gui.err.load", error=exc))
            return
        # 已經不在資料夾（也不在淘汰片資料夾）的就不算進來，免得影響整批的統計；
        # 路徑對不上的（檔案被搬動過）用檔名認回，手動覆寫也換到新位置
        kept, renamed = match_frames(frames, files, home_of, folder)
        n_new, n_renamed = len(files) - len(kept), len(renamed)
        if renamed:
            self.overrides = {renamed.get(k, k): v for k, v in self.overrides.items()}
        self.frames = kept
        self._apply()
        if renamed:
            self._save_report()  # 報表改寫成新的位置
        self._status(lambda: tr("gui.status.loaded", n=len(kept))
                     + (tr("gui.status.loaded_renamed", n=n_renamed) if n_renamed else "")
                     + (tr("gui.status.loaded_new", n=n_new) if n_new else ""))
        self._update_buttons()

    # ------------------------------------------------------------------ 量測

    def _measure_or_stop(self) -> None:
        if self.is_busy():
            self._stop()
        else:
            self._start_measure()

    def _start_measure(self) -> None:
        folder, reject_dir = self._folder(), self._reject_dir()
        if folder is None or not folder.is_dir():
            messagebox.showwarning(APP_NAME, tr("gui.warn.pick_folder"))
            return
        files, home_of = collect_files(folder, reject_dir, self._recursive())
        if not files:
            messagebox.showwarning(APP_NAME, tr("gui.status.no_fits"))
            return
        n, k = len(files), len(home_of)
        self._status(lambda: tr("gui.status.measuring", n=n,
                                extra=tr("gui.status.includes_rejected", n=k) if k else ""))
        self._run_measure(files, home_of, "measured")

    def _measure_new(self) -> None:
        """只量測還沒有結果的檔案（新拍的、上次按停止沒量完的），量完加進現有的結果、整批重算門檻。"""
        folder = self._folder()
        if folder is None or not folder.is_dir() or self.is_busy():
            return
        files, home_of = collect_files(folder, self._reject_dir(), self._recursive())
        known = {frame_key(f.file, folder) for f in self.frames}
        new = [p for p in files if frame_key(home_of.get(str(p), p), folder) not in known]
        if not new:
            messagebox.showinfo(APP_NAME, tr("gui.measure_new.nothing"))
            return
        n = len(new)
        self._status(lambda: tr("gui.status.measuring", n=n, extra=""))
        self._run_measure(new, home_of, "added")

    def _workers(self) -> int:
        try:
            return max(1, int(float(self.workers_var.get())))
        except (tk.TclError, ValueError):
            return default_workers()

    def _run_measure(self, files: list[Path], home_of: dict[str, str], kind: str) -> None:
        """在背景量測，量完送出 (kind, 結果)：measured 是整批重量，watched 是監看到的新檔案。"""
        self.cancel.clear()
        self._single_note = False
        self._progress = (0, len(files), 0.0)
        self.progress.set(0, len(files))
        self._started = time.monotonic()
        self.worker = threading.Thread(target=self._measure_worker,
                                       args=(files, home_of, self._workers(), kind), daemon=True)
        self.worker.start()
        self._update_buttons()

    def _measure_worker(self, files: list[Path], home_of: dict[str, str], workers: int, kind: str) -> None:
        try:
            frames = measure_files(files, workers, cancel=self.cancel, home_of=home_of,
                                   progress=lambda i, n, m: self.events.put(("progress", i, n, m)),
                                   on_single=self._on_single)
            self.events.put((kind, frames))
        except Cancelled as stopped:
            self.events.put(("cancelled", stopped.partial))
        except Exception:  # noqa: BLE001
            errorlog.write(traceback.format_exc())
            self.events.put(("error", traceback.format_exc()))

    def _on_single(self, exc: OSError) -> None:
        """背景執行緒：開不出子行程，改成一張一張量。記進 error.log，量完的狀態列補一句。"""
        errorlog.write("".join(traceback.format_exception(exc)))
        self._single_note = True

    def _done_note(self) -> str:
        note = tr("gui.status.single_process") if self._single_note else ""
        self._single_note = False
        return note

    def _stop(self) -> None:
        self.cancel.set()
        self.watch_var.set(False)  # 按停止就連監看一起停，免得下一輪又自動開始
        self._status(lambda: tr("gui.status.stopping"))

    # ------------------------------------------------------------------ 監看資料夾

    WATCH_INTERVAL_MS = 10_000

    def _toggle_watch(self) -> None:
        if self._watch_job is not None:
            self.after_cancel(self._watch_job)
            self._watch_job = None
        self._watch_sizes = {}
        if self.watch_var.get():
            n = len(self.frames)
            self._status(lambda: tr("gui.status.watching", n=n))
            self._watch_tick()
        elif not self.is_busy():
            self._status(lambda: tr("gui.status.watch_off"))

    def _watch_tick(self) -> None:
        """檢查一次資料夾。新檔案的大小要連續兩次一樣（相機軟體寫完了）才量測。"""
        if self._watch_job is not None:
            self.after_cancel(self._watch_job)
        self._watch_job = None
        if not self.watch_var.get():
            return
        self._watch_job = self.after(self.WATCH_INTERVAL_MS, self._watch_tick)
        folder, reject_dir = self._folder(), self._reject_dir()
        if self.is_busy() or folder is None or not folder.is_dir():
            return
        # 子資料夾模式下拍攝中新建的資料夾（例如新的一晚）也會被找到
        files, home_of = collect_files(folder, reject_dir, self._recursive())
        known = {frame_key(f.file, folder) for f in self.frames}
        sizes, ready = {}, []
        for p in files:
            if frame_key(home_of.get(str(p), p), folder) in known:
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            sizes[str(p)] = size
            if size > 0 and self._watch_sizes.get(str(p)) == size:
                ready.append(p)
        self._watch_sizes = sizes
        if ready:
            n = len(ready)
            self._status(lambda: tr("gui.status.watch_measuring", n=n))
            self._run_measure(ready, home_of, "watched")

    def _poll(self) -> None:
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        finally:  # 處理某個事件出錯也要繼續收後面的，不然進度、預覽會從此不動
            self._poll_job = self.after(100, self._poll)
        if self._progress_dirty:  # 一輪裡量好好幾張也只畫一次
            self._progress_dirty = False
            self.progress.set(*self._progress[:2])
            self._update_welcome()

    @staticmethod
    def _eta_text(i: int, n: int, eta: float) -> str:
        """「，約剩 3 分」；第一張量完以前不知道，是空的。"""
        if i <= 0 or i >= n:
            return ""
        return tr("gui.status.left_min", m=eta / 60) if eta >= 90 else tr("gui.status.left_sec", s=eta)

    @classmethod
    def _progress_text(cls, i: int, n: int, eta: float, name: str) -> str:
        return tr("gui.status.progress", i=i, n=n, left=cls._eta_text(i, n, eta), name=name)

    def _handle(self, event: tuple) -> None:
        kind = event[0]
        if kind == "preview":
            _, name, preview = event
            self._previews[name] = preview
            while len(self._previews) > 6:
                self._previews.popitem(last=False)
            if name == self._preview_name:
                self._show_preview()
                self._refresh_detail()
            return
        if kind == "field":
            _, cache_key, result = event
            self._field_running.discard(cache_key)
            self._field_cache[cache_key] = result
            if self.pane_var.get() == "field":
                self._refresh_detail()
            return
        if kind == "update":
            update.remember(event[1])
            if update.enabled():
                self._show_update(update.newer(event[1]))
            return
        if kind == "preview_error":
            if event[1] == self._preview_name:
                self._clear_preview(tr("gui.preview.failed", error=event[2]))
            return
        if kind == "progress":
            _, i, n, m = event
            eta = (time.monotonic() - self._started) / i * (n - i)
            self._progress, self._progress_dirty = (i, n, eta), True
            name = Path(m.file).name
            self._status(lambda: self._progress_text(i, n, eta, name))
        elif kind in ("watched", "added"):
            self.worker = None
            new = event[1]
            self._merge_frames(new)
            latest = max(new, key=lambda m: (m.date_obs or "", m.file))
            n, name, total = len(new), Path(latest.file).name, len(self.frames)
            note = self._done_note()
            if kind == "watched":
                self._status(lambda: tr("gui.status.watch_added", n=n, name=name, total=total) + note)
            else:
                self._status(lambda: tr("gui.status.added", n=n, total=total) + note)
            self._update_buttons()
        elif kind == "measured":
            self.worker = None
            self.frames = event[1]
            self._apply()
            self._save_report()
            took = (time.monotonic() - self._started) / 60
            n, errors = len(self.frames), sum(1 for f in self.frames if f.error)
            note = self._done_note()
            self._status(lambda: tr("gui.status.done", n=n, m=took)
                         + (tr("gui.status.done_errors", n=errors) if errors else "")
                         + tr("gui.status.done_saved", report=REPORT_NAME) + note)
            self._update_buttons()
        elif kind == "cancelled":
            self.worker = None
            partial = event[1] if len(event) > 1 else []
            if partial:  # 已經量好的留著，之後按「量測新檔案」補完剩下的就好
                self._merge_frames(partial)
                n = len(partial)
                self._status(lambda: tr("gui.status.cancelled_kept", n=n))
            else:
                self._status(lambda: tr("gui.status.cancelled"))
            self._update_buttons()
        elif kind == "error":
            self.worker = None
            self._status(lambda: tr("gui.status.failed"))
            self._update_buttons()
            messagebox.showerror(APP_NAME, tr("gui.err.measure", error=event[1][-1500:]))

    def _merge_frames(self, new: list[FrameMetrics]) -> None:
        """把剛量好的幾張加進現有的結果（同一張的舊結果換掉），整批重算門檻、存報表。"""
        folder = self._folder()
        keys = {frame_key(m.file, folder) for m in new}
        self.frames = [f for f in self.frames if frame_key(f.file, folder) not in keys] + new
        self._apply()
        self._save_report()

    REPORT_DELAY_MS = 1000

    def _save_report(self) -> None:
        if self._report_job is not None:
            self.after_cancel(self._report_job)
            self._report_job = None
        folder = self._folder()
        if folder is not None and self.selection is not None:
            try:
                write_csv(self.selection.decisions, folder / REPORT_NAME, root=folder)
            except OSError as exc:
                messagebox.showwarning(APP_NAME, tr("gui.warn.report_save", error=exc))

    def _save_report_soon(self) -> None:
        """1 秒後存報表，這 1 秒內改的一起存：在清單上一張一張按 K／X 時，不要每按一次就寫一次檔。"""
        if self._report_job is None:  # 已經排了就不要再往後延，不然一直按會一直沒存
            self._report_job = self.after(self.REPORT_DELAY_MS, self._save_report)

    def _flush_report(self) -> None:
        """剛按的 K／X 還沒存進報表的話現在就存：讀報表、換資料夾、搬檔案、關閉之前都要先呼叫。"""
        if self._report_job is not None:
            self._save_report()

    # ------------------------------------------------------------------ 挑片

    def _schedule_apply(self) -> None:
        self._update_method_state()
        if self._apply_job is not None:
            self.after_cancel(self._apply_job)
        # 跟 APU Astro 一樣，停止操作約 0.3 秒後才更新結果
        self._apply_job = self.after(300, self._apply)

    def _config(self) -> ScoreConfig | None:
        """讀介面上的門檻設定；數字不合理時回傳 None。"""
        method = self.method_var.get()
        try:
            cfg = ScoreConfig(pass_pct=float(self.pass_var.get()) / 100)
            if method == "min_score":
                cfg.min_score = float(self.min_score_var.get())
                ok = 0 <= cfg.min_score <= 100
            elif method == "keep_best":
                cfg.keep_best = float(self.keep_best_var.get()) / 100
                ok = 0 < cfg.keep_best <= 1
            else:
                ok = 0 <= cfg.pass_pct <= 1
        except (tk.TclError, ValueError):
            return None
        return cfg if ok else None

    def _group_keys(self) -> tuple[str, ...]:
        keys = []
        if self.group_filter_var.get():
            keys.append("filter")
        if self.group_exposure_var.get():
            keys.append("exposure")
        if self.group_gain_var.get():
            keys.append("gain")
        if self.group_night_var.get():
            keys.append("night")
        if self.group_folder_var.get():
            keys.append("folder")
        return tuple(keys)

    def _apply(self, overrides_only: bool = False) -> None:
        """照目前的門檻、權重、分組重新判定，更新畫面。

        overrides_only：只有手動覆寫變了（按 K／X／A）。設定沒變，不用再存一次；清單只改有變的那幾列。
        """
        if not overrides_only:
            self._apply_job = None
        if not self.frames:
            return
        weights = self._weights()
        if weights is None:
            self._status(lambda: tr("gui.status.no_weights"))
            return
        cfg = self._config()
        if cfg is None:
            self._status(lambda: tr("gui.status.bad_threshold"))
            return
        total = sum(weights.values())
        cfg.weights = {m: w / total for m, w in weights.items()}
        try:
            tolerance = max(0.0, float(self.exposure_tol_var.get()))
        except (tk.TclError, ValueError):
            tolerance = EXPOSURE_TOLERANCE
        if not overrides_only:
            save_settings(weights=weights, exposure_tolerance=tolerance, group_keys=list(self._group_keys()),
                          threshold={"method": self.method_var.get(), "pass": float(self.pass_var.get()),
                                     "min_score": float(self.min_score_var.get()),
                                     "keep_best": float(self.keep_best_var.get())})
        before = self.selection
        self.selection = sel = decide(self.frames, self._group_keys(), "score", cfg, exposure_tolerance=tolerance,
                                      overrides=self.overrides, root=self._folder())
        n, kept = len(sel.decisions), sel.n_keep
        th = sel.thresholds
        if len(th) == 1:
            extra = tr("gui.summary.one_threshold", t=next(iter(th.values())))
        else:
            extra = tr("gui.summary.groups", g=len(th)) if th else ""
        self.summary_var.set(tr("gui.summary", n=n, keep=kept, reject=n - kept, extra=extra))

        self.gauge.set(kept, n)
        self.metrics["frames"].set(str(n))
        self.metrics["kept"].set(str(kept))
        self.metrics["rejected"].set(str(n - kept))
        self.metrics["manual"].set(str(sum(1 for d in sel.decisions if d.override)))
        results = [r for r in sel.results.values() if r is not None]
        if len(results) == 1:
            self.metrics["threshold"].set(f"{results[0].threshold:.1f}")
            ref_fwhm = results[0].reference.get("fwhm")
            self.metrics["ref_fwhm"].set(f"{ref_fwhm:.2f} px" if ref_fwhm is not None else "—")
        else:
            self.metrics["threshold"].set(tr("gui.metric.per_group") if results else "—")
            self.metrics["ref_fwhm"].set(tr("gui.metric.per_group") if results else "—")

        lines = self._show_exposure(sel)
        parts = [f"{tr_metric(m)} {cfg.weights[m] * 100:.0f}%" for m in METRICS]
        lines += [(tr("summary.weights", parts=tr("summary.part_sep").join(parts)), "")]
        for label, size in sel.group_sizes.items():
            lines.append((tr("summary.group_header", label=label or tr("group.all"), n=size), "head"))
            result = sel.results.get(label)
            lines += [(line, "") for line in (score_summary_lines(result) if result
                                              else [tr("summary.no_measurable")])]
        self._set_summary_text(lines)
        self._plot_dirty = True
        self._draw_plot()
        if not (overrides_only and self._update_rows(before)):
            self._fill_table()
        self._update_result_view()
        self._update_buttons()

    def _show_exposure(self, sel: Selection) -> list[tuple[str, str]]:
        """保留片總曝光：右側「結果」一列（超過一組、一晚時每組、每晚各一行），回傳門檻細節分頁用的幾行字。"""
        total, n_kept, missing = kept_exposure(sel.decisions)
        self.metrics["kept_exposure"].set(format_duration(total) if total else "—")
        rows: list[tuple[str, float, int]] = []
        lines = [(tr("summary.exposure", t=format_duration(total), n=n_kept), "")]
        if missing:
            lines.append((tr("summary.exposure_missing", n=missing), "dim"))
        if len(sel.group_sizes) > 1:
            short = short_labels(sel.group_sizes)  # 面板上放不下完整組名，只寫各組不一樣的那幾段
            for label in sel.group_sizes:
                t, n, _ = kept_exposure([d for d in sel.decisions if d.group == label])
                rows.append((short[label] or tr("group.all"), t, n))
                lines.append((tr("summary.exposure_line", label=label or tr("group.all"), n=n, t=format_duration(t)),
                              "dim"))
        nights = assign_nights([d.metrics for d in sel.decisions])
        night_labels = sorted(set(nights.values()))
        if len(night_labels) > 1 and not self.group_night_var.get():  # 每晚分開時，上面每組就是每晚
            lines.append((tr("summary.exposure_nights"), "dim"))
            for night in night_labels:
                t, n, _ = kept_exposure([d for d in sel.decisions if nights.get(d.metrics.file) == night])
                rows.append((night, t, n))
                lines.append((tr("summary.exposure_line", label=night, n=n, t=format_duration(t)), "dim"))
        for child in self.exposure_rows.winfo_children():
            child.destroy()
        self._exposure_rows = []
        for label, t, n in rows:
            row = MetricRow(self.exposure_rows, self, "")
            row.set(tr("gui.metric.exposure_row", t=format_duration(t), n=n))
            Tooltip(row.title, label, self)
            self._exposure_rows.append((row, label))
        self._fit_exposure_rows()
        self._tag_widgets(self.exposure_rows)
        return lines

    def _fit_exposure_rows(self) -> None:
        """組名太長（例如「無濾鏡／曝光 300s／增益 111／2026-09-05 晚」）就截短，右邊的數字才不會被擠出去。"""
        room = self.px(self._panel_shown - 60)  # 卡片內容的寬度（扣掉卡片外距、左右留白、捲軸）
        for row, label in self._exposure_rows:
            used = self.fonts.mono.measure(row.value.cget("text")) + self.px(12)
            row.title.configure(text=_fit(f"  {label}", self.fonts.small, room - used))

    def _draw_plot(self) -> None:
        """趨勢圖要重畫時，等切到趨勢圖分頁才畫（在清單上連續挑片時不用每次都重畫）。"""
        if not self._plot_dirty or self.selection is None or self.nb.index("current") != 0:
            return
        self._plot_dirty = False
        sel = self.selection
        self._plot_order = draw_decisions(self.fig, sel.decisions, sel.thresholds, dark=True)
        folder = self._folder()
        names = [frame_key(d.metrics.file, folder) for d in self._plot_order]
        for ax in self.fig.axes:  # 滑鼠移到點上時，工具列顯示是哪一張
            ax.format_coord = lambda x, _y, names=names: self._plot_coord(names, x)
        self.canvas.draw_idle()

    @staticmethod
    def _plot_coord(names: list[str], x: float) -> str:
        i = int(round(x))
        return tr("gui.plot.coord", name=names[i]) if 0 <= i < len(names) else ""

    def _plot_clicked(self, event) -> None:
        """在趨勢圖上點一下：跳到清單裡的那一張（平移、放大模式時不算）。"""
        if event.button != 1 or event.inaxes is None or event.xdata is None or self.toolbar.mode:
            return
        i = int(round(event.xdata))
        if 0 <= i < len(self._plot_order):
            self.show_frame(frame_key(self._plot_order[i].metrics.file, self._folder()))

    def show_frame(self, key: str) -> None:
        """切到清單分頁，選取這一張並捲到中間；開著「只看淘汰片」而這張是保留的，先關掉才找得到。"""
        if not self.tree.exists(key) and self.only_reject_var.get():
            self.only_reject_var.set(False)
        if not self.tree.exists(key):
            return
        self.nb.select(1)
        self.tree.selection_set(key)
        self.tree.focus(key)
        self.tree.focus_set()
        items = self.tree.get_children()
        self.tree.update_idletasks()
        first, last = self.tree.yview()
        visible = (last - first) * len(items)
        self.tree.yview_moveto(max(0.0, (items.index(key) - visible / 2) / len(items)))

    def _set_summary_text(self, lines: list[tuple[str, str]]) -> None:
        """門檻細節分頁：[(一行文字, 樣式：head / dim / "")]。"""
        self._write(self.summary_text, [(line + "\n", tag) for line, tag in lines])

    def _fill_table(self) -> None:
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        columns = [c[0] for c in COLUMNS]
        if not self._recursive():
            columns.remove("folder")
        self.tree.configure(displaycolumns=columns)
        self.list_empty.place_forget()
        if self.selection is None:
            return
        rows = sorted(self.selection.decisions, key=lambda d: (d.metrics.date_obs or "", d.metrics.file))
        # 檔名開頭大家都一樣的部分省略成「…」（完整檔名在右邊預覽的標題），才看得出哪張是哪張
        names = [Path(d.metrics.file).name for d in rows]
        head = common_head(names)
        shown = {name: f"…{name[head:]}" if head else name for name in names}
        width = self.fonts.ui.measure(max(shown.values(), key=len)) + self.px(16)
        width = min(self.px(330), max(self.px(110), width))
        if width != self._file_width:  # 同一批片只調一次，使用者自己拉過的欄寬不要改回去
            self._file_width = width
            self.tree.column("file", width=width)
        folder = self._folder()
        for d in rows:
            if self.only_reject_var.get() and d.keep:
                continue
            m = d.metrics
            # 子資料夾模式下單眼的檔名常常每晚重複，清單用相對路徑當代號
            key = frame_key(m.file, folder)
            sub = key.rpartition("/")[0]
            v = self._decision_columns(d)
            self.tree.insert("", "end", iid=key, tags=() if d.keep else ("reject",), values=(
                shown[Path(m.file).name], sub, v["result"], v["score"],
                _fmt(m.fwhm, ".2f"), _fmt(m.eccentricity, ".2f"), m.n_stars, _fmt(m.background, ".0f"),
                _fmt(m.snr, ".1f"), _fmt(m.altitude, ".0f"), _fmt(m.moon_alt, ".0f"), v["group"], v["reason"]))
        self._order = {key: i for i, key in enumerate(self.tree.get_children())}
        if self._sort[0]:
            self._sort_by(self._sort[0], toggle=False)
        keep = [iid for iid in selected if self.tree.exists(iid)]
        if keep:
            self.tree.selection_set(keep)
        self._show_list_empty()

    def _show_list_empty(self) -> None:
        """清單空了（只看淘汰片，而一張都沒淘汰）：寫明沒有，不要留一片空白。"""
        if not self.tree.get_children():
            self.list_empty.place(relx=0.5, rely=0.4, anchor="center")

    @staticmethod
    def _decision_columns(d) -> dict[str, str]:
        """清單上跟判定有關的幾欄：{欄位: 文字}。其他欄是量測值，判定變了也不會變。"""
        result = tr("term.keep") if d.keep else tr("term.reject")
        return {"result": f"✎ {result}" if d.override else result,  # ✎：手動覆寫
                "score": _fmt(d.score, ".1f"), "group": d.group, "reason": "; ".join(str(r) for r in d.reasons)}

    def _update_rows(self, before: Selection | None) -> bool:
        """同一批片、只有幾張的判定變了：只改那幾列（一千多張整份重填要 0.1 秒，連按 K／X 會頓）。

        看到的清單跟整份重填一樣。有列要加進來時做不到，什麼都不改、回傳 False。
        """
        now = self.selection
        if before is None or [id(d.metrics) for d in before.decisions] != [id(d.metrics) for d in now.decisions]:
            return False
        folder, only_reject = self._folder(), self.only_reject_var.get()
        changed = {frame_key(new.metrics.file, folder): new
                   for old, new in zip(before.decisions, now.decisions) if old != new}
        gone = {key for key, d in changed.items() if only_reject and d.keep}
        if not all(self.tree.exists(key) for key in changed if key not in gone):
            return False
        moved = False
        for key, d in changed.items():
            if key in gone:
                if self.tree.exists(key):
                    self.tree.delete(key)
                continue
            for column, text in self._decision_columns(d).items():
                if self.tree.set(key, column) != text:
                    self.tree.set(key, column, text)
                    moved = moved or column == self._sort[0]
            self.tree.item(key, tags=() if d.keep else ("reject",))
        if moved:
            self._sort_by(self._sort[0], toggle=False)
        self._show_list_empty()
        return True

    def _selection_changed(self) -> None:
        """清單選取換了：沒選到片時手動決定的按鈕不能按，有選就載入預覽。"""
        state = "!disabled" if self.tree.selection() else "disabled"
        for btn in self.override_btns:
            btn.state([state])
        if self.tree.selection():
            self._schedule_preview()

    def _show_row_menu(self, event: tk.Event) -> str:
        row = self.tree.identify_row(event.y)
        if row and row not in self.tree.selection():
            self.tree.selection_set(row)
        if self.tree.selection():
            self.row_menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _set_override(self, choice: str | None) -> None:
        """把清單上選取的片強制保留 / 強制淘汰（choice=None 改回自動），1 秒內存進報表。"""
        names = list(self.tree.selection())
        if not names or self.selection is None:
            return
        for name in names:
            if choice is None:
                self.overrides.pop(name, None)
            else:
                self.overrides[name] = choice
        self._apply(overrides_only=True)
        self._save_report_soon()
        self._schedule_preview()  # 還選著同一張時，「資訊」要換成新的判定

    def _key_override(self, event: tk.Event, choice: str | None) -> str | None:
        """清單上按 K / X / A：跟按「強制保留／強制淘汰／改回自動」一樣；只選一張時接著選下一張。"""
        if event.state & MODIFIER_MASK:
            return None
        selected = self.tree.selection()
        if not selected:
            return "break"
        # 先記住旁邊是哪兩張：改完之後排序可能變了，只看淘汰片時改成保留的列會不見
        items = self.tree.get_children()
        following = items[items.index(selected[-1]) + 1:][:1]
        previous = items[:items.index(selected[0])][-1:]
        self._set_override(choice)
        if len(selected) > 1 and self.tree.selection():
            return "break"  # 一次改很多張：還在清單裡的繼續選著
        # 沒有下一張就留在原地，連自己都不見了才選前一張
        target = next((key for key in (*following, *selected, *previous) if self.tree.exists(key)), None)
        if target is not None:
            self.tree.selection_set(target)
            self.tree.focus(target)
            self.tree.see(target)
        return "break"

    def _sort_by(self, key: str, toggle: bool = True) -> None:
        """點欄位標題排序，同一欄再點一次反過來；toggle=False 用在清單內容變了之後照原本的排序。"""
        last_key, last_reverse = self._sort
        if not toggle:
            reverse = last_reverse
        else:
            reverse = not last_reverse if key == last_key else False
        self._sort = (key, reverse)
        self._show_sort()

        def value(item: str) -> tuple[int, float, str]:
            # 數字照大小、文字照字母，沒有值的「-」排最後；同一欄可能混著數字和文字（資料夾叫 20260101 和 night2）
            v = self.tree.set(item, key)
            if v == "-":
                return (2, 0.0, "")
            try:
                return (0, float(v), "")
            except ValueError:
                return (1, 0.0, v.lower())

        items = self.tree.get_children()
        if toggle and key != last_key:  # 換一欄排：值一樣的維持目前的先後；同一欄反過來排不算
            self._order = {item: i for i, item in enumerate(items)}
        items = sorted(sorted(items, key=self._order.__getitem__), key=value, reverse=reverse)
        for i, item in enumerate(items):
            self.tree.move(item, "", i)

    def _show_sort(self) -> None:
        """欄位標題標出目前照哪一欄排：▲ 由小到大、▼ 由大到小（沒標就是照拍攝時間）。"""
        for key, title, _width, _anchor in COLUMNS:
            mark = "" if key != self._sort[0] else " ▼" if self._sort[1] else " ▲"
            self.tree.heading(key, text=tr(title) + mark)

    # ------------------------------------------------------------------ 搬檔

    def _move(self) -> None:
        self._flush_report()
        sel, reject_dir, folder = self.selection, self._reject_dir(), self._folder()
        if sel is None or folder is None:
            return
        recursive = self._recursive()
        out, back = move_files(sel.decisions, reject_dir, recursive, dry_run=True, folder=folder)
        if not out and not back:
            messagebox.showinfo(APP_NAME, tr("gui.move.nothing"))
            return
        lines = []
        if out and recursive:
            # 每個資料夾各搬幾張，列出來讓使用者確認範圍對不對（例如有沒有掃到不該掃的資料夾）
            counts: dict[str, int] = {}
            for target in out:
                # 自訂資料夾：照子資料夾結構放，相對於它；預設：各資料夾裡的 rejected，往上一層
                sub = frame_key(target.parent, reject_dir) if reject_dir else frame_key(target.parent.parent, folder)
                counts[sub] = counts.get(sub, 0) + 1
            shown = sorted(counts.items())[:12]
            head = tr("gui.move.out_mirror", n=len(out), dir=reject_dir) if reject_dir else tr("gui.move.out_each",
                                                                                              n=len(out))
            lines.append("\n".join([head]
                                   + [tr("gui.move.dir_line", dir=sub if sub != "." else tr("group.top_folder"), n=n)
                                      for sub, n in shown]
                                   + ([tr("gui.move.more_dirs", n=len(counts) - len(shown))]
                                      if len(counts) > len(shown) else [])))
        elif out:
            lines.append(tr("gui.move.out", n=len(out), dir=reject_dir))
        if back:
            lines.append(tr("gui.move.back", n=len(back)))
        if not messagebox.askyesno(APP_NAME, "\n\n".join(lines) + "\n\n" + tr("gui.move.confirm")):
            return
        try:
            out, back = move_files(sel.decisions, reject_dir, recursive, folder=folder)
            write_csv(sel.decisions, folder / REPORT_NAME, root=folder)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, tr("gui.move.error", error=exc))
            return
        n_out, n_back = len(out), len(back)

        def text() -> str:
            parts = []
            if n_out:
                parts.append(tr("gui.move.done_out", n=n_out))
            if n_back:
                parts.append(tr("gui.move.done_back", n=n_back))
            where = tr("gui.move.where_each") if reject_dir is None else tr("gui.move.where", dir=reject_dir)
            return tr("gui.move.sep").join(parts) + where

        self._status(text)

    def _restore(self) -> None:
        self._flush_report()
        reject_dir, folder = self._reject_dir(), self._folder()
        if folder is None:
            return
        recursive = self._recursive()
        n = len(restore_files(folder, reject_dir, recursive, dry_run=True))
        if n == 0:
            messagebox.showinfo(APP_NAME, tr("gui.restore.nothing"))
            return
        question = (tr("gui.restore.confirm_each", n=n) if reject_dir is None
                    else tr("gui.restore.confirm", dir=reject_dir, n=n))
        if not messagebox.askyesno(APP_NAME, question):
            return
        try:
            restored = len(restore_files(folder, reject_dir, recursive))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, tr("gui.restore.error", error=exc))
            return
        self._status(lambda: tr("gui.restore.done", n=restored))

    # ------------------------------------------------------------------ 整理檔案

    def _organize_keys(self) -> tuple[str, ...]:
        return tuple(k for k in ORGANIZE_KEYS if self.organize_vars[k].get())

    def _moved_to_rejects(self, folder: Path) -> bool:
        """有淘汰片還在淘汰片資料夾裡：整理前後要先全部還原，不然搬移紀錄的原位置會對不上。"""
        return bool(collect_files(folder, self._reject_dir(), self._recursive())[1])

    def _organize(self) -> None:
        """依勾選的參數把影像搬進子資料夾（例如 ASI2600MC/Ha/300s/），報表、手動覆寫跟著換位置。"""
        self._flush_report()
        folder = self._folder()
        if folder is None or not self.frames or self.is_busy():
            return
        keys = self._organize_keys()
        if not keys:
            messagebox.showinfo(APP_NAME, tr("gui.organize.no_keys"))
            return
        if self._moved_to_rejects(folder):
            messagebox.showinfo(APP_NAME, tr("gui.organize.restore_first"))
            return
        try:
            tolerance = max(0.0, float(self.exposure_tol_var.get()))
        except (tk.TclError, ValueError):
            tolerance = EXPOSURE_TOLERANCE
        plan = plan_organize(self.frames, folder, keys, tolerance)
        if not plan:
            messagebox.showinfo(APP_NAME, tr("gui.organize.nothing"))
            return
        counts: dict[str, int] = {}
        for _, target in plan:
            sub = frame_key(target.parent, folder)
            counts[sub] = counts.get(sub, 0) + 1
        shown = sorted(counts.items())[:12]
        dirs = "\n".join([tr("gui.move.dir_line", dir=sub, n=n) for sub, n in shown]
                         + ([tr("gui.move.more_dirs", n=len(counts) - len(shown))] if len(counts) > len(shown) else []))
        if not messagebox.askyesno(APP_NAME, tr("gui.organize.confirm", n=len(plan), dirs=dirs)):
            return
        self.watch_var.set(False)
        try:
            done = organize(plan, folder)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, tr("gui.organize.error", error=exc))
            self._set_folder(folder)  # 搬到一半：重開資料夾，報表用檔名認回已經搬走的
            return
        self._relocate_frames({cur: target for cur, target in done})
        n, k = len(done), len(counts)
        self._status(lambda: tr("gui.organize.done", n=n, k=k))

    def _undo_organize(self) -> None:
        self._flush_report()
        folder = self._folder()
        if folder is None or self.is_busy():
            return
        n = pending_undo(folder)
        if n == 0:
            messagebox.showinfo(APP_NAME, tr("gui.organize.undo_nothing"))
            return
        if self._moved_to_rejects(folder):
            messagebox.showinfo(APP_NAME, tr("gui.organize.restore_first"))
            return
        if not messagebox.askyesno(APP_NAME, tr("gui.organize.undo_confirm", n=n)):
            return
        self.watch_var.set(False)
        try:
            done = undo_organize(folder)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, tr("gui.organize.error", error=exc))
            self._set_folder(folder)
            return
        self._relocate_frames({cur: orig for cur, orig in done})
        restored = len(done)
        self._status(lambda: tr("gui.organize.undo_done", n=restored))

    def _relocate_frames(self, moved: dict[Path, Path]) -> None:
        """檔案搬了位置（{原本的絕對路徑: 新位置}）：量測結果、手動覆寫換到新位置，存回報表；
        有影像在子資料夾裡就改成包含子資料夾。"""
        folder = self._folder()
        if folder is None:
            return
        new_keys: dict[str, str] = {}
        for f in self.frames:
            new = moved.get(Path(f.file).resolve())
            if new is not None:
                old = frame_key(f.file, folder)
                f.file = str(new)
                new_keys[old] = frame_key(new, folder)
        self.overrides = {new_keys.get(k, k): v for k, v in self.overrides.items()}
        self._previews.clear()
        self._field_cache.clear()
        self._preview_name = None
        self._clear_preview(tr("gui.preview.hint"))
        files, home_of = collect_files(folder, None, True)
        recursive = any("/" in frame_key(home_of.get(str(p), p), folder) for p in files)
        self._setting_folder = True
        try:
            self.recursive_var.set(recursive)
        finally:
            self._setting_folder = False
        if self.frames:
            self._apply()
            self._save_report()
        self._update_buttons()

    def close(self) -> None:
        """存好還沒寫的報表、取消背景工作、停掉排程。呼叫端接著 destroy() 這個 View；整合版關掉分頁後請在主執行緒 gc.collect()，
        不然 View 的 Tk 變數可能在背景執行緒被 Python 的循環回收釋放（tkinter 會忽略，但不乾淨）。"""
        self._flush_report()
        self.cancel.set()
        for job in (self._poll_job, self._apply_job, self._watch_job, self._preview_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._poll_job = self._apply_job = self._watch_job = self._preview_job = None
        self.close_popover()


# ---------------------------------------------------------------------- 視窗


_last_error_dialog = 0.0


def report_unexpected(exc_type: type[BaseException], exc: BaseException, tb: object) -> None:
    """Tk 的回呼裡出了沒預期到的錯：記到 error.log，再跳視窗講一聲（10 秒內只跳一次，免得連環跳）。

    打包成沒有主控台的程式時 stderr 是丟掉的，不這樣做使用者只會覺得「按了沒反應」。
    """
    global _last_error_dialog
    path = errorlog.write_exception(exc_type, exc, tb)  # type: ignore[arg-type]
    now = time.monotonic()
    if now - _last_error_dialog < 10:
        return
    _last_error_dialog = now
    messagebox.showerror(APP_NAME, tr("gui.err.unexpected", error=f"{exc_type.__name__}: {exc}",
                                      log=path if path is not None else tr("gui.err.no_log")))


def _build_menubar(root: tk.Tk, view: PickView) -> None:
    """Mac 的選單列；換語言時要重建一次。Windows 不放選單列：原生選單列沒辦法變深色，功能都在頂部列
    （開啟、按版號設定檢查新版本）。

    換掉 Tk 預設的英文選單，快捷鍵照慣例放在選單項目上（⌘O 開啟資料夾）；
    「關於」顯示系統的關於視窗（版本、圖示取自 Info.plist），隱藏、結束由系統提供。
    """
    menubar = tk.Menu(root)
    app_menu = tk.Menu(menubar, name="apple", tearoff=False)
    app_menu.add_command(label=tr("gui.menu.about"), command=lambda: root.tk.call("::tk::mac::standardAboutPanel"))
    app_menu.add_separator()
    menubar.add_cascade(menu=app_menu)
    file_menu = tk.Menu(menubar, tearoff=False)
    file_menu.add_command(label=tr("gui.menu.open"), accelerator="Command-O", command=view.ask_open)
    menubar.add_cascade(label=tr("gui.menu.file"), menu=file_menu)
    edit_menu = tk.Menu(menubar, tearoff=False)
    edit_menu.add_command(label=tr("gui.menu.copy"), accelerator="Command-C", command=view.copy)
    edit_menu.add_command(label=tr("gui.menu.select_all"), accelerator="Command-A", command=view.select_all)
    menubar.add_cascade(label=tr("gui.menu.edit"), menu=edit_menu)
    menubar.add_cascade(label=tr("gui.menu.window"), menu=tk.Menu(menubar, name="window"))
    help_menu = tk.Menu(menubar, tearoff=False, name="help")
    help_menu.add_checkbutton(label=tr("gui.menu.check_updates"), variable=view.update_check_var)
    help_menu.add_command(label=tr("gui.menu.releases"), command=lambda: webbrowser.open(update.RELEASES_URL))
    menubar.add_cascade(label=tr("gui.menu.help"), menu=help_menu)
    root.configure(menu=menubar)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # 打包成沒有主控台的 exe 時 stdout / stderr 是 None，有人 print 就會當掉
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    lang = choice(load_settings(), "language", LANGUAGES, None)
    if lang is not None:
        set_language(lang)
    enable_dpi_awareness()
    root = tk.Tk()
    root.report_callback_exception = report_unexpected
    threading.excepthook = lambda args: errorlog.write_exception(args.exc_type, args.exc_value, args.exc_traceback)
    if IS_MAC:
        # Mac 的 Tk 以 72 dpi 計算，9 點的字只有 Windows（96 dpi）的四分之三大；調成一樣，兩邊的版面才一致
        root.tk.call("tk", "scaling", 96 / 72)
    if ICON.is_file():
        try:
            root.iconbitmap(default=str(ICON))
        except tk.TclError:
            pass
    scale = root.winfo_fpixels("1i") / 96.0
    # 螢幕放不下完整大小（例如 13 吋 MacBook Air 的 1470×956）就縮到螢幕裡
    width = min(int(1400 * scale), root.winfo_screenwidth() - int(40 * scale))
    height = min(int(900 * scale), root.winfo_screenheight() - int(110 * scale))
    root.geometry(f"{width}x{height}")
    root.minsize(min(width, int(1080 * scale)), min(height, int(720 * scale)))
    root.configure(bg=Darkroom.list_bg)
    root.title(f"{APP_NAME} {__version__}")

    def change_language(lang: str) -> None:
        set_language(lang)
        save_settings(language=lang)
        view.rebuild()
        if IS_MAC:
            _build_menubar(root, view)  # 選單文字跟著換

    view = PickView(root, root, argv[0] if argv else None, on_language=change_language)
    view.pack(fill="both", expand=True)
    if IS_MAC:  # Mac 的 ⌘O 由選單列處理
        _build_menubar(root, view)
    else:
        root.bind_all("<Control-o>", lambda _e: view.ask_open())

    def on_close() -> None:
        if view.is_busy() and not messagebox.askyesno(APP_NAME, tr("gui.close.confirm")):
            return
        view.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    if IS_MAC:  # ⌘Q 跟按紅色關閉鈕一樣：量測中要先問；Tk 預設是直接結束程式
        root.createcommand("::tk::mac::Quit", on_close)
        root.createcommand("::tk::mac::OpenDocument", lambda *paths: paths and view.open_folder(paths[0]))
    dark_title_bar(root)
    root.after(1500, view.check_for_updates)
    root.mainloop()
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
