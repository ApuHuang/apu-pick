"""畫出各指標隨拍攝順序的變化，保留 / 淘汰分色，方便肉眼確認門檻合不合理。

需要 matplotlib（選用相依：pip install matplotlib）。不經過 pyplot，
同一套畫法可以存成 PNG（淺色），也可以畫在視窗介面裡（深色，與 APU Astro 的暗房主題一致）。
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.transforms import Bbox, TransformedBbox, blended_transform_factory

from .grouping import short_labels
from .i18n import tr
from .selector import Decision
from .theme import Darkroom

# 各格要畫的指標，標題用 tr(f"plot.{key}")
PANELS = ["score", "fwhm", "eccentricity", "n_stars", "background", "snr", "altitude"]

LIGHT = {
    "bg": "white", "axes": "white", "text": "#1a1a1a", "muted": "gray", "spine": "#555555",
    "grid": "#d9d9d9", "keep": "#2a7fd4", "reject": "#e0533d", "threshold": "#e0533d",
    "legend": "white",
}
# 暗房配色：跟視窗用同一份色票
DARK = {
    "bg": Darkroom.list_bg, "axes": Darkroom.chrome, "text": Darkroom.label, "muted": Darkroom.secondary,
    "spine": Darkroom.separator_strong, "grid": Darkroom.separator, "keep": Darkroom.accent,
    "reject": Darkroom.reject, "threshold": Darkroom.beta, "legend": Darkroom.group_header,
}

# 中文字型，matplotlib 只用第一個找得到的：Windows 是微軟正黑體，Mac 是蘋方。
# 有的 Mac 找不到蘋方，就用系統內建的黑體、Arial Unicode MS；全都沒有才用預設，中文會變成方塊
matplotlib.rcParams["font.sans-serif"] = [
    "Microsoft JhengHei", "PingFang TC", "Heiti TC", "Arial Unicode MS", "Noto Sans CJK TC", "DejaVu Sans",
]
matplotlib.rcParams["axes.unicode_minus"] = False


def _value(d: Decision, key: str) -> float:
    v = d.score if key == "score" else getattr(d.metrics, key)
    return float("nan") if v is None else float(v)


def _robust_limits(y: np.ndarray) -> tuple[float, float] | None:
    """用 2%~98% 分位數定 y 軸範圍，讓天亮、雲那幾張極端值不會把整格壓扁。"""
    y = y[np.isfinite(y)]
    if len(y) < 5:
        return None
    lo, hi = np.percentile(y, [2, 98])
    pad = max(hi - lo, abs(hi) * 0.02, 1e-9) * 0.3
    lo, hi = lo - pad, hi + pad
    if y.min() >= lo and y.max() <= hi:
        return None
    return lo, hi


def _panel_style(ax, name: str, theme: dict) -> None:
    """一格的底色、格線與名稱。名稱橫著寫在左邊（單位換行），矮的格子也看得清楚。"""
    ax.set_facecolor(theme["axes"])
    for spine in ax.spines.values():
        spine.set_color(theme["spine"])
        spine.set_linewidth(0.6)
    ax.tick_params(colors=theme["spine"], labelcolor=theme["muted"], labelsize=7.5, length=2.5, width=0.6)
    ax.set_ylabel(name.replace(" (", "\n("), rotation=0, ha="right", va="center", labelpad=6, fontsize=8.5,
                  color=theme["text"])
    ax.grid(color=theme["grid"], linewidth=0.6)
    ax.set_axisbelow(True)


def _draw_altitude(ax, ordered: list[Decision], x: np.ndarray, keep: np.ndarray, theme: dict) -> bool:
    """目標仰角（保留 / 淘汰分色）加上月亮仰角（只畫在地平線上的時候），月相變了就標一次。回傳有沒有畫月亮。"""
    alt = np.array([np.nan if d.metrics.altitude is None else d.metrics.altitude for d in ordered])
    moon = np.array([np.nan if d.metrics.moon_alt is None else d.metrics.moon_alt for d in ordered])
    up = moon > 0
    ax.scatter(x[up], moon[up], s=6, c=theme["muted"])
    ax.scatter(x[keep], alt[keep], s=10, c=theme["keep"])
    ax.scatter(x[~keep], alt[~keep], s=14, c=theme["reject"], marker="x", linewidths=1)
    # 月相一晚只差一點點，換晚（差 5% 以上）才再標
    shown = None
    for i, d in enumerate(ordered):
        p = d.metrics.moon_illum
        if p is None or (shown is not None and abs(p - shown) < 0.05):
            continue
        shown = p
        ax.annotate(tr("plot.moon_phase", p=p * 100), (i, 1), xycoords=("data", "axes fraction"),
                    xytext=(3, -3), textcoords="offset points", va="top", fontsize=7, color=theme["muted"])
    ax.set_ylim(min(0.0, float(np.nanmin(alt)) - 5), 90)
    return bool(up.any())


def _label_groups(axes, ordered: list[Decision], theme: dict) -> None:
    """換組的地方畫分隔線；組名寫在最上面一格的上方，不會蓋到資料點。好幾組時只寫各組不一樣的那幾段，
    還是比那一組寬的就切掉，不壓到隔壁。"""
    starts = [i for i, d in enumerate(ordered) if i == 0 or d.group != ordered[i - 1].group]
    names = short_labels(dict.fromkeys(d.group for d in ordered))
    top = axes[0]
    if any(names.values()):
        top.set_title(" ", fontsize=7.5, pad=3)  # 留出組名的高度
    above = blended_transform_factory(top.transData, top.transAxes)
    for start, end in zip(starts, starts[1:] + [len(ordered)]):
        if start > 0:
            for ax in axes:
                ax.axvline(start - 0.5, color=theme["spine"], lw=0.8)
        name = names[ordered[start].group]
        if name:
            label = top.annotate(name, (start - 0.5, 1), xycoords=("data", "axes fraction"), xytext=(2, 4),
                                 textcoords="offset points", va="bottom", fontsize=7.5, color=theme["muted"],
                                 annotation_clip=False)
            label.set_in_layout(False)
            if end < len(ordered):  # 最後一組右邊沒有別的組，不用切
                label.set_clip_box(TransformedBbox(Bbox([[start - 0.5, 0], [end - 0.5, 3]]), above))
                label.set_clip_on(True)


def draw_decisions(fig: Figure, decisions: list[Decision], thresholds: dict[str, float] | None = None,
                   dark: bool = False) -> list[Decision]:
    """清掉 fig 重畫：依分組、DATE-OBS 排序的多格圖。

    thresholds: {分組標籤: 保留門檻}，評分模式時在分數格畫出門檻線。
    回傳畫出來的順序：x 座標 i 就是第 i 張（視窗點趨勢圖時用來找是哪一張）。
    """
    theme = DARK if dark else LIGHT
    fig.clear()
    fig.set_facecolor(theme["bg"])
    if not decisions:
        return []
    # 先依分組、再依時間，同組連在一起（LRGB 輪流拍時才不會切得零零碎碎）
    ordered = sorted(decisions, key=lambda d: (d.group, d.metrics.date_obs or "", d.metrics.file))
    x = np.arange(len(ordered))
    keep = np.array([d.keep for d in ordered])
    colors = np.where(keep, theme["keep"], theme["reject"])
    panels = [p for p in PANELS
              if (p != "score" or any(d.score is not None for d in ordered))
              and (p != "altitude" or any(d.metrics.altitude is not None for d in ordered))]
    # 圖例放在圖的外面（右上角），不蓋到資料點：保留是圓點、淘汰是叉叉，不只靠顏色分
    legend = [Line2D([], [], linestyle="", marker="o", markersize=4, color=theme["keep"], label=tr("term.keep")),
              Line2D([], [], linestyle="", marker="x", markersize=4.5, color=theme["reject"], label=tr("term.reject"))]

    axes = np.atleast_1d(fig.subplots(len(panels), 1, sharex=True))
    for ax, key in zip(axes, panels):
        _panel_style(ax, tr(f"plot.{key}"), theme)
        if key == "altitude":
            if _draw_altitude(ax, ordered, x, keep, theme):
                legend.append(Line2D([], [], linestyle="", marker="o", markersize=3, color=theme["muted"],
                                     label=tr("plot.moon")))
            continue
        y = np.array([_value(d, key) for d in ordered])
        lim = _robust_limits(y)
        if lim is not None:
            lo, hi = lim
            # 超出範圍的點貼在邊上，用三角形標示
            over, under = y > hi, y < lo
            ax.scatter(x[over], np.full(over.sum(), hi), s=18, c=colors[over], marker="^", clip_on=False)
            ax.scatter(x[under], np.full(under.sum(), lo), s=18, c=colors[under], marker="v", clip_on=False)
            y = np.where(over | under, np.nan, y)
            ax.set_ylim(lo, hi)
        ax.scatter(x[keep], y[keep], s=10, c=theme["keep"])
        ax.scatter(x[~keep], y[~keep], s=14, c=theme["reject"], marker="x", linewidths=1)
        if key == "score" and thresholds:
            for group, th in thresholds.items():
                idx = [i for i, d in enumerate(ordered) if d.group == group]
                if idx:
                    ax.hlines(th, min(idx) - 0.5, max(idx) + 0.5, colors=theme["threshold"], linestyles="--", lw=1)
            legend.insert(2, Line2D([], [], linestyle="--", linewidth=1, color=theme["threshold"],
                                    label=tr("gui.metric.threshold")))
    edge = max(0.5, len(ordered) * 0.01)
    axes[-1].set_xlim(-0.5 - edge, len(ordered) - 0.5 + edge)
    axes[-1].set_xlabel(tr("plot.xlabel"), color=theme["muted"], fontsize=8)
    _label_groups(axes, ordered, theme)

    n_keep = int(keep.sum())
    fig.suptitle(tr("plot.title", n=len(ordered), keep=n_keep, reject=len(ordered) - n_keep),
                 x=0.01, ha="left", fontsize=10, color=theme["text"])
    fig.legend(handles=legend, loc="outside upper right", ncols=len(legend), frameon=False, fontsize=8,
               labelcolor=theme["text"], handletextpad=0.3, columnspacing=1.4)
    return ordered


def plot_decisions(decisions: list[Decision], path: Path, thresholds: dict[str, float] | None = None) -> None:
    """畫好存成 PNG（淺色，方便列印）。"""
    fig = Figure(figsize=(12, 2.2 * len(PANELS)), layout="constrained")
    draw_decisions(fig, decisions, thresholds)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110, facecolor=fig.get_facecolor())
