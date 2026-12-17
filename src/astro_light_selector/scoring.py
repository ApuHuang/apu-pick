"""以「最佳範本」為基準的綜合評分挑片。

流程：
1. 每個指標各取整批最好的前 top_frac（預設 10%）平均，組成「範本」；至少取 min_top 張（預設 3），
   不然張數少時（不到 25 張）範本只有一張，那一張剛好特別好就會把其他的全部比下去。
2. 每張影像每個指標換算成相對範本的比例（範本 = 1.0，上限 1.0），加權後 ×100 得到分數。
3. 用 KDE 找分數分布的峰值（眾數），找不到就退回中位數。
4. keep 門檻 = max(眾數 − margin_k × MAD, 100 × pass_pct)：
   平常由眾數決定；整批偏差、眾數掉到及格線以下時，由及格線頂住。
   MAD 有下限 min_mad，避免整批很一致時門檻貼著眾數。
5. 使用者也可以直接指定門檻，取代第 4 步：
   min_score：分數低於此值就 reject；keep_best：只留分數最高的前幾成。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.stats import gaussian_kde

from .metrics import FrameMetrics


METRICS = ("fwhm", "eccentricity", "n_stars", "background", "snr")
# 建議權重：用 NGC7635 對照肉眼挑片調出來的。SNR 預設 0（0.4 新增，不改變原本的結果），使用者可自己打開
# 星點拖尾的上限（metrics.star_trail）：超過就淘汰，不跟同組比，整批都拖尾也抓得到。
# 用 10 組實拍約 1,100 張定的：正常片 1.1～1.4，單眼配鏡頭到 1.6，有拖尾的 1.6～5
DEFAULT_MAX_TRAIL = 1.6
DEFAULT_WEIGHTS = {"fwhm": 0.35, "eccentricity": 0.30, "n_stars": 0.20, "background": 0.15, "snr": 0.0}


@dataclass
class ScoreConfig:
    top_frac: float = 0.10     # 每個指標取最好的前幾 % 當範本
    min_top: int = 3           # 範本至少取幾張（整組不到這麼多張就全部都算）
    pass_pct: float = 0.80     # 及格線：範本分數的百分比
    margin_k: float = 1.5      # 眾數往下容許幾個 MAD
    # MAD 下限（分數點數）：整批品質很一致時 MAD 會縮到 0.x，不加下限會把只差零點幾分的正常片 reject
    min_mad: float = 2.0
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    min_score: float | None = None   # 直接指定 keep 門檻（0~100）
    keep_best: float | None = None   # 只留能評分的影像中分數最高的這個比例（0~1]
    max_trail: float | None = DEFAULT_MAX_TRAIL   # 星點拖尾上限；None = 不檢查


@dataclass
class ScoreResult:
    scores: dict[str, float]          # file -> 分數（0~100）
    components: dict[str, dict[str, float]]  # file -> 各指標的比例
    reference: dict[str, float]       # 範本的各指標值
    mode: float                       # 分數眾數（KDE 峰值）
    mad: float
    threshold: float                  # keep 門檻
    pass_line: float                  # 及格線 = 100 × pass_pct
    method: str                       # 門檻怎麼來的：mode / pass_line / min_score / keep_best


def _top_mean(values: np.ndarray, frac: float, lower_is_better: bool, min_top: int = 1) -> float:
    n = max(1, int(round(len(values) * frac)), min(min_top, len(values)))
    ordered = np.sort(values)
    top = ordered[:n] if lower_is_better else ordered[-n:]
    return float(top.mean())


def _ratio(metric: str, value: float, ref: float) -> float:
    """換算成 0~1 的相對品質，1 = 跟範本一樣好。"""
    if metric == "fwhm" or metric == "background":
        r = ref / value if value > 0 else 0.0
    elif metric == "eccentricity":
        r = (1.0 - value) / (1.0 - ref) if ref < 1.0 else 0.0
    elif metric in ("n_stars", "snr"):
        r = value / ref if ref > 0 else 0.0
    else:
        raise KeyError(metric)
    return float(np.clip(r, 0.0, 1.0))


def _mode(scores: np.ndarray) -> float:
    if len(scores) < 5 or np.ptp(scores) == 0:
        return float(np.median(scores))
    try:
        kde = gaussian_kde(scores)
        grid = np.linspace(scores.min(), scores.max(), 512)
        return float(grid[np.argmax(kde(grid))])
    except (np.linalg.LinAlgError, ValueError):
        return float(np.median(scores))


def score_frames(frames: list[FrameMetrics], cfg: ScoreConfig) -> ScoreResult:
    ok = [f for f in frames if f.error is None and np.isfinite(f.fwhm) and np.isfinite(f.eccentricity)]
    if not ok:
        raise ValueError("沒有任何一張能量測，無法評分")

    lower_is_better = {"fwhm": True, "eccentricity": True, "n_stars": False, "background": True, "snr": False}
    columns = {m: np.array([getattr(f, m) for f in ok], dtype=float) for m in cfg.weights}
    reference = {m: _top_mean(columns[m], cfg.top_frac, lower_is_better[m], cfg.min_top) for m in cfg.weights}

    total_w = sum(cfg.weights.values())
    scores: dict[str, float] = {}
    components: dict[str, dict[str, float]] = {}
    for f in ok:
        comp = {m: _ratio(m, getattr(f, m), reference[m]) for m in cfg.weights}
        components[f.file] = comp
        scores[f.file] = 100.0 * sum(cfg.weights[m] * comp[m] for m in cfg.weights) / total_w

    arr = np.array(list(scores.values()))
    mode = _mode(arr)
    mad = max(float(np.median(np.abs(arr - np.median(arr))) * 1.4826), cfg.min_mad)
    pass_line = 100.0 * cfg.pass_pct
    by_mode = mode - cfg.margin_k * mad
    if cfg.min_score is not None:
        threshold, method = cfg.min_score, "min_score"
    elif cfg.keep_best is not None:
        # 第 n 高的分數當門檻；同分的都會留下，所以可能比 n 張多一點
        n = max(1, int(round(len(arr) * cfg.keep_best)))
        threshold, method = float(np.sort(arr)[::-1][min(n, len(arr)) - 1]), "keep_best"
    elif pass_line > by_mode:
        threshold, method = pass_line, "pass_line"
    else:
        threshold, method = by_mode, "mode"

    return ScoreResult(
        scores=scores, components=components, reference=reference,
        mode=mode, mad=mad, threshold=threshold, pass_line=pass_line, method=method,
    )
