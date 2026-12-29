"""暗房介面元件：APU Astro 系列共用的同一套元件，類別名稱與參數都不要改，將來才能直接抽成共用套件。

- 色票與尺寸在 theme.py（不需要 tkinter，圖表也用同一份）
- setup_style(root, px, fonts) 設定 ttk 樣式
- 元件的 app 參數是 PickView（提供 px、fonts、panel_state、show_popover、close_popover、popover_owner）
- 能點的元件都能用鍵盤操作：Tab 移過去（有青色外框），空白鍵或 Enter 觸發，滑桿和分段切換用左右鍵
"""

from __future__ import annotations

import math
import random
import re
import sys
import tkinter as tk
import unicodedata
from collections.abc import Callable
from tkinter import font, ttk
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageTk

from .i18n import tr
from .settings import save_settings
from .theme import Darkroom

if TYPE_CHECKING:
    from .gui import PickView

IS_MAC = sys.platform == "darwin"

Draw = Callable[[ImageDraw.ImageDraw, int], None]


def smooth_image(w: int, h: int, bg: str, draw: Draw, k: int = 4) -> Image.Image:
    """放大 k 倍畫好再縮小：Tk 的 Canvas 沒有反鋸齒，圓和斜線會有鋸齒。draw(d, k) 的座標要自己乘 k。"""
    img = Image.new("RGB", (max(1, w) * k, max(1, h) * k), bg)
    draw(ImageDraw.Draw(img), k)
    return img.resize((max(1, w), max(1, h)), Image.LANCZOS)


def smooth(master: tk.Misc, w: int, h: int, bg: str, draw: Draw, k: int = 4) -> ImageTk.PhotoImage:
    return ImageTk.PhotoImage(smooth_image(w, h, bg, draw, k), master=master)


def corner_brackets(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], size: int, color: str,
                    width: int = 1) -> None:
    """四個角的取景框線。"""
    x0, y0, x1, y1 = box
    for x, dx in ((x0, size), (x1, -size)):
        for y, dy in ((y0, size), (y1, -size)):
            d.line((x, y, x + dx, y), fill=color, width=width)
            d.line((x, y, x, y + dy), fill=color, width=width)


def _trace(widget: tk.Misc, variable: tk.Variable, callback: Callable[[], None]) -> None:
    """變數改了就呼叫 callback；元件被刪掉時一起拿掉，切換語言重建介面時才不會呼叫到已刪除的元件。"""
    name = variable.trace_add("write", lambda *_: callback())

    def remove(event: tk.Event) -> None:
        if event.widget is widget:
            try:
                variable.trace_remove("write", name)
            except tk.TclError:
                pass

    widget.bind("<Destroy>", remove, add="+")


def _on_keys(widget: tk.Misc, action: Callable[[], object]) -> None:
    """用 Tab 移到元件上之後，按空白鍵或 Enter 等於點一下。"""
    def press(_event: tk.Event) -> str:
        action()
        return "break"

    for sequence in ("<space>", "<Return>", "<KP_Enter>"):
        widget.bind(sequence, press)


def _short_path(path: str, limit: int = 40) -> str:
    if len(path) <= limit:
        return path
    head = limit // 3
    return f"{path[:head]}…{path[-(limit - head - 1):]}"


class Fonts:
    def __init__(self, root: tk.Tk):
        families = set(font.families(root))
        ui = next((f for f in ("Microsoft JhengHei UI", "Microsoft JhengHei", "PingFang TC", "Helvetica Neue")
                   if f in families), "TkDefaultFont")
        # 標題與大數字用的工業感字型；中文字會自動改用系統的中文字型
        display = next((f for f in ("Bahnschrift", "DIN Alternate", "Avenir Next") if f in families), ui)
        mono = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono") if f in families),
                    "TkFixedFont")
        self.title = font.Font(root, family=display, size=14, weight="bold")
        self.target = font.Font(root, family=display, size=12)
        self.step = font.Font(root, family=ui, size=8)
        self.badge = font.Font(root, family=ui, size=7, weight="bold")
        self.ui = font.Font(root, family=ui, size=9)
        self.small = font.Font(root, family=ui, size=9)
        self.bold = font.Font(root, family=ui, size=9, weight="bold")
        self.mono = font.Font(root, family=mono, size=9)
        self.hero = font.Font(root, family=display, size=28, weight="bold")
        self.hero_sub = font.Font(root, family=ui, size=11)
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            font.nametofont(name).configure(family=ui, size=9)


# ---------------------------------------------------------------------- 元件


TOOLTIP_DELAY_MS = 1000   # 滑鼠停多久才顯示說明（太快的話移過去時一直跳出來很吵）


class Tooltip:
    """滑鼠停一下才出現的說明，對應 APU Astro 按鈕的 .help；text 是空的就不顯示。
    可以掛在整列（Frame）上：滑鼠在列裡的子元件之間移動時說明不會消失。"""

    def __init__(self, widget: tk.Widget, text: str, app: "PickView"):
        self.widget, self.text, self.app = widget, text, app
        self._job: str | None = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _event: object = None) -> None:
        if self._job is None and self._tip is None:
            self._job = self.widget.after(TOOLTIP_DELAY_MS, self._show)

    def _inside(self, x_root: int, y_root: int) -> bool:
        try:
            w = self.widget.winfo_containing(x_root, y_root)
        except (tk.TclError, KeyError):
            return False
        return w is not None and (w is self.widget or str(w).startswith(str(self.widget) + "."))

    def _leave(self, event: tk.Event) -> None:
        if not self._inside(event.x_root, event.y_root):  # 移到列裡的子元件不算離開
            self._hide()

    def _show(self) -> None:
        self._job = None
        if not self.text or not self.widget.winfo_exists():
            return
        D = Darkroom
        self._tip = tip = tk.Toplevel(self.widget)
        tip.overrideredirect(True)
        tip.configure(bg=D.separator_strong)
        tk.Label(tip, text=self.text, font=self.app.fonts.small, fg=D.label, bg=D.group_header,
                 justify="left", wraplength=self.app.px(300), padx=self.app.px(8), pady=self.app.px(4)
                 ).pack(padx=1, pady=1)
        tip.update_idletasks()
        # 跟元件的右緣對齊；元件比說明寬時（例如狀態列）放在滑鼠附近
        left = self.widget.winfo_rootx()
        x = left + self.widget.winfo_width() - tip.winfo_reqwidth()
        if x > left:
            x = min(x, max(left, self.widget.winfo_pointerx() - tip.winfo_reqwidth() // 2))
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + self.app.px(4)
        if y + tip.winfo_reqheight() > tip.winfo_screenheight():  # 靠螢幕下緣時往上放
            y = self.widget.winfo_rooty() - tip.winfo_reqheight() - self.app.px(4)
        tip.geometry(f"+{max(x, self.app.root.winfo_rootx())}+{y}")

    def _hide(self, _event: object = None) -> None:
        if self._job is not None:
            self.widget.after_cancel(self._job)
            self._job = None
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class Switch(tk.Canvas):
    """開關：對應 APU Astro 的 ParameterToggle。停用時畫成暗色、點了沒反應。"""

    def __init__(self, master: tk.Widget, app: "PickView", variable: tk.BooleanVar, bg: str):
        self.w, self.h = app.px(30), app.px(17)
        super().__init__(master, width=self.w, height=self.h, bg=bg, highlightthickness=0, bd=0, cursor="hand2",
                         takefocus=1)
        self.var = variable
        self.enabled = True
        self.forced_off = False
        self._focused = False
        self.bind("<Button-1>", lambda _e: self.toggle())
        _on_keys(self, self.toggle)
        for sequence, focused in (("<FocusIn>", True), ("<FocusOut>", False)):
            self.bind(sequence, lambda _e, v=focused: self._set_focused(v))
        _trace(self, variable, self._draw)
        self._draw()

    def toggle(self) -> None:
        if self.enabled:
            self.var.set(not self.var.get())

    def set_enabled(self, enabled: bool, forced_off: bool = False) -> None:
        """forced_off：功能用不了（例如沒有 GPU）時畫成關，但保留使用者原本的設定。"""
        self.enabled = enabled
        self.forced_off = forced_off and not enabled
        self.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        self._draw()

    def _set_focused(self, focused: bool) -> None:
        self._focused = focused
        self._draw()

    def _draw(self) -> None:
        D = Darkroom
        on, w, h = bool(self.var.get()) and not self.forced_off, self.w, self.h
        if self.enabled:
            fill, edge, knob = (D.prominent, D.accent, "#ffffff") if on else (D.control, D.separator_strong, D.secondary)
            if self._focused:
                edge = D.label
        else:
            fill, edge, knob = (D.prominent_disabled if on else D.panel), D.separator, D.disabled

        def draw(d: ImageDraw.ImageDraw, k: int) -> None:
            d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=h * k / 2, fill=fill, outline=edge, width=k)
            pad = 4 * k
            size = h * k - 2 * pad
            x = w * k - pad - size if on else pad
            d.ellipse((x, pad, x + size, pad + size), fill=knob)

        self._image = smooth(self, w, h, str(self.cget("bg")), draw)
        self.delete("all")
        self.create_image(0, 0, image=self._image, anchor="nw")


class Segmented(tk.Frame):
    """分段切換：對應 APU Astro 頂部列的「繁中｜EN」。用 Tab 移過去之後按左右鍵換。"""

    def __init__(self, master: tk.Widget, app: "PickView", options: list[tuple[str, str]], variable: tk.StringVar,
                 stretch: bool = False):
        D = Darkroom
        super().__init__(master, bg=D.control, padx=1, pady=1, takefocus=1, highlightthickness=1,
                         highlightbackground=D.separator_strong, highlightcolor=D.accent)
        self.var = variable
        self.labels: dict[str, tk.Label] = {}
        for i, (value, text) in enumerate(options):
            lb = tk.Label(self, text=text, font=app.fonts.small, cursor="hand2",
                          padx=app.px(10), pady=app.px(1))
            if stretch:
                lb.grid(row=0, column=i, sticky="ew", padx=1)
                self.columnconfigure(i, weight=1, uniform="seg")
            else:
                lb.pack(side="left", padx=1)
            lb.bind("<Button-1>", lambda _e, v=value: variable.set(v))
            lb.bind("<Enter>", lambda _e, v=value: self._hover(v))
            lb.bind("<Leave>", lambda _e: self._hover(None))
            self.labels[value] = lb
        self._hot: str | None = None
        self.bind("<Left>", lambda _e: self._step(-1))
        self.bind("<Right>", lambda _e: self._step(1))
        _trace(self, variable, self._draw)
        self._draw()

    def _step(self, direction: int) -> None:
        values = list(self.labels)
        i = values.index(self.var.get()) if self.var.get() in values else 0
        i = min(len(values) - 1, max(0, i + direction))
        if values[i] != self.var.get():
            self.var.set(values[i])

    def _hover(self, value: str | None) -> None:
        self._hot = value
        self._draw()

    def _draw(self) -> None:
        D, current = Darkroom, self.var.get()
        for value, lb in self.labels.items():
            if value == current:
                lb.configure(bg=D.segment_on, fg="#ffffff")
            elif value == self._hot:
                lb.configure(bg=D.hover, fg=D.label)
            else:
                lb.configure(bg=D.control, fg=D.secondary)


class PanelGroup(tk.Frame):
    """右側面板裡可收合的一張卡片，對應 APU Astro 的 PanelGroup。收合狀態會記住。"""

    def __init__(self, master: tk.Widget, app: "PickView", key: str, title: str, info: str | None = None):
        D = Darkroom
        super().__init__(master, bg=D.panel, highlightthickness=1, highlightbackground=D.separator,
                         highlightcolor=D.separator_strong)  # 鍵盤焦點在卡片裡時，外框稍微亮一點
        self.app, self.key = app, key
        header = tk.Frame(self, bg=D.group_header, height=app.px(34), cursor="hand2", takefocus=1,
                          highlightthickness=1, highlightbackground=D.group_header, highlightcolor=D.accent)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.header = header
        self.marker = tk.Frame(header, bg=D.group_header, width=app.px(2))  # 展開時亮起
        self.marker.pack(side="left", fill="y")
        self.chevron = tk.Label(header, font=app.fonts.small, fg=D.secondary, bg=D.group_header, width=2)
        self.chevron.pack(side="left", padx=(app.px(8), 0))
        title_label = tk.Label(header, text=title, font=app.fonts.bold, fg=D.label, bg=D.group_header)
        title_label.pack(side="left")
        if info:
            InfoButton(header, app, info).pack(side="right", padx=app.px(8))
        for w in (header, self.chevron, title_label):
            w.bind("<Button-1>", self.toggle)
        _on_keys(header, self.toggle)
        self.body = tk.Frame(self, bg=D.panel, padx=app.px(14), pady=app.px(10))
        self.expanded = app.panel_state.get(key, True)
        self._layout()
        self.pack(fill="x", padx=app.px(8), pady=(app.px(8), 0))

    def _layout(self) -> None:
        self.chevron.configure(text="▾" if self.expanded else "▸")
        self.marker.configure(bg=Darkroom.accent if self.expanded else Darkroom.group_header)
        if self.expanded:
            self.body.pack(fill="x")
        else:
            self.body.pack_forget()

    def toggle(self, _event: object = None) -> None:
        self.expanded = not self.expanded
        self._layout()
        self.app.panel_state[self.key] = self.expanded
        save_settings(panel=self.app.panel_state)


class InfoButton(tk.Label):
    """分組標題上的 ⓘ，點了才顯示說明，對應 APU Astro 的 InfoButton。"""

    def __init__(self, master: tk.Widget, app: "PickView", text: str):
        D = Darkroom
        super().__init__(master, text="ⓘ", font=app.fonts.ui, fg=D.secondary, bg=D.group_header, cursor="hand2",
                         takefocus=1, highlightthickness=1, highlightbackground=D.group_header,
                         highlightcolor=D.accent)
        self.app, self.text = app, text
        self.bind("<Button-1>", self._toggle)
        _on_keys(self, self._toggle)
        self.bind("<Enter>", lambda _e: self.configure(fg=Darkroom.accent))
        self.bind("<Leave>", lambda _e: self.configure(fg=Darkroom.secondary))
        Tooltip(self, tr("gui.details"), app)

    def _toggle(self, _event: object = None) -> str:
        if self.app.popover_owner is self:
            self.app.close_popover()
        else:
            self.app.show_popover(self, self.text)
        return "break"  # 不要連帶收合分組


def parse_number(text: str) -> float | None:
    """使用者打的數字：只取第一個數字，全形數字、後面帶單位（85 分、70%、2 秒）都可以；讀不出數字回傳 None。"""
    match = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)", unicodedata.normalize("NFKC", text))
    return float(match.group()) if match else None


class Slider(tk.Canvas):
    """滑桿本體：細軌道、已填的一段用 accent、圓把手。可以點軌道、拖曳，取得焦點後用左右鍵一步一步調。"""

    def __init__(self, master: tk.Widget, app: "PickView", variable: tk.Variable, lo: float, hi: float,
                 step: float, bg: str):
        self.h = app.px(18)
        super().__init__(master, height=self.h, width=app.px(80), bg=bg, highlightthickness=0, bd=0, cursor="hand2",
                         takefocus=1)
        self.var, self.lo, self.hi, self.step = variable, lo, hi, step
        self.r = app.px(6)
        self.enabled, self._hot, self._focused = True, False, False
        self._knobs: dict[tuple, ImageTk.PhotoImage] = {}
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Left>", lambda _e: self._nudge(-1))
        self.bind("<Right>", lambda _e: self._nudge(1))
        for sequence, name, value in (("<Enter>", "_hot", True), ("<Leave>", "_hot", False),
                                      ("<FocusIn>", "_focused", True), ("<FocusOut>", "_focused", False)):
            self.bind(sequence, lambda _e, n=name, v=value: self._mark(n, v))
        self.bind("<Configure>", lambda _e: self._draw())
        _trace(self, variable, self._draw)

    def _mark(self, name: str, value: bool) -> None:
        setattr(self, name, value)
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        self._draw()

    def _press(self, event: tk.Event) -> None:
        if self.enabled:
            self.focus_set()
            self._drag(event)

    def _drag(self, event: tk.Event) -> None:
        room = self.winfo_width() - 2 * self.r - 2
        if self.enabled and room > 0:
            self.set_value(self.lo + (event.x - self.r - 1) / room * (self.hi - self.lo))

    def _nudge(self, direction: int) -> None:
        if self.enabled:
            self.set_value(self._value() + direction * self.step)

    def _value(self) -> float:
        try:
            return float(self.var.get())
        except (tk.TclError, ValueError):
            return self.lo

    def set_value(self, value: float) -> None:
        """限制在範圍內、對齊到刻度；值沒變就不寫（寫入會觸發重算、存設定）。整數的變數存回整數。"""
        value = round(min(self.hi, max(self.lo, value)) / self.step) * self.step
        value = round(min(self.hi, max(self.lo, value)), 6)
        if abs(value - self._value()) > 1e-9:
            self.var.set(int(round(value)) if isinstance(self.var, tk.IntVar) else value)

    def _draw(self) -> None:
        D = Darkroom
        w, y, r = self.winfo_width(), self.h // 2, self.r
        f = min(1.0, max(0.0, (self._value() - self.lo) / (self.hi - self.lo)))
        x = round(1 + r + f * (w - 2 * r - 2))
        self.delete("all")
        self.create_rectangle(1, y - 1, w - 1, y + 1, fill=D.control, outline="")
        self.create_rectangle(1, y - 1, x, y + 1, fill=D.accent if self.enabled else D.separator_strong, outline="")
        key = (self.enabled, self.enabled and (self._hot or self._focused))
        if key not in self._knobs:
            enabled, lit = key
            ring = D.accent if lit else (D.label if enabled else D.disabled)
            core = D.label if enabled else D.disabled
            bg = str(self.cget("bg"))

            def draw(d: ImageDraw.ImageDraw, k: int) -> None:
                n = (2 * r + 1) * k - 1
                d.ellipse((0, 0, n, n), fill=ring)
                d.ellipse((2 * k, 2 * k, n - 2 * k, n - 2 * k), fill=bg)
                d.ellipse((3.5 * k, 3.5 * k, n - 3.5 * k, n - 3.5 * k), fill=core)

            self._knobs[key] = smooth(self, 2 * r + 1, 2 * r + 1, bg, draw)
        self.create_image(x, y, image=self._knobs[key])


class ParameterSlider(tk.Frame):
    """滑桿列：標題、目前的值（等寬數字）、滑桿，對應 APU Astro 的 ParameterSlider。

    點右邊的數字可以直接打數字：Enter 或點別的地方套用、Esc 取消；超出範圍的夾到上下限，再對齊滑桿的步進。
    顯示的數字跟滑桿的值不同時（例如權重顯示換算後的百分比），用 edit_text / on_entry 自己換算。
    """

    def __init__(self, master: tk.Widget, app: "PickView", title: str, variable: tk.Variable, lo: float, hi: float,
                 fmt: Callable[[float], str], step: float = 1.0, *,
                 edit_text: Callable[[], str] | None = None, on_entry: Callable[[float], None] | None = None):
        D = Darkroom
        super().__init__(master, bg=D.panel)
        self.app = app
        self.var, self.fmt, self.step = variable, fmt, step
        self.edit_text, self.on_entry = edit_text, on_entry
        self.enabled = True
        self.entry: tk.Entry | None = None
        self.head = head = tk.Frame(self, bg=D.panel)
        head.pack(fill="x")
        self.title = tk.Label(head, text=title, font=app.fonts.small, fg=D.secondary, bg=D.panel)
        self.title.pack(side="left")
        self.value = tk.Label(head, font=app.fonts.mono, fg=D.label, bg=D.panel, cursor="xterm")
        self.value.pack(side="right")
        self.value.bind("<Button-1>", self.start_edit)
        self.value.bind("<Enter>", lambda _e: self.enabled and self.value.configure(fg=Darkroom.accent))
        self.value.bind("<Leave>", lambda _e: self.enabled and self.value.configure(fg=Darkroom.label))
        Tooltip(self.value, tr("gui.slider.edit_help"), app)
        self.scale = Slider(self, app, variable, lo, hi, step, D.panel)
        self.scale.pack(fill="x", pady=(app.px(2), 0))
        _trace(self, variable, self._refresh)
        self._refresh()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.scale.set_enabled(enabled)
        self.value.configure(fg=Darkroom.label if enabled else Darkroom.disabled, cursor="xterm" if enabled else "arrow")

    def _number_text(self) -> str:
        if self.edit_text is not None:
            return self.edit_text()
        try:
            v = float(self.var.get())
        except (tk.TclError, ValueError):
            return ""
        return f"{v:.0f}" if self.step >= 1 else f"{v:g}"

    def start_edit(self, _event: object = None) -> None:
        """把右邊的數字換成輸入框。"""
        if self.entry is not None or not self.enabled:
            return
        D = Darkroom
        text = self._number_text()
        self.entry = entry = tk.Entry(self.head, width=max(5, len(text) + 2), font=self.app.fonts.mono,
                                      justify="right", bg=D.control, fg=D.label, insertbackground=D.label,
                                      selectbackground=D.segment_on, selectforeground="#ffffff",
                                      relief="flat", highlightthickness=1, highlightcolor=D.accent,
                                      highlightbackground=D.separator)
        entry.insert(0, text)
        entry.select_range(0, "end")
        self.value.pack_forget()
        entry.pack(side="right")
        entry.focus_set()
        for sequence in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            entry.bind(sequence, lambda _e: self.commit_edit())
        entry.bind("<Escape>", lambda _e: self.cancel_edit())

    def commit_edit(self) -> None:
        """套用輸入框裡的數字；讀不出數字就照舊。"""
        if self.entry is None:
            return
        value = parse_number(self.entry.get())
        self.cancel_edit()
        if value is None:
            return
        if self.on_entry is not None:
            self.on_entry(value)
        else:
            self.scale.set_value(value)

    def cancel_edit(self) -> None:
        entry, self.entry = self.entry, None
        if entry is None:
            return
        entry.destroy()
        self.value.pack(side="right")
        self._refresh()

    def _refresh(self) -> None:
        try:
            self.value.configure(text=self.fmt(float(self.var.get())))
        except (tk.TclError, ValueError):
            self.value.configure(text="—")


class ParameterToggle(tk.Frame):
    """開關列：標題填滿寬度，開關在右邊。"""

    def __init__(self, master: tk.Widget, app: "PickView", title: str, variable: tk.BooleanVar, bg: str = Darkroom.panel):
        super().__init__(master, bg=bg)
        self.label = tk.Label(self, text=title, font=app.fonts.ui, fg=Darkroom.label, bg=bg, cursor="hand2")
        self.label.pack(side="left")
        self.switch = Switch(self, app, variable, bg)
        self.switch.pack(side="right", padx=(app.px(8), 0))
        self.label.bind("<Button-1>", lambda _e: self.switch.toggle())

    def set_enabled(self, enabled: bool, forced_off: bool = False) -> None:
        self.switch.set_enabled(enabled, forced_off)
        self.label.configure(fg=Darkroom.label if enabled else Darkroom.disabled)


class MetricRow(tk.Frame):
    """唯讀的數值列，對應 APU Astro 的 MetricRow。"""

    def __init__(self, master: tk.Widget, app: "PickView", title: str):
        D = Darkroom
        super().__init__(master, bg=D.panel)
        self.title = tk.Label(self, text=title, font=app.fonts.small, fg=D.secondary, bg=D.panel)
        self.title.pack(side="left")
        self.value = tk.Label(self, text="—", font=app.fonts.mono, fg=D.label, bg=D.panel)
        self.value.pack(side="right")
        self.pack(fill="x", pady=app.px(1))

    def set(self, text: str) -> None:
        self.value.configure(text=text)


# ---------------------------------------------------------------------- 步驟欄


def _icon_plot(d: ImageDraw.ImageDraw, u: float, c: str, bg: str) -> None:
    n = round(1.5 * u)  # 趨勢圖：座標軸加一條起伏的線，每個點是一張 frame
    d.line([v * u for v in (3, 2, 3, 21, 22, 21)], fill=c, width=n, joint="curve")
    points = ((7, 16), (11, 10), (15, 13), (20, 5))
    d.line([v * u for p in points for v in p], fill=c, width=n, joint="curve")
    for x, y in points:
        d.ellipse(((x - 1.7) * u, (y - 1.7) * u, (x + 1.7) * u, (y + 1.7) * u), fill=c)


def _icon_list(d: ImageDraw.ImageDraw, u: float, c: str, bg: str) -> None:
    n = round(1.5 * u)  # 清單：每列一張縮圖加兩行字
    for y in (3, 14):
        d.rectangle((2 * u, y * u, 9 * u, (y + 7) * u), outline=c, width=n)
        d.line((12.5 * u, (y + 1) * u, 22 * u, (y + 1) * u), fill=c, width=n)
        d.line((12.5 * u, (y + 5.5) * u, 18 * u, (y + 5.5) * u), fill=c, width=n)


def _icon_details(d: ImageDraw.ImageDraw, u: float, c: str, bg: str) -> None:
    n = round(1.5 * u)  # 門檻：儀表的刻度弧與指針
    d.arc((2 * u, 4 * u, 22 * u, 24 * u), 180, 360, fill=c, width=n)
    d.line((2 * u, 14 * u, 2 * u, 17 * u), fill=c, width=n)
    d.line((22 * u, 14 * u, 22 * u, 17 * u), fill=c, width=n)
    for deg in (225, 270):
        x, y = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        d.line(((12 + 7.4 * x) * u, (14 + 7.4 * y) * u, (12 + 9.6 * x) * u, (14 + 9.6 * y) * u), fill=c, width=n)
    d.line((12 * u, 16.5 * u, 17.2 * u, 9.2 * u), fill=c, width=n)
    d.ellipse((9.8 * u, 14.3 * u, 14.2 * u, 18.7 * u), fill=c)


STEP_ICONS = {"plot": _icon_plot, "list": _icon_list, "details": _icon_details}


class StepRail(tk.Frame):
    """左側步驟欄：圖示＋文字，直排。選中的底色變深藍、左緣一條 accent 線；可以用 Tab 移過去按 Enter。"""

    def __init__(self, master: tk.Widget, app: "PickView", steps: list[tuple[str, str]],
                 on_select: Callable[[int], None]):
        D = Darkroom
        super().__init__(master, bg=D.rail, width=app.px(D.rail_width))
        self.pack_propagate(False)
        self.app, self.steps, self.on_select, self.current = app, steps, on_select, 0
        self.enabled = True
        self._images: dict[tuple, ImageTk.PhotoImage] = {}
        self._hot: int | None = None
        self.buttons: list[tk.Canvas] = []
        self._tips: list[Tooltip] = []
        for i, (_key, text) in enumerate(steps):
            c = tk.Canvas(self, width=app.px(D.rail_width), height=app.px(66), bg=D.rail, highlightthickness=1,
                          highlightbackground=D.rail, highlightcolor=D.accent, bd=0, cursor="hand2", takefocus=1)
            c.pack(pady=(app.px(6) if i == 0 else 0, 0))
            c.create_text(app.px(D.rail_width) // 2, app.px(50), text=text, font=app.fonts.step, tags="text")
            c.bind("<Button-1>", lambda _e, n=i: self._press(n))
            _on_keys(c, lambda n=i: self._press(n))
            c.bind("<Enter>", lambda _e, n=i: self._hover(n))
            c.bind("<Leave>", lambda _e: self._hover(None))
            self.buttons.append(c)
            self._tips.append(Tooltip(c, "", app))
        self._draw()

    def select(self, index: int) -> None:
        self.current = index
        self._draw()

    def set_enabled(self, enabled: bool, reason: str = "") -> None:
        """還用不了的時候整排變暗、點了沒反應；滑鼠停在上面說明為什麼（reason）。"""
        self.enabled = enabled
        for c, tip in zip(self.buttons, self._tips):
            c.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
            tip.text = "" if enabled else reason
        self._draw()

    def _press(self, index: int) -> None:
        if self.enabled:
            self.on_select(index)

    def _hover(self, index: int | None) -> None:
        self._hot = index
        self._draw()

    def _draw(self) -> None:
        D, px = Darkroom, self.app.px
        for i, c in enumerate(self.buttons):
            on, hot = self.enabled and i == self.current, self.enabled and i == self._hot
            bg = D.selected_step if on else (D.panel if hot else D.rail)
            text = D.label if on or hot else (D.secondary if self.enabled else D.disabled)
            color = D.accent if on else text
            name = self.steps[i][0]
            if (name, color, bg) not in self._images:
                n = px(24)
                self._images[name, color, bg] = smooth(
                    self, n + 1, n + 1, bg,
                    lambda d, k, f=STEP_ICONS[name], n=n, color=color, bg=bg: f(d, n * k / 24, color, bg))
            c.configure(bg=bg, highlightbackground=bg)
            c.delete("mark")
            c.create_image(px(D.rail_width) // 2, px(24), image=self._images[name, color, bg], tags="mark")
            if on:
                c.create_rectangle(0, 0, px(2), px(70), fill=D.accent, outline="", tags="mark")
            c.itemconfigure("text", fill=text)


# ---------------------------------------------------------------------- 儀表


class ProgressTrack(tk.Canvas):
    """進度：一排細格子，做完的亮起來；全部做完最後一格才亮。"""

    CELLS = 28

    def __init__(self, master: tk.Widget, app: "PickView", bg: str):
        self.cell, self.gap, self.h = max(2, app.px(4)), max(1, app.px(2)), app.px(8)
        super().__init__(master, width=self.CELLS * (self.cell + self.gap) - self.gap, height=self.h, bg=bg,
                         highlightthickness=0, bd=0)
        self.lit = 0
        self.set(0, 1)

    def set(self, done: float, total: float) -> None:
        share = min(1.0, max(0.0, done / total)) if total else 0.0
        self.lit = min(self.CELLS - 1, math.ceil(self.CELLS * share)) if share < 1 else self.CELLS
        self.delete("all")
        for i in range(self.CELLS):
            x = i * (self.cell + self.gap)
            self.create_rectangle(x, 0, x + self.cell, self.h, outline="",
                                  fill=Darkroom.accent if i < self.lit else Darkroom.control)


class KeepGauge(tk.Canvas):
    """保留比例的圓環：青色是保留、紅色是淘汰，中間寫保留的百分比，外圈是刻度。還沒有結果時只有暗的軌道。"""

    def __init__(self, master: tk.Widget, app: "PickView", bg: str):
        self.app, self.n = app, app.px(88)
        super().__init__(master, width=self.n, height=self.n, bg=bg, highlightthickness=0, bd=0)
        self.text = ""
        self.set(None, 0)

    def set(self, kept: int | None, total: int) -> None:
        D, px, n = Darkroom, self.app.px, self.n
        share = kept / total if kept is not None and total else None

        def draw(d: ImageDraw.ImageDraw, k: int) -> None:
            c, outer = n * k / 2, (n / 2 - 1) * k
            for deg in range(0, 360, 10):
                x, y = math.cos(math.radians(deg)), math.sin(math.radians(deg))
                inner = outer - px(5 if deg % 90 == 0 else 3) * k
                d.line((c + inner * x, c + inner * y, c + outer * x, c + outer * y), fill=D.separator_strong, width=k)
            r = outer - px(7) * k
            box, width = (c - r, c - r, c + r, c + r), px(5) * k
            d.arc(box, 0, 360, fill=D.control, width=width)
            if share is None:
                return
            edge = -90 + 360 * share
            gap = min(2.5, 90 * min(share, 1 - share))  # 兩段之間留縫；只有一段時接成整圈
            if share > 0:
                d.arc(box, -90 + gap, edge - gap, fill=D.accent, width=width)
            if share < 1:
                d.arc(box, edge + gap, 270 - gap, fill=D.reject, width=width)

        self._image = smooth(self, n, n, str(self.cget("bg")), draw)
        # 有淘汰片時不寫 100%、有保留片時不寫 0%：四捨五入會讓人以為全留或全丟
        self.text = "—" if share is None else f"{min(99, max(1, round(share * 100))) if 0 < share < 1 else round(share * 100)}%"
        self.delete("all")
        self.create_image(0, 0, image=self._image, anchor="nw")
        self.create_text(n / 2, n / 2 - px(5), text=self.text, font=self.app.fonts.title,
                         fill=D.secondary if share is None else D.label)
        self.create_text(n / 2, n / 2 + px(11), text=tr("gui.metric.kept"), font=self.app.fonts.step, fill=D.secondary)


class EmptySky(tk.Canvas):
    """還沒有結果時的畫面：星空、軌道刻度、名稱與下一步；量測時軌道變成進度環。

    星空是靜態的，視窗大小改變時才重畫；更新進度只重貼圓環那一塊，量測中一直更新也不會拖慢。
    """

    IDLE_ARC = (205.0, 262.0)   # 還沒開始量時，軌道上固定亮著的一段（度，從三點鐘方向順時針）

    def __init__(self, master: tk.Widget, app: "PickView", title: str, hint: str, action: str,
                 command: Callable[[], None]):
        super().__init__(master, bg=Darkroom.list_bg, highlightthickness=0, bd=0)
        self.app, self.title, self.hint = app, title, hint
        self.progress: float | None = None
        self.button = ttk.Button(self, text=action, style="Prominent.TButton", command=command)
        self._size = (0, 0)
        self._center, self._radius = (0, 0), 0
        self._ring: ImageTk.PhotoImage | None = None
        self._job: str | None = None
        self.bind("<Configure>", lambda _e: self._schedule())
        self.bind("<Destroy>", lambda _e: self._cancel())

    def show(self, title: str, hint: str, action: str, command: Callable[[], None],
             progress: float | None = None) -> None:
        """換內容。progress：量測做到哪（0~1）；None 是還沒開始。"""
        self.title, self.hint, self.progress = title, hint, progress
        self.button.configure(text=action, command=command,
                              style="Prominent.TButton" if progress is None else "Dark.TButton")
        if self._ring is not None:
            self._refresh()

    def _schedule(self) -> None:
        """第一次馬上畫；之後拖視窗邊框時會連續觸發，等停下來再重畫。"""
        self._cancel()
        self._job = self.after(1 if self._ring is None else 80, self._draw)

    def _cancel(self) -> None:
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _draw(self) -> None:
        self._job = None
        D, px, k = Darkroom, self.app.px, 2
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50 or (w, h) == self._size:
            return
        self._size = (w, h)
        cx, cy = self._center = (w // 2, round(h * 0.46))
        radius = self._radius = int(min(w * 0.46, h * 0.40, px(330)))

        def orbit(d: ImageDraw.ImageDraw, x: float, y: float, color: str, width: int) -> None:
            r = radius * k
            d.ellipse((x - r, y - r, x + r, y + r), outline=color, width=width)
            for deg in range(0, 360, 5):  # 刻度，每 30 度一條長的
                c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
                q = r - px(10 if deg % 30 == 0 else 4) * k
                d.line((x + r * c, y + r * s, x + q * c, y + q * s), fill=color, width=k)

        sky = Image.new("RGB", (w * k, h * k), D.list_bg)
        d = ImageDraw.Draw(sky)
        rng = random.Random(1893)  # 固定的星星，換大小時不會跳
        shades = ("#1c2532", "#2b394c", "#46586f", "#8ea6c2")
        for _ in range(round(w * h / 5200)):
            x, y, m = rng.random() * w * k, rng.random() * h * k, rng.random()
            if abs(x / k - cx) < radius * 0.62 and px(-80) < y / k - cy < px(50):
                continue  # 文字的位置不放星星，免得像標點
            r = (0.4 + 0.9 * m ** 6) * k * px(100) / 100
            d.ellipse((x - r, y - r, x + r, y + r), fill=shades[min(3, int(4 * m ** 2.5))])
        q = radius * 0.74 * k
        d.ellipse((cx * k - q, cy * k - q, cx * k + q, cy * k + q), outline=D.separator, width=k)
        orbit(d, cx * k, cy * k, D.separator_strong, k)
        # 圓環那一塊準備暗的、亮的各一張，更新進度時用扇形遮罩拼起來
        m = radius + px(2)
        box = (cx - m, cy - m, cx + m, cy + m)
        lit = sky.crop(tuple(v * k for v in box))
        orbit(ImageDraw.Draw(lit), m * k, m * k, D.accent, 2 * k)
        self._lit = lit.resize((2 * m, 2 * m), Image.LANCZOS)
        small = sky.resize((w, h), Image.LANCZOS)
        self._dim = small.crop(box)
        self._photo = ImageTk.PhotoImage(small, master=self)
        self._ring = ImageTk.PhotoImage(self._dim, master=self)
        n = px(15)  # 亮弧前端的光子
        dot = Image.new("RGBA", (n * 4, n * 4), D.accent)
        alpha = Image.new("L", dot.size, 0)
        a = ImageDraw.Draw(alpha)
        for r, level in ((n / 2, 70), (n / 4.6, 255)):
            a.ellipse(((n / 2 - r) * 4, (n / 2 - r) * 4, (n / 2 + r) * 4, (n / 2 + r) * 4), fill=level)
        dot.putalpha(alpha)
        self._dot = ImageTk.PhotoImage(dot.resize((n, n), Image.LANCZOS), master=self)

        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.create_image(cx, cy, image=self._ring)
        self.create_image(0, 0, image=self._dot, tags="dot")
        self.create_text(cx, cy - px(46), font=self.app.fonts.hero, fill=D.label, tags="title")
        self.create_text(cx, cy + px(12), font=self.app.fonts.hero_sub, fill=D.secondary, justify="center",
                         width=radius * 1.4, tags="hint")
        self.create_window(cx, cy + px(72), window=self.button)
        self._refresh()

    def _refresh(self) -> None:
        """圓環、文字更新成目前的狀態。"""
        if self.progress is None:
            start, end = self.IDLE_ARC
        else:
            start, end = -90.0, -90.0 + 360.0 * min(1.0, max(0.0, self.progress))
        mask = Image.new("L", self._dim.size, 0)
        if end > start:
            n = mask.width
            ImageDraw.Draw(mask).pieslice((0, 0, n - 1, n - 1), start, end, fill=255)
        self._ring.paste(Image.composite(self._lit, self._dim, mask))
        (cx, cy), r, a = self._center, self._radius, math.radians(end)
        self.coords("dot", cx + r * math.cos(a), cy + r * math.sin(a))
        self.itemconfigure("title", text=self.title)
        self.itemconfigure("hint", text=self.hint)


# ---------------------------------------------------------------------- ttk 樣式與視窗


def setup_style(root: tk.Misc, px: Callable[[float], int], fonts: Fonts) -> None:
    """ttk 樣式。"""
    D = Darkroom
    style = ttk.Style(root)
    style.theme_use("clam")
    flat = {"bordercolor": D.separator_strong, "focuscolor": D.control}
    style.configure("Dark.TButton", background=D.control, foreground=D.label, lightcolor=D.control,
                    darkcolor=D.control, padding=(px(10), px(2)), font=fonts.ui, **flat)
    style.map("Dark.TButton",
              background=[("disabled", D.group_header), ("pressed", D.segment_on), ("active", D.hover)],
              lightcolor=[("disabled", D.group_header), ("active", D.hover)],
              darkcolor=[("disabled", D.group_header), ("active", D.hover)],
              bordercolor=[("disabled", D.separator), ("focus", D.accent), ("active", D.accent)],
              foreground=[("disabled", D.disabled)])
    style.configure("Prominent.TButton", background=D.prominent, foreground="#ffffff", lightcolor=D.prominent,
                    darkcolor=D.prominent, bordercolor=D.prominent, focuscolor=D.prominent,
                    padding=(px(10), px(2)), font=fonts.ui)
    style.map("Prominent.TButton",
              background=[("disabled", D.prominent_disabled), ("pressed", D.prominent_pressed),
                          ("active", D.prominent_hover)],
              lightcolor=[("disabled", D.prominent_disabled), ("active", D.prominent_hover)],
              darkcolor=[("disabled", D.prominent_disabled), ("active", D.prominent_hover)],
              bordercolor=[("disabled", D.prominent_disabled), ("focus", D.label), ("active", D.accent)],
              foreground=[("disabled", D.secondary)])
    style.configure("Dark.TNotebook", background=D.list_bg, borderwidth=0, tabmargins=(0, 0, 0, 0),
                    bordercolor=D.list_bg, lightcolor=D.list_bg, darkcolor=D.list_bg)
    style.layout("Dark.TNotebook.Tab", [])  # 分頁由左側步驟欄切換，不顯示分頁標籤
    style.configure("Canvas.TFrame", background=D.list_bg)
    style.configure("Dark.Treeview", background=D.list_bg, fieldbackground=D.list_bg, foreground=D.label,
                    bordercolor=D.list_bg, lightcolor=D.list_bg, darkcolor=D.list_bg,
                    rowheight=px(26), font=fonts.ui)
    style.map("Dark.Treeview", background=[("selected", D.selection)], foreground=[("selected", D.label)],
              bordercolor=[("focus", D.accent)])
    style.configure("Dark.Treeview.Heading", background=D.chrome, foreground=D.secondary,
                    bordercolor=D.separator, lightcolor=D.chrome, darkcolor=D.chrome,
                    relief="flat", font=fonts.ui, padding=(px(4), px(4)))
    style.map("Dark.Treeview.Heading", background=[("active", D.control)], foreground=[("active", D.label)])
    for orient, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
        name = f"Dark.{orient}.TScrollbar"  # 細的、沒有上下箭頭
        style.layout(name, [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
            (f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure(name, background=D.control, troughcolor=D.chrome, bordercolor=D.chrome,
                        lightcolor=D.control, darkcolor=D.control, arrowsize=px(10), gripcount=0)
        style.map(name, background=[("active", D.separator_strong)], lightcolor=[("active", D.separator_strong)],
                  darkcolor=[("active", D.separator_strong)])


def enable_dpi_awareness() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def dark_title_bar(root: tk.Tk) -> None:
    """系統標題列也用深色（Windows 10 20H1 以後 / macOS），整個視窗才是一致的暗房。"""
    if sys.platform == "win32":
        try:
            import ctypes
            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value),
                                                              ctypes.sizeof(value)) == 0:
                    break
        except (AttributeError, OSError):
            pass
    elif IS_MAC:
        try:
            root.tk.call("::tk::unsupported::MacWindowStyle", "appearance", root, "darkaqua")
        except tk.TclError:
            pass
