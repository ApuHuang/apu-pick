"""清單右邊「直方圖」「像場」兩頁的圖。數字和說明文字在 detail.py（那邊不引用 matplotlib）。"""

from __future__ import annotations

import math

import numpy as np
from matplotlib.figure import Figure

from .detail import quad_points
from .field import CORNERS, GRID, FieldResult
from .i18n import tr
from .plot import DARK
from .preview import Preview


def _style(ax, theme: dict) -> None:
    ax.set_facecolor(theme["axes"])
    for spine in ax.spines.values():
        spine.set_color(theme["spine"])
    ax.tick_params(colors=theme["spine"], labelcolor=theme["muted"], labelsize=7)
    ax.grid(color=theme["grid"], linewidth=0.6)
    ax.set_axisbelow(True)


_CHANNEL_COLORS = ("#ff6b6b", "#5cd65c", "#5cadff")


def draw_histogram(fig: Figure, preview: Preview | None, stretched: bool = True, luminance: bool = False) -> None:
    """這一張照片的直方圖。

    stretched：拉伸後（跟預覽同一套拉伸，0~255，像一般修圖軟體）；否則拉伸前的線性 ADU（x、y 都用對數，
    背景的山峰和亮星都看得到，標出背景和飽和線）。luminance：彩色的合成一條亮度，不分 R、G、B。
    """
    theme = DARK
    fig.clear()
    fig.set_facecolor(theme["bg"])
    ax = fig.subplots()
    _style(ax, theme)
    if preview is None or preview.hist is None:
        ax.text(0.5, 0.5, tr("gui.hist.loading"), color=theme["muted"], ha="center", va="center",
                transform=ax.transAxes, fontsize=8)
        ax.set_xticks([])
        ax.set_yticks([])
        return
    color_image = len(preview.hist) == 3 and not luminance
    if stretched:
        rows = preview.stretched_hist if color_image else [preview.stretched_lum]
        edges = np.linspace(0, 255, 257)
    else:
        rows = preview.hist if color_image else [preview.hist_lum]
        edges = preview.hist_edges
    colors = _CHANNEL_COLORS if color_image else (theme["text"],)
    for counts, color in zip(rows, colors):
        if stretched:
            ax.stairs(counts, edges, color=color, linewidth=1, fill=True, alpha=0.25 if color_image else 0.35)
            ax.stairs(counts, edges, color=color, linewidth=1)
        else:
            ax.stairs(np.maximum(counts, 0.8), edges, color=color, linewidth=1)
    if stretched:
        ax.set_xlim(0, 255)
        ax.set_ylim(bottom=0)
        ax.set_yticks([])
        ax.set_xlabel(tr("gui.hist.stretched_axis"), color=theme["muted"], fontsize=7)
    else:
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_ylim(bottom=0.8)
        ax.axvline(float(np.mean(preview.background)), color=theme["muted"], linestyle="--", linewidth=0.8,
                   label=tr("gui.hist.background"))
        if preview.saturation:
            ax.axvline(preview.saturation, color=theme["reject"], linewidth=1, label=tr("gui.hist.saturation"))
        ax.set_xlabel(tr("gui.hist.adu"), color=theme["muted"], fontsize=7)
        legend = ax.legend(loc="upper right", fontsize=7, facecolor=theme["legend"], edgecolor=theme["spine"])
        for text in legend.get_texts():
            text.set_color(theme["text"])
    fig.tight_layout(pad=0.6)


def _empty_axes(fig: Figure):
    theme = DARK
    fig.clear()
    fig.set_facecolor(theme["bg"])
    ax = fig.subplots()
    ax.set_facecolor(theme["axes"])
    for spine in ax.spines.values():
        spine.set_color(theme["spine"])
    ax.set_xticks([])
    ax.set_yticks([])
    return ax


def draw_field(fig: Figure, result: FieldResult | None, message: str = "", view: str = "grid") -> None:
    """像場。view="grid"：實際照片的九宮格，每格標那一區的星點大小；view="quad"：像場四邊形。"""
    if result is None:
        ax = _empty_axes(fig)
        ax.text(0.5, 0.5, message, color=DARK["muted"], ha="center", va="center", transform=ax.transAxes,
                fontsize=8, wrap=True)
        return
    if view == "quad" or result.tiles is None:
        _draw_field_quad(fig, result)
    else:
        _draw_field_grid(fig, result)


def _draw_field_grid(fig: Figure, result: FieldResult) -> None:
    """九宮格：照片四角、四邊中點、正中央各一塊拼在一起，左上角標那一區的 FWHM（px）；最大的那個角標紅色。"""
    theme = DARK
    ax = _empty_axes(fig)
    tiles = result.tiles
    t = tiles[0][0].shape[0]
    gap = max(2, t // 32)
    size = GRID * t + (GRID - 1) * gap
    mosaic = np.full((size, size), 70, dtype=np.uint8)   # 格線的灰
    for r in range(GRID):
        for c in range(GRID):
            y, x = r * (t + gap), c * (t + gap)
            mosaic[y:y + t, x:x + t] = tiles[r][c][:t, :t]
    ax.imshow(mosaic, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
    worst = result.worst_corner
    worst_cell = CORNERS.get(worst) if worst else None
    for r, row in enumerate(result.cells):
        for c, cell in enumerate(row):
            x, y = c * (t + gap) + t * 0.05, r * (t + gap) + t * 0.05
            text = f"{cell.fwhm:.2f}" if cell is not None else "—"
            color = theme["reject"] if (r, c) == worst_cell else theme["text"] if cell is not None else theme["muted"]
            ax.text(x, y, text, color=color, ha="left", va="top", fontsize=8,
                    bbox={"facecolor": "#000000", "alpha": 0.6, "edgecolor": "none", "pad": 1.5})
    ax.set_xlim(-0.5, size - 0.5)
    ax.set_ylim(size - 0.5, -0.5)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.tight_layout(pad=0.4)


def _draw_field_quad(fig: Figure, result: FieldResult) -> None:
    """像場四邊形：虛線是完全平整的樣子，實線是量到的（哪個角星點大就往外凸）。九個位置標 FWHM，短線是星點拉長的方向。"""
    theme = DARK
    ax = _empty_axes(fig)
    ax.plot([-1, 1, 1, -1, -1], [-1, -1, 1, 1, -1], color=theme["muted"], linewidth=0.8, linestyle="--")
    points = quad_points(result)
    if points is not None:
        order = ("tl", "tr", "br", "bl")
        xs = [points[k][0] for k in order]
        ys = [points[k][1] for k in order]
        ax.fill(xs, ys, color=theme["keep"], alpha=0.12)
        ax.plot(xs + xs[:1], ys + ys[:1], color=theme["keep"], linewidth=1.6)
        ax.scatter(xs, ys, color=theme["keep"], s=14, zorder=3)
    names = {pos: name for name, pos in CORNERS.items()}
    worst = result.worst_corner
    for r, row in enumerate(result.cells):
        for c, cell in enumerate(row):
            dx, dy = c - GRID // 2, r - GRID // 2
            name = names.get((r, c))
            if name is not None and points is not None:   # 角落：數字放在頂點外側
                px, py = points[name]
                tx, ty = px + dx * 0.34, py + dy * 0.24
            elif (dx, dy) == (0, 0) or points is None:
                tx, ty = dx * 1.34, dy * 1.24
            else:   # 四邊：數字放在那一邊兩個頂點裡比較凸的那個外面，才不會壓到線
                side = [p for k, p in points.items() if (dx and CORNERS[k][1] - GRID // 2 == dx)
                        or (dy and CORNERS[k][0] - GRID // 2 == dy)]
                tx = dx * (max(1.0, *(abs(p[0]) for p in side)) + 0.36) if dx else 0.0
                ty = dy * (max(1.0, *(abs(p[1]) for p in side)) + 0.26) if dy else 0.0
            if cell is None:
                ax.text(tx, ty, "—", color=theme["muted"], ha="center", va="center", fontsize=9)
                continue
            color = theme["reject"] if name is not None and name == worst else theme["text"]
            ax.text(tx, ty - 0.09, f"{cell.fwhm:.2f}", color=color, ha="center", va="center", fontsize=9)
            half = 0.16 * min(1.0, cell.eccentricity) * cell.alignment   # 星點拉長的方向，越長拉得越多
            ex, ey = math.cos(cell.angle) * half, math.sin(cell.angle) * half
            ax.plot([tx - ex, tx + ex], [ty + 0.13 - ey, ty + 0.13 + ey], color=theme["muted"], linewidth=1.6,
                    solid_capstyle="round")
    ax.set_xlim(-2.15, 2.15)
    ax.set_ylim(1.95, -1.95)   # 影像方向：上面是照片的上緣
    ax.set_aspect("equal", adjustable="box")
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.tight_layout(pad=0.4)
