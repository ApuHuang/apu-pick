"""視窗介面的流程測試：不點滑鼠，直接呼叫按鈕背後的方法，確認量測 → 調門檻 → 搬移 → 還原都對。"""

import time
import tkinter as tk
from pathlib import Path

import pytest

from .synth import make_session


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path_factory, monkeypatch):
    """測試不能動到使用者真正的設定檔，也要把語言還原成預設。"""
    from astro_light_selector import i18n, settings

    cfg = tmp_path_factory.mktemp("config")
    monkeypatch.setattr(settings, "config_dir", lambda: cfg)
    yield cfg
    i18n.set_language(i18n.DEFAULT_LANGUAGE)


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    """所有對話框都換成假的：沒人能按的雲端機器上，真的對話框會讓測試永遠卡住。

    詢問一律回答「是」並記下內容；錯誤、警告記下來，_pump 看到就讓測試失敗。
    """
    from astro_light_selector import gui

    _ERRORS.clear()
    record = {"asked": [], "errors": _ERRORS}
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda title, msg: record["asked"].append(msg) or True)
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda title, msg: _ERRORS.append(msg))
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, msg: _ERRORS.append(msg))
    return record


_ERRORS: list[str] = []


@pytest.fixture(scope="session")
def tk_root():
    """整個測試只建一個 Tk：同一個行程反覆建立、關閉 Tk，Windows 偶爾找不到 tk.tcl，Mac 上會卡住。"""
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"沒有圖形環境：{exc}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def make_app(tk_root):
    """建立 PickView；測試結束時停掉它的計時器、刪掉它，下一個測試再用同一個 Tk。"""
    from astro_light_selector import gui

    apps = []

    def make(folder):
        app = gui.PickView(tk_root, tk_root, str(folder))
        app.pack(fill="both", expand=True)
        apps.append(app)
        return app

    yield make
    for app in apps:
        app.close()
        app.destroy()


def _pump(root: tk.Tk, cond, timeout: float = 180) -> None:
    """跑 Tk 的事件迴圈直到 cond() 成立；程式跳出錯誤對話框就直接失敗。"""
    end = time.monotonic() + timeout
    while not cond():
        root.update()
        if _ERRORS:
            pytest.fail("程式顯示了錯誤：\n" + "\n".join(_ERRORS))
        if time.monotonic() > end:
            raise TimeoutError
        time.sleep(0.02)


def test_gui_measure_adjust_move_restore(tmp_path: Path, make_app, dialogs):
    files = make_session(tmp_path)
    app = make_app(tmp_path)
    root = app.root
    assert app.selection is None
    app.workers_var.set("2")  # 走多核心那條路
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())

    assert (tmp_path / "selection_report.csv").is_file()
    assert len(app.selection.decisions) == len(files["good"]) + len(files["bad"])
    rejected = {Path(d.metrics.file).name for d in app.selection.decisions if not d.keep}
    assert rejected == {p.name for p in files["bad"]}
    assert "淘汰 3" in app.summary_var.get()
    assert len(app.tree.get_children()) == 11
    app.only_reject_var.set(True)
    assert len(app.tree.get_children()) == 3

    # 改成最低分數 0：量得出來的都變 keep（只剩星點拖尾的絕對上限），畫面在延遲後自動更新
    app.method_var.set("min_score")
    app.min_score_var.set("0")
    _pump(root, lambda: app._apply_job is None)
    kept = {Path(d.metrics.file).name for d in app.selection.decisions if d.keep}
    assert kept == {p.name for p in files["good"]} | {"bad_seeing.fits", "bad_cloud.fits"}

    # 改回自動門檻後搬移
    app.method_var.set("auto")
    _pump(root, lambda: app._apply_job is None)
    app._move()
    assert "3 張淘汰片" in dialogs["asked"][-1]
    assert sorted(p.name for p in (tmp_path / "rejected").glob("*.fits")) == sorted(p.name for p in files["bad"])

    app._restore()
    assert all(p.exists() for p in files["good"] + files["bad"])

    # 重新打開同一個資料夾：直接讀上次的結果，不用重新量
    app._set_folder(tmp_path)
    assert app.selection is not None and len(app.selection.decisions) == 11
    assert "已讀取上次的量測結果" in app.status_var.get()


def test_gui_bad_threshold_input_is_ignored(tmp_path: Path, make_app):
    make_session(tmp_path, n_good=3)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    before = app.selection

    app.method_var.set("keep_best")
    app.keep_best_var.set(0)  # 一張都不留：不合理
    _pump(root, lambda: app._apply_job is None)
    assert app.selection is before
    assert "門檻數字不合理" in app.status_var.get()


def test_gui_switch_language_keeps_results(tmp_path: Path, make_app, isolated_settings: Path):
    import json

    from astro_light_selector import i18n

    files = make_session(tmp_path, n_good=5)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    n_reject = sum(not d.keep for d in app.selection.decisions)
    assert f"淘汰 {n_reject}" in app.summary_var.get()
    app.nb.select(1)
    chosen = app.tree.get_children()[2]
    app.tree.selection_set(chosen)
    root.update()

    app._set_language("en")
    _pump(root, lambda: i18n.get_language() == "en" and app.measure_btn.winfo_exists())
    # 留在原本那一頁、選著原本那一張
    assert app.nb.index("current") == 1 and app.rail.current == 1 and app.tree.selection() == (chosen,)
    # 結果沒丟，文字全換成英文
    assert len(app.selection.decisions) == len(files["good"]) + len(files["bad"])
    assert f"{n_reject} rejected" in app.summary_var.get()
    assert app.status_var.get().startswith("Done:")
    assert app.measure_btn.cget("text") == "Measure Again"
    assert app.metrics["rejected"].value.cget("text") == str(n_reject)
    first = app.tree.get_children()[0]
    assert app.tree.set(first, "result") in ("Keep", "Reject")
    reasons = [app.tree.set(i, "reason") for i in app.tree.get_children() if app.tree.set(i, "reason")]
    assert reasons and all("分數" not in r and "弱項" not in r for r in reasons)
    assert json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))["language"] == "en"

    app._set_language("zh")
    _pump(root, lambda: i18n.get_language() == "zh" and app.measure_btn.winfo_exists())
    assert f"淘汰 {n_reject}" in app.summary_var.get()


def test_gui_view_is_embeddable(tmp_path: Path, tk_root):
    """PickView 要能嵌進整合版的分頁：不綁全域事件、重建與關閉只動自己，語言切換可以交給外面。"""
    from astro_light_selector import gui, i18n

    make_session(tmp_path, n_good=3)
    neighbour = tk.Frame(tk_root)  # 同一個視窗裡別套的畫面
    neighbour.pack()
    asked: list[str] = []
    view = gui.PickView(tk_root, tk_root, str(tmp_path), on_language=asked.append)
    view.pack(fill="both", expand=True)
    try:
        for sequence in ("<Button-1>", "<Escape>", "<MouseWheel>", "<Control-o>"):
            assert not tk_root.bind_all(sequence)

        view._set_language("en")
        _pump(tk_root, lambda: asked == ["en"])
        assert i18n.get_language() == "zh"  # 交給外面決定，View 自己不換

        view.rebuild()
        assert neighbour.winfo_exists()
        assert view.is_busy() is False
    finally:
        view.close()
        view.destroy()
    assert neighbour.winfo_exists()
    neighbour.destroy()

    quiet = gui.PickView(tk_root, tk_root, show_language=False)
    try:
        assert not any(isinstance(w, gui.Segmented) and "zh" in w.labels for w in _descendants(quiet))
    finally:
        quiet.close()
        quiet.destroy()


def _descendants(widget: tk.Misc) -> list[tk.Misc]:
    out = []
    for child in widget.winfo_children():
        out += [child, *_descendants(child)]
    return out


def test_gui_custom_weights(tmp_path: Path, make_app, isolated_settings: Path):
    import json

    make_session(tmp_path)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    default_scores = {d.metrics.file: d.score for d in app.selection.decisions}
    assert app.weight_badge.cget("text") == "建議權重"
    assert app.weight_sliders["fwhm"].value.cget("text") == "35%"

    # 只看 FWHM：分數改變，弱項只可能是 FWHM，標示變成自訂
    for m in ("eccentricity", "n_stars", "background"):
        app.weight_vars[m].set(0)
    _pump(root, lambda: app._apply_job is None)
    assert app.weight_badge.cget("text") == "自訂權重"
    assert app.weight_sliders["fwhm"].value.cget("text") == "100%"
    assert {d.metrics.file: d.score for d in app.selection.decisions} != default_scores
    reasons = [str(r) for d in app.selection.decisions for r in d.reasons if r.code == "score_low"]
    assert all("弱項：FWHM" in r for r in reasons)
    assert "FWHM 100%" in app.summary_text.get("1.0", "end")
    saved = json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))
    assert saved["weights"]["eccentricity"] == 0

    # 全部設成 0：不重算，提示使用者
    before = app.selection
    app.weight_vars["fwhm"].set(0)
    _pump(root, lambda: app._apply_job is None)
    assert app.selection is before
    assert "權重不能全部是 0" in app.status_var.get()

    # 恢復建議值：回到原本的分數
    app._reset_weights()
    _pump(root, lambda: app._apply_job is None)
    assert app.weight_badge.cget("text") == "建議權重"
    assert {d.metrics.file: d.score for d in app.selection.decisions} == default_scores


def test_gui_manual_override(tmp_path: Path, make_app):
    import csv

    files = make_session(tmp_path)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    bad, good = files["bad"][0].name, files["good"][0].name
    by_name = lambda: {Path(d.metrics.file).name: d for d in app.selection.decisions}  # noqa: E731
    assert not by_name()[bad].keep and by_name()[good].keep

    # 強制保留一張淘汰的、強制淘汰一張保留的
    app.tree.selection_set(bad)
    app._set_override("keep")
    app.tree.selection_set(good)
    app._set_override("reject")
    assert by_name()[bad].keep and by_name()[bad].override == "keep"
    assert not by_name()[good].keep and str(by_name()[good].reasons[0]) == "手動淘汰"
    assert app.tree.set(bad, "result").startswith("✎")
    assert app.metrics["manual"].value.cget("text") == "2"
    _pump(root, lambda: app._report_job is None)  # 晚一點才寫進報表
    with (tmp_path / "selection_report.csv").open(encoding="utf-8-sig", newline="") as fh:
        saved = {r["file"]: r["override"] for r in csv.DictReader(fh)}
    assert saved[bad] == "keep" and saved[good] == "reject"

    # 調門檻、重開資料夾都不會洗掉手動決定
    app.method_var.set("min_score")
    app.min_score_var.set(0)
    _pump(root, lambda: app._apply_job is None)
    assert not by_name()[good].keep
    app._set_folder(tmp_path)
    assert by_name()[bad].keep and not by_name()[good].keep

    # 改回自動
    app.tree.selection_set(good)
    app._set_override(None)
    assert by_name()[good].keep and by_name()[good].override is None


def test_gui_preview(tmp_path: Path, make_app):
    files = make_session(tmp_path)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())

    name = files["good"][0].name
    app.tree.selection_set(name)
    _pump(root, lambda: name in app._previews and getattr(app, "_thumb_image", None) is not None)
    assert app.preview_title.cget("text") == name
    assert app.preview_closeup.cget("image")
    app.preview_title.configure(text="W" * 200)  # 很長的檔名換行之後，每一行都要放得下
    root.update_idletasks()
    assert app.preview_title.winfo_reqwidth() <= app._preview_shown

    # 搬到淘汰片資料夾的片也要看得到
    app._move()
    bad = files["bad"][0].name
    assert not (tmp_path / bad).exists()
    app.tree.selection_set(bad)
    _pump(root, lambda: bad in app._previews)


def test_gui_watch_folder_measures_new_files(tmp_path: Path, make_app, monkeypatch):
    from astro_light_selector import gui

    from .synth import make_star_field, write_fits

    monkeypatch.setattr(gui.PickView, "WATCH_INTERVAL_MS", 600_000)  # 測試自己呼叫 _watch_tick
    make_session(tmp_path, n_good=3)
    app = make_app(tmp_path)
    root = app.root
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    before = len(app.frames)

    app.watch_var.set(True)
    assert "監看中" in app.status_var.get()
    new = write_fits(tmp_path / "new.fits", make_star_field(fwhm=3.0, seed=99), date_obs="2026-09-15T12:00:00")
    app._watch_tick()  # 第一次只記下檔案大小，可能還在寫
    assert not app.is_busy() and len(app.frames) == before
    app._watch_tick()  # 大小沒變：寫完了，開始量
    _pump(root, lambda: not app.is_busy() and len(app.frames) == before + 1)
    assert new.name in {Path(d.metrics.file).name for d in app.selection.decisions}
    assert new.name in (tmp_path / "selection_report.csv").read_text(encoding="utf-8-sig")
    assert "新增 1 張" in app.status_var.get()
    app._watch_tick()  # 已經量過的不會再量
    assert not app.is_busy()

    app.watch_var.set(False)
    assert app._watch_job is None


def test_gui_subfolders(tmp_path: Path, make_app, dialogs):
    nights = {name: make_session(tmp_path / "iso800" / name, n_good=4) for name in ("date_0101", "date_0202")}
    app = make_app(tmp_path)
    root = app.root
    assert app.recursive_var.get()  # 最上層本身沒有影像：自動包含子資料夾
    assert "2 個資料夾" in app.status_var.get()
    app.workers_var.set("1")
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    assert len(app.selection.decisions) == 14
    assert "folder" in app.tree["displaycolumns"]
    key = "iso800/date_0202/light_000.fits"  # 兩晚的檔名一樣，清單用相對路徑分開
    assert app.tree.exists(key) and app.tree.exists("iso800/date_0101/light_000.fits")
    assert app.tree.set(key, "folder") == "iso800/date_0202"

    # 手動覆寫用相對路徑，只影響那一晚的那一張
    app.tree.selection_set(key)
    app._set_override("reject")
    assert {d.metrics.file for d in app.selection.decisions if d.override} == {str(tmp_path / key)}

    app._move()
    assert "date_0101：3 張" in dialogs["asked"][-1] and "date_0202：4 張" in dialogs["asked"][-1]
    for name, files in nights.items():
        rejected = {p.name for p in (tmp_path / "iso800" / name / "rejected").glob("*.fits")}
        expected = {p.name for p in files["bad"]} | ({"light_000.fits"} if name == "date_0202" else set())
        assert rejected == expected
    assert not (tmp_path / "rejected").exists()

    # 搬走的片也看得到預覽
    app.tree.selection_set(key)
    _pump(root, lambda: key in app._previews)

    # 重新開同一個資料夾：報表有子資料夾路徑，照樣包含子資料夾、讀回上次的結果
    app.open_folder(tmp_path)
    assert app.recursive_var.get() and app.selection is not None and len(app.selection.decisions) == 14

    app._restore()
    for files in nights.values():
        assert all(p.exists() for p in files["good"] + files["bad"])


def _measured(make_app, folder: Path):
    app = make_app(folder)
    app.workers_var.set("1")
    app._start_measure()
    _pump(app.root, lambda: app.selection is not None and not app.is_busy())
    return app


def test_gui_slider_number_entry(tmp_path: Path, make_app):
    from astro_light_selector.darkroom import ParameterSlider

    make_session(tmp_path, n_good=3)
    app = _measured(make_app, tmp_path)

    slider = app.sliders["auto"]
    slider.start_edit()
    assert slider.entry.get() == "80"
    slider.entry.delete(0, "end")
    slider.entry.insert(0, "120 分")  # 超出範圍：夾到上限
    slider.commit_edit()
    assert app.pass_var.get() == 100 and slider.entry is None
    slider.start_edit()
    slider.entry.insert(0, "abc")  # 讀不出數字：照舊
    slider.cancel_edit()
    assert app.pass_var.get() == 100

    # 整數的設定存回整數
    var = tk.IntVar(master=app, value=2)
    workers = ParameterSlider(app, app, "t", var, 1, 8, lambda v: f"{v:.0f}")
    workers.start_edit()
    workers.entry.delete(0, "end")
    workers.entry.insert(0, "5.6")
    workers.commit_edit()
    assert var.get() == 6
    workers.destroy()

    # 權重打的是百分比：FWHM 改成 50%，其他幾項維持彼此的比例
    fwhm = app.weight_sliders["fwhm"]
    fwhm.start_edit()
    assert fwhm.entry.get() == "35"
    fwhm.entry.delete(0, "end")
    fwhm.entry.insert(0, "50%")
    fwhm.commit_edit()
    weights = {m: v.get() for m, v in app.weight_vars.items()}
    total = sum(weights.values())
    assert weights["fwhm"] / total == pytest.approx(0.5, abs=1e-3)
    assert weights["eccentricity"] / weights["n_stars"] == pytest.approx(30 / 20, abs=1e-3)
    assert fwhm.value.cget("text") == "50%"


def test_gui_keys_exposure_and_plot_click(tmp_path: Path, make_app):
    from types import SimpleNamespace

    files = make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    # 保留 8 張 × 120 秒
    assert app.metrics["kept_exposure"].value.cget("text") == "16m"
    assert "保留片總曝光：16m（8 張）" in app.summary_text.get("1.0", "end")

    # 趨勢圖點一下：切到清單、選取那一張
    assert app._plot_order
    i = next(i for i, d in enumerate(app._plot_order) if d.keep)
    key = Path(app._plot_order[i].metrics.file).name
    app.only_reject_var.set(True)  # 只看淘汰片時點到保留片：先關掉才找得到
    app._plot_clicked(SimpleNamespace(button=1, inaxes=object(), xdata=float(i)))
    assert app.nb.index("current") == 1 and app.tree.selection() == (key,)
    assert not app.only_reject_var.get()

    # K / X / A：選一張按 X 變成強制淘汰，接著選下一張
    items = app.tree.get_children()
    first, second = items[0], items[1]
    app.tree.selection_set(first)
    assert app._key_override(SimpleNamespace(state=0x4), "reject") is None  # 按著 Ctrl 不算
    assert first not in app.overrides
    app._key_override(SimpleNamespace(state=0), "reject")
    assert app.overrides[first] == "reject" and app.tree.selection() == (second,)
    app._key_override(SimpleNamespace(state=0), "keep")
    assert app.overrides[second] == "keep"
    app.tree.selection_set(first)
    app._key_override(SimpleNamespace(state=0), None)
    assert first not in app.overrides
    # 在清單分頁時趨勢圖先不重畫，切回去才畫
    assert app._plot_dirty
    app.nb.select(0)
    app.root.update()
    assert not app._plot_dirty
    assert files


def test_gui_report_matched_by_file_name(tmp_path: Path, make_app):
    import shutil

    for name in ("n1", "n2"):
        for p in make_session(tmp_path / name, n_good=3)["good"] + list((tmp_path / name).glob("bad_*.fits")):
            p.rename(p.with_name(f"{name}_{p.name}"))
    app = _measured(make_app, tmp_path)
    assert app.recursive_var.get() and len(app.frames) == 12
    key = "n1/n1_bad_cloud.fits"
    app.tree.selection_set(key)
    app._set_override("keep")

    # 檔案被攤平到同一層：不包含子資料夾，量測結果和手動覆寫都依檔名認回
    for name in ("n1", "n2"):
        for p in (tmp_path / name).glob("*.fits"):
            shutil.move(str(p), str(tmp_path / p.name))
        shutil.rmtree(tmp_path / name)
    app.open_folder(tmp_path)
    assert not app.recursive_var.get()
    assert len(app.selection.decisions) == 12
    assert "12 張的位置變了" in app.status_var.get()
    assert app.overrides == {"n1_bad_cloud.fits": "keep"}
    assert "n1/" not in (tmp_path / "selection_report.csv").read_text(encoding="utf-8-sig")


def test_gui_organize_and_undo(tmp_path: Path, make_app, dialogs):
    from .synth import make_star_field, write_fits

    make_session(tmp_path, n_good=4)
    for i in range(3):  # 同一個資料夾混了另一台相機拍的 Ha
        write_fits(tmp_path / f"ha_{i}.fits", make_star_field(seed=50 + i), filter="Ha", instrume="ZWO ASI2600MM Pro")
    app = _measured(make_app, tmp_path)
    app.tree.selection_set("ha_0.fits")
    app._set_override("reject")
    for key, var in app.organize_vars.items():
        var.set(key in ("camera", "filter"))

    app._organize()
    assert "UnknownCamera/L：7 張" in dialogs["asked"][-1] and "ZWO ASI2600MM Pro/Ha：3 張" in dialogs["asked"][-1]
    assert (tmp_path / "ZWO ASI2600MM Pro" / "Ha" / "ha_0.fits").is_file()
    assert app.recursive_var.get() and len(app.selection.decisions) == 10
    assert app.overrides == {"ZWO ASI2600MM Pro/Ha/ha_0.fits": "reject"}
    assert "ZWO ASI2600MM Pro/Ha/ha_0.fits" in (tmp_path / "selection_report.csv").read_text(encoding="utf-8-sig")

    # 重開資料夾照樣讀得到；有淘汰片搬走時要先還原才能復原整理
    app.open_folder(tmp_path)
    assert app.recursive_var.get() and len(app.selection.decisions) == 10
    app._move()
    app._undo_organize()
    assert (tmp_path / "ZWO ASI2600MM Pro" / "Ha" / "rejected").is_dir()  # 沒動
    app._restore()

    app._undo_organize()
    assert (tmp_path / "ha_0.fits").is_file() and not (tmp_path / "ZWO ASI2600MM Pro").exists()
    assert not app.recursive_var.get() and app.overrides == {"ha_0.fits": "reject"}


def test_gui_subfolders_custom_reject_dir(tmp_path: Path, make_app, dialogs, isolated_settings: Path):
    nights = {name: make_session(tmp_path / "light" / name, n_good=4) for name in ("0101", "0202")}
    app = _measured(make_app, tmp_path / "light")
    target = tmp_path / "second pass"
    app._set_reject(target)
    assert "照原本的子資料夾結構放" in app.reject_label.cget("text")
    app._move()
    assert "0101：3 張" in dialogs["asked"][-1]
    for name, files in nights.items():
        assert sorted(p.name for p in (target / name).glob("*.fits")) == sorted(p.name for p in files["bad"])

    # 每個資料夾分開記住：重開時找得到搬過去的片
    app.open_folder(tmp_path / "light")
    assert app.reject_var.get() == str(target) and len(app.selection.decisions) == 14
    app._restore()
    assert all(p.exists() for files in nights.values() for p in files["good"] + files["bad"])
    assert not target.exists()
    app._set_reject(None)
    assert app._reject_dir() is None and app.reject_label.cget("text") == "各資料夾裡的 rejected"


def test_gui_info_and_histogram_panes(tmp_path: Path, make_app, isolated_settings: Path):
    import json

    files = make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    app.nb.select(1)
    bad = files["bad"][0].name
    app.tree.selection_set(bad)
    _pump(app.root, lambda: bad in app._previews)

    # 資訊：拍攝、結果、分數拆解、跟同組比
    app.pane_var.set("info")
    text = app.info_text.get("1.0", "end")
    for word in ("拍攝", "曝光\t120 s", "濾鏡\tL", "判定\t淘汰", "組內排名", "分數拆解", "合計", "跟同組比"):
        assert word in text, word
    assert "影像尺寸" in text  # 檔頭資訊：預覽讀好之後才有
    assert json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))["preview_pane"] == "info"

    # 直方圖：這一張照片的；預設拉伸後、分色，可以換成拉伸前、合成亮度，下面列每個通道的數字
    app.pane_var.set("hist")
    assert len(app.hist_fig.axes) == 1
    assert app._previews[bad].saturation == 65535 and app._previews[bad].stretched_hist.shape == (1, 256)
    assert "拉伸" in app.hist_fig.axes[0].get_xlabel()
    stats = app.hist_stats.get("1.0", "end")
    assert stats.startswith("ADU") and "\nL\t" in stats
    app.hist_stretch_var.set("linear")
    assert app.hist_fig.axes[0].get_xscale() == "log"
    assert json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))["hist_stretch"] == "linear"

    # 換一張：資訊跟著換
    good = files["good"][0].name
    app.pane_var.set("info")
    app.tree.selection_set(good)
    _pump(app.root, lambda: "判定\t保留" in app.info_text.get("1.0", "end"))


def test_gui_field_pane(tmp_path: Path, make_app, isolated_settings: Path):
    import json

    files = make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    app.nb.select(1)
    app.pane_var.set("field")
    good = files["good"][0].name
    app.tree.selection_set(good)
    _pump(app.root, lambda: good in app._field_cache)
    assert not isinstance(app._field_cache[good], str)
    text = app.field_text.get("1.0", "end")
    assert "傾斜" in text and "場曲" in text and "星點拉長" in text
    assert len(app.field_fig.axes) == 1

    # 平均：分數最高的幾張保留片
    app.field_mode_var.set("average")
    _pump(app.root, lambda: any(k.startswith("avg:") for k in app._field_cache))
    assert "5 張平均" in app.field_text.get("1.0", "end")
    assert json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))["field_mode"] == "average"


def test_update_badge_shows_only_for_a_newer_version(tmp_path: Path, make_app, monkeypatch):
    """有新版才出現下載鍵；一樣的版本不出現；關掉檢查就收起來，再打開用存起來的結果、不連網。"""
    from astro_light_selector import gui

    opened, fetched = [], []
    monkeypatch.setattr(gui.webbrowser, "open", opened.append)
    monkeypatch.setattr(gui.update, "fetch_latest", lambda *a, **k: fetched.append(1) or {})
    app = make_app(tmp_path)
    root = app.root
    assert app.update_badge.winfo_manager() == ""                      # 一開始沒有
    app.events.put(("update", {"tag_name": f"v{gui.__version__}", "assets": []}))
    _pump(root, lambda: gui.update.cached() is not None)
    assert app.update_info is None and app.update_badge.winfo_manager() == ""
    zip_name = f"APUPick-99.0.0-{gui.update.platform_tag()}.zip"
    newer = {"tag_name": "v99.0.0", "html_url": "https://github.com/x/releases/tag/v99.0.0",
             "assets": [{"name": zip_name, "browser_download_url": "https://github.com/x/dl.zip"}]}
    app.events.put(("update", newer))
    _pump(root, lambda: app.update_info is not None)
    assert app.update_badge.winfo_manager() == "pack" and "99.0.0" in app.update_label.cget("text")
    app.open_update()
    assert opened == ["https://github.com/x/dl.zip"]
    app.rebuild()                                                       # 換語言重建後還在
    assert app.update_badge.winfo_manager() == "pack"
    app.update_check_var.set(False)                                     # 說明選單關掉檢查
    assert app.update_badge.winfo_manager() == "" and not gui.update.enabled()
    app.update_check_var.set(True)                                      # 再打開：一天內用存起來的結果，不連網
    assert app.update_info.version == "99.0.0" and fetched == []


def test_gui_sort_mixed_folder_names(tmp_path: Path, make_app):
    """「資料夾」欄有的是純數字（20260101）、有的是文字或空的：排序不能出錯。"""
    app = make_app(tmp_path)
    for i, folder in enumerate(("night2", "20260102", "", "20260101", "-")):
        app.tree.insert("", "end", iid=f"r{i}", values=("x.fits", folder))
    app._sort_by("folder")
    assert [app.tree.set(i, "folder") for i in app.tree.get_children()] == ["20260101", "20260102", "", "night2", "-"]
    app._sort_by("folder")  # 再點一次反過來
    assert app.tree.set(app.tree.get_children()[0], "folder") == "-"


def test_unexpected_errors_are_logged_and_shown(tmp_path: Path, monkeypatch, isolated_settings: Path, dialogs):
    from astro_light_selector import errorlog, gui

    monkeypatch.setattr(gui, "_last_error_dialog", 0.0)
    monkeypatch.setattr(gui.time, "monotonic", lambda: 1000.0)
    try:
        raise KeyError("壞掉了")
    except KeyError as exc:
        gui.report_unexpected(type(exc), exc, exc.__traceback__)
        gui.report_unexpected(type(exc), exc, exc.__traceback__)   # 10 秒內第二次：只記、不再跳視窗
    log = errorlog.log_path().read_text(encoding="utf-8")
    assert log.count("KeyError") >= 2 and "APU Pick" in log and "test_unexpected_errors" in log
    assert len(dialogs["errors"]) == 1 and "error.log" in dialogs["errors"][0]
    dialogs["errors"].clear()


def test_gui_stop_keeps_results_and_measure_new(tmp_path: Path, make_app, isolated_settings: Path):
    """按停止：量好的留著；「量測新檔案」只補沒量過的。門檻方式、分組開關下次開還在。"""
    import json

    from astro_light_selector import pipeline

    files = make_session(tmp_path, n_good=4)
    app = make_app(tmp_path)
    root = app.root
    n = len(files["good"]) + len(files["bad"])
    assert "disabled" in app.new_btn.state()
    real = pipeline.measure

    def stop_after_three(path):
        m = real(path)
        if sum(1 for _ in app.events.queue) >= 2:
            app.cancel.set()
        return m

    pipeline.measure = stop_after_three
    try:
        app._start_measure()
        _pump(root, lambda: not app.is_busy() and "已停止" in app.status_var.get())
    finally:
        pipeline.measure = real
    kept = len(app.frames)
    assert 0 < kept < n and "量測新檔案" in app.status_var.get()
    assert "disabled" not in app.new_btn.state()

    app._measure_new()
    _pump(root, lambda: not app.is_busy() and len(app.frames) == n)
    assert f"共 {n} 張" in app.status_var.get()
    assert len(app.selection.decisions) == n
    app._measure_new()            # 沒有新檔案：只跳說明，不量
    assert not app.is_busy()

    app.method_var.set("min_score")
    app.min_score_var.set(60)
    app.group_night_var.set(True)
    app._apply()
    saved = json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))
    assert saved["threshold"]["method"] == "min_score" and "night" in saved["group_keys"]
    again = make_app(tmp_path)
    assert again.method_var.get() == "min_score" and again.min_score_var.get() == 60
    assert again.group_night_var.get() and again.group_filter_var.get()


def test_field_grid_and_quad(tmp_path: Path, make_app, isolated_settings: Path):
    """像場：九宮格是實際照片裁的九塊；四邊形往星點大的那一側凸。"""
    import json

    import numpy as np

    from astro_light_selector import detail, detail_plot
    from astro_light_selector.field import TILE, analyze_frame

    from .synth import make_star_field, write_fits

    shape = (600, 900)
    left = make_star_field(shape=shape, n_stars=900, fwhm=3.0, seed=1)
    right = make_star_field(shape=shape, n_stars=900, fwhm=4.5, seed=2)
    tilted = np.where(np.arange(shape[1])[None, :] < shape[1] * 2 // 3, left, right).astype(np.uint16)
    result = analyze_frame(write_fits(tmp_path / "tilted.fits", tilted))
    assert len(result.tiles) == 3 and all(t.shape == (TILE, TILE) and t.dtype == np.uint8
                                          for row in result.tiles for t in row)
    assert result.tiles[0][0].max() > result.tiles[0][0].min()      # 有東西，不是一片黑
    points = detail.quad_points(result)
    assert points["tr"][0] > 1.0 > points["tl"][0] > 0 or points["tr"][0] > 1.0 > -points["tl"][0]
    assert abs(points["tr"][0]) > abs(points["tl"][0]) and abs(points["br"][1]) > abs(points["bl"][1])

    app = make_app(tmp_path)
    for view in ("grid", "quad"):
        detail_plot.draw_field(app.field_fig, result, "", view)
        app.field_canvas.draw()
        assert len(app.field_fig.axes) == 1
    assert "九宮格" in "".join(line for line, _ in detail.field_lines(result, "grid"))
    assert "四邊形" in "".join(line for line, _ in detail.field_lines(result, "quad"))
    app.field_view_var.set("quad")
    assert json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))["field_view"] == "quad"


def _press_key(widget: tk.Misc, sequence: str) -> bool:
    """這個元件有沒有綁這個按鍵（測試的視窗是隱藏的，拿不到鍵盤焦點，沒辦法真的送按鍵）。"""
    return bool(widget.bind(sequence))


def test_gui_welcome_and_rail_follow_progress(tmp_path: Path, make_app):
    """還沒有結果時：步驟欄不能按、說明為什麼；中間的畫面照做到哪一步換說明和按鈕。"""
    import shutil
    from types import SimpleNamespace

    from astro_light_selector.i18n import tr

    (tmp_path / "empty").mkdir()
    app = make_app(tmp_path / "empty")
    root, rail, welcome = app.root, app.rail, app.welcome
    assert not rail.enabled and all(tip.text == tr("gui.rail.locked") for tip in rail._tips)
    rail._press(1)
    assert app.nb.index("current") == 0
    assert welcome.progress is None and welcome.button.cget("text") == tr("gui.menu.open")

    # 資料夾裡有影像、還沒量過
    lights = tmp_path / "lights"
    make_session(lights, n_good=3)
    app._set_folder(lights)
    assert welcome.hint == tr("gui.welcome.ready", n=6) and welcome.button.cget("text") == tr("gui.btn.measure")

    # 量到一半：百分比、進度環、格子跟著走，按鈕變成停止
    app.worker, app._started = SimpleNamespace(is_alive=lambda: True), time.monotonic() - 20
    app._update_buttons()
    app.events.put(("progress", 2, 8, SimpleNamespace(file=str(lights / "light_000.fits"))))
    _pump(root, lambda: welcome.progress)
    assert welcome.title == "25%" and welcome.progress == 0.25 and app.progress.lit == 7
    assert welcome.hint.startswith(tr("gui.welcome.progress", i=2, n=8)) and "約剩" in welcome.hint
    assert welcome.button.cget("text") == tr("gui.btn.stop") and not rail.enabled
    # 四捨五入會變成 100%，還沒量完就不能這樣寫
    app.events.put(("progress", 299, 300, SimpleNamespace(file=str(lights / "light_000.fits"))))
    _pump(root, lambda: welcome.title != "25%")
    assert welcome.title == "99%" and app.progress.lit == app.progress.CELLS - 1
    app.worker = None

    # 量完：步驟欄可以按了
    app._start_measure()
    _pump(root, lambda: app.selection is not None and not app.is_busy())
    assert rail.enabled and not any(tip.text for tip in rail._tips)
    rail._press(2)
    root.update()
    assert app.nb.index("current") == 2 and rail.current == 2

    # 報表裡的檔案一個都不在：當成還沒量，但還是可以按量測
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy(lights / "selection_report.csv", other)
    shutil.copy(lights / "light_000.fits", other / "renamed.fits")
    app._set_folder(other)
    assert app.selection is None and not rail.enabled
    assert welcome.hint == tr("gui.welcome.ready", n=1) and welcome.button.cget("text") == tr("gui.btn.measure")


def test_gui_gauge_and_progress_never_round_to_all_or_nothing(tmp_path: Path, make_app):
    app = make_app(tmp_path)
    expected = {(None, 0): "—", (0, 10): "0%", (10, 10): "100%", (203, 296): "69%", (299, 300): "99%",
                (1, 300): "1%"}
    for (kept, total), text in expected.items():
        app.gauge.set(kept, total)
        assert app.gauge.text == text
    cells = app.progress.CELLS
    for (done, total), lit in {(0, 296): 0, (1, 296): 1, (148, 296): cells // 2, (295, 296): cells - 1,
                               (296, 296): cells, (0, 0): 0}.items():
        app.progress.set(done, total)
        assert app.progress.lit == lit


def test_gui_every_control_has_a_keyboard_way(tmp_path: Path, make_app):
    """能點的元件都要能用 Tab 移過去、用鍵盤操作；停用的時候 Tab 要跳過。"""
    from astro_light_selector import darkroom

    app = make_app(tmp_path)
    seen = set()
    for w in _descendants(app):
        if isinstance(w, darkroom.PanelGroup):
            seen.add(type(w))
            assert str(w.header.cget("takefocus")) == "1" and _press_key(w.header, "<space>")
        for kinds, sequence in (((darkroom.Switch, darkroom.InfoButton), "<space>"),
                                ((darkroom.Slider, darkroom.Segmented), "<Left>")):
            if isinstance(w, kinds):
                seen.add(type(w))
                assert str(w.cget("takefocus")) == "1" and _press_key(w, sequence), w
    assert len(seen) == 5
    for label in (app.update_label, app.version_badge.winfo_children()[0]):
        assert str(label.cget("takefocus")) == "1" and _press_key(label, "<Return>")
    for button in app.rail.buttons:
        assert _press_key(button, "<Return>") and str(button.cget("takefocus")) == "0"  # 還沒有結果，不能按

    # 滑桿：左右鍵一步一步調，到底就停；停用時不動
    slider = app.sliders["auto"].scale
    app.pass_var.set(99)
    slider._nudge(1)
    assert app.pass_var.get() == 100
    slider._nudge(1)
    assert app.pass_var.get() == 100
    slider._nudge(-1)
    assert app.pass_var.get() == 99
    slider.set_enabled(False)
    slider._nudge(-1)
    assert app.pass_var.get() == 99 and str(slider.cget("takefocus")) == "0"
    slider.set_enabled(True)

    # 分段切換：左右鍵換，到底就停
    pages = next(w for w in _descendants(app) if isinstance(w, darkroom.Segmented) and "hist" in w.labels)
    pages._step(1)
    assert app.pane_var.get() == "info"
    pages._step(-1)
    pages._step(-1)
    assert app.pane_var.get() == "preview"


def test_gui_list_shortens_names_and_shows_sort(tmp_path: Path, make_app):
    """檔名開頭都一樣的部分省略；欄位標題標出目前照哪一欄排，重新挑片後照舊。"""
    files = make_session(tmp_path, n_good=4)
    names = {}
    for i, p in enumerate(files["good"] + files["bad"], start=1):
        new = p.with_name(f"Light_NGC7635_300.0s_Bin1_{i:04d}.fits")
        p.rename(new)
        names[new.name] = f"…{i:04d}.fits"
    app = _measured(make_app, tmp_path)
    tree = app.tree
    assert {key: tree.set(key, "file") for key in tree.get_children()} == names  # 完整檔名還是代號

    def arrows() -> dict[str, str]:
        return {c: tree.heading(c, "text")[-1] for c in tree["columns"] if tree.heading(c, "text")[-1] in "▲▼"}

    assert arrows() == {}
    app._sort_by("fwhm")
    values = [float(tree.set(i, "fwhm")) for i in tree.get_children()]
    assert arrows() == {"fwhm": "▲"} and values == sorted(values)
    app._sort_by("fwhm")
    assert arrows() == {"fwhm": "▼"}
    tree.selection_set(tree.get_children()[0])
    app._set_override("keep")
    values = [float(tree.set(i, "fwhm")) for i in tree.get_children()]
    assert arrows() == {"fwhm": "▼"} and values == sorted(values, reverse=True)
    app._sort_by("stars")
    assert arrows() == {"stars": "▲"}

    # 「只看淘汰片」而一張都沒淘汰：寫明沒有，不要留一片空白
    assert not app.list_empty.winfo_manager()
    tree.selection_set(tree.get_children())
    app._set_override("keep")
    app.only_reject_var.set(True)
    assert not tree.get_children() and app.list_empty.winfo_manager() == "place"
    app.only_reject_var.set(False)
    assert tree.get_children() and not app.list_empty.winfo_manager()


def test_gui_panel_width_is_remembered(tmp_path: Path, make_app, isolated_settings: Path):
    import json

    def saved() -> dict:
        return json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))

    app = make_app(tmp_path)
    window = {"width": 1600}
    app.panel_outer.master.winfo_width = lambda: app.px(window["width"])  # 測試的視窗是隱藏的，沒有真的大小
    app.set_panel_width(500)
    assert app._panel_shown == 500 and saved()["panel_width"] == 500
    app.set_panel_width(5000)  # 超出範圍：夾到上限
    assert saved()["panel_width"] == 760
    app.set_panel_width(10)
    assert saved()["panel_width"] == 320

    # 視窗變窄時面板先縮，左邊留 740；視窗放大又回到原本的寬度，記住的也不變
    app.set_panel_width(500)
    window["width"] = 1140
    app._fit_panel()
    assert app._panel_shown == pytest.approx(400, abs=1) and saved()["panel_width"] == 500
    window["width"] = 900
    app._fit_panel()
    assert app._panel_shown == 320
    window["width"] = 1600
    app._fit_panel()
    assert app._panel_shown == 500

    assert make_app(tmp_path)._panel_wanted == 500  # 下次開起來一樣寬
    (isolated_settings / "settings.json").write_text('{"panel_width": "很寬"}', encoding="utf-8")
    assert make_app(tmp_path)._panel_wanted == 320


def test_gui_version_menu(tmp_path: Path, make_app, monkeypatch, isolated_settings: Path):
    """按版號：開關「開啟時檢查新版本」、開下載頁面（Windows 沒有選單列，只有這裡找得到）。"""
    import json

    from astro_light_selector import gui, update
    from astro_light_selector.i18n import tr

    shown, opened = [], []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, x, y, entry="": shown.append(menu))
    monkeypatch.setattr(gui.webbrowser, "open", opened.append)
    monkeypatch.setattr(gui.PickView, "check_for_updates", lambda self: None)  # 不要連網路
    app = make_app(tmp_path)
    app._version_menu()
    menu = shown[0]
    assert [menu.entrycget(i, "label") for i in (0, 1)] == [tr("gui.menu.check_updates"), tr("gui.menu.releases")]
    assert app.update_check_var.get() is True
    menu.invoke(0)
    settings = json.loads((isolated_settings / "settings.json").read_text(encoding="utf-8"))
    assert app.update_check_var.get() is False and settings["check_updates"] is False
    menu.invoke(1)
    assert opened == [update.RELEASES_URL]


def _key(app, choice: str | None) -> None:
    """在清單上按一下 K（keep）、X（reject）或 A（None）。"""
    from types import SimpleNamespace

    app._key_override(SimpleNamespace(state=0), choice)


def test_gui_keys_never_leave_the_list_without_a_selection(tmp_path: Path, make_app):
    """「只看淘汰片」時按 K 的那一列會不見：接著選下一張，沒有下一張就選前一張。平常按到最後一張就留在原地。"""
    make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    tree = app.tree

    def chosen() -> tuple:
        return tree.selection(), tree.focus()  # 方向鍵是從 focus 那一列開始走的，兩個要一致

    app.only_reject_var.set(True)
    first, middle, last = tree.get_children()
    tree.selection_set(last)
    _key(app, "keep")
    assert tree.get_children() == (first, middle) and chosen() == ((middle,), middle)
    tree.selection_set(first)
    _key(app, "keep")
    assert tree.get_children() == (middle,) and chosen() == ((middle,), middle)
    _key(app, "keep")  # 全部留下了：清單空了，不出錯
    assert tree.get_children() == () and chosen() == ((), "")
    assert app.list_empty.winfo_manager() == "place"

    # 一次改很多張也一樣：全都不見了就選旁邊那一張
    app.overrides.clear()
    app._apply()
    tree.selection_set((first, middle))
    _key(app, "keep")
    assert tree.get_children() == (last,) and chosen() == ((last,), last)

    app.only_reject_var.set(False)
    end = tree.get_children()[-1]
    tree.selection_set(end)
    _key(app, "reject")
    assert app.overrides[end] == "reject" and chosen() == ((end,), end)
    some = tree.get_children()[:3]
    tree.selection_set(some)
    _key(app, "reject")
    assert tree.selection() == some  # 還在清單裡的繼續選著，按 A 可以整批改回來


def test_gui_override_updates_only_the_rows_that_changed(tmp_path: Path, make_app, monkeypatch):
    """按 K／X 只改有變的那幾列（一千多張時整份重填會頓），看到的清單要跟整份重填一模一樣。"""
    make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    tree, refill, refills = app.tree, app._fill_table, []
    monkeypatch.setattr(app, "_fill_table", lambda: (refills.append(1), refill()))

    def shown() -> tuple:
        rows = [(key, tree.item(key, "values"), tree.item(key, "tags")) for key in tree.get_children()]
        return rows, tree.selection(), app.list_empty.winfo_manager()

    def same_as_refilled() -> None:
        now = shown()
        refill()
        assert shown() == now

    for column in ("", "result", "score", "reason"):
        for clicks in (1, 2):  # 同一欄點兩次就是由大到小
            for only_reject in (False, True):
                app.overrides.clear()
                app._sort = ("", False)
                app.only_reject_var.set(only_reject)
                app._apply()
                for _ in range(clicks if column else 0):
                    app._sort_by(column)
                for check_each in (False, True):  # 先連續改好幾張才比：每一步都重填的話，先後記錯了會被蓋掉
                    refills.clear()
                    for i, choice in ((-1, "keep"), (0, "reject"), (1, "keep"), (0, None), (0, "keep")):
                        items = tree.get_children()
                        if items:
                            tree.selection_set(items[min(i, len(items) - 1)])
                            app._set_override(choice)
                        if check_each:
                            same_as_refilled()
                    if tree.get_children():
                        tree.selection_set(tree.get_children()[:4])  # 一次改很多張
                        app._set_override("reject")
                    same_as_refilled()
                    assert not refills

    # 先照 FWHM、再照結果排：按 X 再按 A 會回到原來的位置，其他列也不會亂掉
    app.only_reject_var.set(False)
    app.overrides.clear()
    app._apply()
    app._sort = ("", False)
    app._sort_by("fwhm")
    app._sort_by("result")
    app._sort_by("result")
    before = tree.get_children()
    tree.selection_set(before[-2])
    app._set_override("keep")
    moved = tree.get_children()
    assert moved != before and [k for k in moved if k != before[-2]] == [k for k in before if k != before[-2]]
    app._set_override(None)
    assert tree.get_children() == before

    # 剛改完門檻、還沒重新判定就按 K：別列的結果也變了，清單照樣要對
    app.only_reject_var.set(True)
    app.method_var.set("keep_best")
    app.keep_best_var.set(50)
    tree.selection_set(tree.get_children()[0])
    app._set_override("keep")
    assert len(tree.get_children()) > 3
    same_as_refilled()


def test_gui_override_refreshes_the_info_page(tmp_path: Path, make_app):
    """留在同一張時，右邊的「資訊」也要換成新的判定。"""
    make_session(tmp_path, n_good=4)
    app = _measured(make_app, tmp_path)
    app.pane_var.set("info")

    def info() -> str:
        # 照片也要讀完：剛讀完時會順便更新資訊頁，按鍵之後沒更新就看不出來
        app.root.update()
        _pump(app.root, lambda: app._preview_job is None and app._preview_name in app._previews)
        app.root.update()
        return app.info_text.get("1.0", "end")

    app.tree.selection_set(app.tree.get_children()[-1])
    assert "手動" not in info()
    app._set_override("reject")
    assert "手動淘汰" in info()
    app.only_reject_var.set(True)
    app.tree.selection_set(app.tree.get_children())
    assert "手動保留" not in info()
    app._set_override("keep")  # 清單空了：右邊還留著剛才那一張，判定要是新的
    assert not app.tree.get_children() and "手動保留" in info()


def test_gui_report_is_written_a_moment_later(tmp_path: Path, make_app, monkeypatch):
    """連按 K／X 時不要每按一次就寫一次檔：晚一點寫，中間按的合成一次。"""
    from astro_light_selector import gui
    from astro_light_selector.report import read_overrides

    make_session(tmp_path)
    app = _measured(make_app, tmp_path)
    writes, write_csv = [], gui.write_csv
    monkeypatch.setattr(gui, "write_csv", lambda *a, **k: (writes.append(1), write_csv(*a, **k)))
    monkeypatch.setattr(app, "REPORT_DELAY_MS", 300, raising=False)
    keys = app.tree.get_children()[:3]
    app.tree.selection_set(keys[0])
    for _ in keys:
        _key(app, "reject")
    assert not writes
    _pump(app.root, lambda: writes)
    assert read_overrides(tmp_path / gui.REPORT_NAME) == dict.fromkeys(keys, "reject")
    end = time.monotonic() + 0.6
    _pump(app.root, lambda: time.monotonic() > end)
    assert len(writes) == 1

    # 一直按、都沒停手也會寫，不會一直往後延：程式當掉時最多少記最後這一下子
    writes.clear()
    app.tree.selection_set(keys[0])
    end = time.monotonic() + 5
    while not writes and time.monotonic() < end:
        app._set_override("keep")
        app.root.update()
        time.sleep(0.02)
    assert writes and read_overrides(tmp_path / gui.REPORT_NAME)[keys[0]] == "keep"


def test_gui_late_report_is_never_lost(tmp_path: Path, make_app, monkeypatch):
    """還沒寫進報表的手動決定：換資料夾、搬檔、還原、整理、關閉之前一定先寫，也不會寫到別的資料夾去。"""
    from astro_light_selector import gui
    from astro_light_selector.report import read_overrides

    lights, other = tmp_path / "lights", tmp_path / "other"
    make_session(lights)
    make_session(other)
    app = _measured(make_app, lights)
    monkeypatch.setattr(app, "REPORT_DELAY_MS", 3_600_000, raising=False)  # 測試期間不會自己寫
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda title, msg: False)  # 每個確認視窗都按「否」
    key = app.tree.get_children()[2]

    def saved() -> dict[str, str]:
        return read_overrides(lights / gui.REPORT_NAME)

    def change() -> dict[str, str]:
        app.tree.selection_set(key)
        app._set_override(None if key in app.overrides else "reject")
        assert saved() != app.overrides  # 還沒寫
        return dict(app.overrides)

    for action in (app._move, app._restore, app._organize, app._undo_organize, app._load_report,
                   lambda: app.recursive_var.set(not app.recursive_var.get()), lambda: app.open_folder(lights)):
        now = change()
        action()
        assert saved() == now == app.overrides

    now = change()
    app.open_folder(other)
    assert saved() == now and not app.overrides
    assert not (other / gui.REPORT_NAME).exists() and app._report_job is None
    app.open_folder(lights)
    now = change()
    app.close()
    assert saved() == now and app._report_job is None


@pytest.mark.parametrize("bad", [5, "文字", [1], {"a": [1]}, None], ids=repr)
def test_gui_opens_with_damaged_settings(bad, tmp_path: Path, make_app, isolated_settings: Path):
    """設定檔裡的值型別不對（手動改過、壞掉）：照預設值開，資料夾也開得了，之後存得回正常的值。"""
    import json

    from astro_light_selector.grouping import DEFAULT_GROUP_KEYS, EXPOSURE_TOLERANCE
    from astro_light_selector.organize import DEFAULT_ORGANIZE_KEYS
    from astro_light_selector.scoring import DEFAULT_WEIGHTS

    path = isolated_settings / "settings.json"
    keys = ("weights", "panel", "organize_keys", "reject_dirs", "threshold", "group_keys", "preview_pane",
            "hist_stretch", "hist_channels", "field_mode", "field_view", "panel_width", "update", "check_updates",
            "language")
    # 5 秒是正常的曝光誤差，其他的才算型別不對
    path.write_text(json.dumps({**dict.fromkeys(keys, bad), "exposure_tolerance": "很多" if bad == 5 else bad}),
                    encoding="utf-8")
    app = make_app(tmp_path)
    assert app._folder() == tmp_path and app.reject_var.get() == ""
    assert app.exposure_tol_var.get() == EXPOSURE_TOLERANCE
    assert {m: v.get() / 100 for m, v in app.weight_vars.items()} == pytest.approx(DEFAULT_WEIGHTS)
    assert app._organize_keys() == tuple(DEFAULT_ORGANIZE_KEYS)
    assert set(app._group_keys()) == (set() if bad == [1] else set(DEFAULT_GROUP_KEYS))
    assert app.method_var.get() == "auto" and app.pass_var.get() == 80
    assert (app.pane_var.get(), app.hist_stretch_var.get(), app.hist_channel_var.get(), app.field_mode_var.get(),
            app.field_view_var.get()) == ("preview", "stretched", "rgb", "single", "grid")
    app._set_reject(tmp_path / "out")
    saved = json.loads(path.read_text(encoding="utf-8"))["reject_dirs"]
    assert saved[str(tmp_path.resolve())] == str(tmp_path / "out")


def test_gui_keeps_the_good_part_of_damaged_settings(tmp_path: Path, make_app, isolated_settings: Path):
    """一組設定裡只有幾個值壞掉：壞的用預設值，好的照用。"""
    import json

    (isolated_settings / "settings.json").write_text(json.dumps({
        "weights": {"fwhm": None, "n_stars": "很多", "background": 40}, "exposure_tolerance": 10,
        "reject_dirs": {str(tmp_path.resolve()): 5}, "organize_keys": ["filter", 3], "panel": {"weights": False},
    }), encoding="utf-8")
    app = make_app(tmp_path)
    assert {m: app.weight_vars[m].get() for m in ("fwhm", "n_stars", "background")} == {
        "fwhm": 35, "n_stars": 20, "background": 40}
    assert app.exposure_tol_var.get() == 10 and app.reject_var.get() == ""
    assert app._organize_keys() == ("filter",) and app.panel_state == {"weights": False}


def test_main_ignores_a_damaged_language(monkeypatch, isolated_settings: Path):
    """設定檔裡的語言不是文字：用預設語言，不會一打開就當掉。"""
    from astro_light_selector import gui, i18n, settings

    class Reached(Exception):
        pass

    def stop() -> None:
        raise Reached  # 只測到讀完語言為止：測試裡 Tk 只能建一次，不能真的開第二個視窗

    monkeypatch.setattr(gui, "enable_dpi_awareness", stop)
    for saved, expected in ((["en"], i18n.DEFAULT_LANGUAGE), ({"a": 1}, i18n.DEFAULT_LANGUAGE),
                            (5, i18n.DEFAULT_LANGUAGE), ("法文", i18n.DEFAULT_LANGUAGE), ("en", "en")):
        settings.save_settings(language=saved)
        with pytest.raises(Reached):
            gui.main([])
        assert i18n.get_language() == expected
