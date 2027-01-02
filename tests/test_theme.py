"""不用開視窗就能驗證的介面細節：色票對比、圖表的字型、組名與檔名的省略、放大圖的位置、設定檔壞掉時照樣能開。"""

import sys

import numpy as np
import pytest

from astro_light_selector.theme import Darkroom


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    """WCAG 的對比（1~21）；內文至少要 4.5。"""
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("text", ["label", "secondary", "accent", "beta", "success", "reject"])
def test_text_is_readable_on_every_surface(text: str):
    D = Darkroom
    for surface in ("canvas", "chrome", "rail", "panel", "group_header", "list_bg", "selected_step"):
        ratio = _contrast(getattr(D, text), getattr(D, surface))
        assert ratio >= 4.5, f"{text} 在 {surface} 上只有 {ratio:.1f}:1"


def test_text_is_readable_on_controls():
    D = Darkroom
    pairs = [(D.secondary, D.control), (D.label, D.control), (D.label, D.hover), (D.label, D.selection),
             ("#ffffff", D.segment_on)]
    pairs += [("#ffffff", getattr(D, name)) for name in ("prominent", "prominent_hover", "prominent_pressed")]
    for text, surface in pairs:
        assert _contrast(text, surface) >= 4.5, f"{text} 在 {surface} 上只有 {_contrast(text, surface):.1f}:1"


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="只支援 Windows 和 Mac")
def test_chart_font_has_every_character():
    """圖表只用字型清單裡第一個找得到的，缺的字會畫成方塊：介面上的每一個中文字它都要有。"""
    pytest.importorskip("matplotlib")
    from matplotlib import font_manager

    from astro_light_selector import plot  # noqa: F401  匯入時設定圖表的字型
    from astro_light_selector.i18n import _ZH

    needed = {c for text in _ZH.values() for c in text if ord(c) >= 0x3000} | set("°…—")
    path = font_manager.findfont(font_manager.FontProperties())
    missing = needed - {chr(c) for c in font_manager.get_font(path).get_charmap()}
    assert not missing, f"{path} 缺 {len(missing)} 個字：{''.join(sorted(missing))[:40]}"


def test_short_labels_keep_only_what_differs():
    from astro_light_selector.grouping import short_labels
    from astro_light_selector.i18n import tr

    sep = tr("group.sep")
    a, b = sep.join(["Ha", "300s", "2026-09-05"]), sep.join(["Ha", "300s", "2026-09-06"])
    assert short_labels([a, b]) == {a: "2026-09-05", b: "2026-09-06"}
    assert short_labels([a]) == {a: a}           # 只有一組：照原樣
    assert short_labels([]) == {}
    # 某一組的每一段別組也都有時，不能變成空白
    c = sep.join(["Ha", "300s"])
    assert short_labels([a, c])[c] == c


def test_common_head_of_file_names():
    from astro_light_selector.gui import common_head

    names = [f"Light_NGC7635_300.0s_Bin1_{i:04d}.fit" for i in range(1, 12)]
    assert names[0][common_head(names):] == "0001.fit"          # 切在分隔符號後面，編號完整留著
    assert common_head(["DSC00001.ARW", "DSC00002.ARW"]) == 0   # 太短、沒有分隔符號：不省略
    assert common_head(names[:1]) == 0                          # 只有一張
    assert common_head(["Light_M42_0001.fit", "Flat_M42_0001.fit"]) == 0


def test_closeup_box_matches_the_closeup():
    from astro_light_selector.preview import Preview, closeup, closeup_box

    image = np.zeros((300, 400), np.uint8)
    image[150, 200] = 255
    preview = Preview.__new__(Preview)
    object.__setattr__(preview, "image", image)
    x0, y0, x1, y1 = closeup_box(preview, 0.5, 0.5, 100, 60)
    assert (x0, y0, x1, y1) == pytest.approx((150 / 400, 120 / 300, 250 / 400, 180 / 300))
    crop = closeup(preview, 0.5, 0.5, 100, 2, 60)
    assert crop.size == (200, 120) and np.asarray(crop.convert("L")).max() == 255
    # 點在角落：範圍往內移，不會跑到照片外面，大小不變
    assert closeup_box(preview, 0.0, 0.0, 100, 60) == pytest.approx((0, 0, 100 / 400, 60 / 300))
    assert closeup_box(preview, 1.0, 1.0, 100, 60) == pytest.approx((300 / 400, 240 / 300, 1, 1))
    # 沒給高度就是正方形，跟以前一樣
    assert closeup(preview, 0.5, 0.5, 100).size == (200, 200)


@pytest.mark.parametrize("content", ["", "{ 壞掉", "[1, 2, 3]", '"文字"', "null", "42"])
def test_broken_settings_file_counts_as_empty(content: str, tmp_path, monkeypatch):
    from astro_light_selector import settings

    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    settings.settings_path().write_text(content, encoding="utf-8")
    assert settings.load_settings() == {}
    settings.save_settings(language="en")        # 存得回去，下次就正常了
    assert settings.load_settings() == {"language": "en"}


def test_settings_of_the_wrong_type_fall_back_to_the_default():
    from astro_light_selector.settings import choice, number, section

    for bad in (None, "很多", "", [2], {"s": 2}, float("nan"), float("inf"), -1, 31, 10 ** 400):
        assert number({"v": bad}, "v", 2.0, 0, 30) == 2.0
    assert number({}, "v", 2.0, 0, 30) == 2.0
    assert number({"v": 0}, "v", 2.0, 0, 30) == 0 and number({"v": "7.5"}, "v", 2.0, 0, 30) == 7.5
    for bad in (None, 5, "c", ["a"], {"a": 1}):
        assert choice({"v": bad}, "v", ("a", "b"), "a") == "a"
        assert choice({"v": bad}, "v", {"a": 1, "b": 2}, None) is None
    assert choice({"v": "b"}, "v", ("a", "b"), "a") == "b"
    assert section({"v": {"x": 1}}, "v") == {"x": 1}
    for data in (None, 5, "文字", [1], {}, {"v": [1]}, {"v": None}):     # 整組都不是
        assert section(data, "v") == {}
        assert number(data, "w", 2.0, 0, 30) == 2.0 and choice(data, "w", ("a", "b"), "b") == "b"
