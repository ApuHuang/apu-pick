"""介面文字：繁體中文（預設）與英文，用詞比照 APU Astro。

程式裡只放代號，顯示時才用 tr() 依目前語言轉成文字。量測錯誤存成「代號:細節」
（例如 few_fit_stars:5），報表和介面顯示時再用 tr_error() 轉成當下語言的說明。
"""

from __future__ import annotations

import re

APP_NAME = "APU Pick"
APP_SUBTITLE = "Astrophotography Pick Utility"

LANGUAGES = {"zh": "繁體中文", "en": "English"}
DEFAULT_LANGUAGE = "zh"
_language = DEFAULT_LANGUAGE


def set_language(lang: str) -> None:
    global _language
    if lang not in LANGUAGES:
        raise ValueError(f"unsupported language: {lang}")
    _language = lang


def get_language() -> str:
    return _language


def tr(key: str, **kw: object) -> str:
    text = _CATALOG[_language].get(key)
    if text is None:
        text = _CATALOG[DEFAULT_LANGUAGE][key]
    return text.format(**kw) if kw else text


def tr_metric(metric: str) -> str:
    return tr(f"metric.{metric}")


def tr_error(error: str) -> str:
    """把「代號:細節」轉成目前語言的說明；認不得的（舊版報表的文字）原樣顯示。"""
    code, _, detail = error.partition(":")
    key = f"error.{code}"
    if key not in _CATALOG[DEFAULT_LANGUAGE]:
        return error
    return tr(key, detail=detail)


# 舊版（0.2 以前）報表裡直接存中文錯誤訊息，讀進來時轉回代號
_LEGACY_ERRORS = [
    (re.compile(r"^讀取失敗: ?(.*)$", re.S), "read_failed:{0}"),
    (re.compile(r"^背景雜訊為 0"), "blank"),
    (re.compile(r"^偵測不到星點"), "no_stars"),
    (re.compile(r"^只有 (\d+) 顆星能擬合"), "few_fit_stars:{0}"),
]


def normalize_error(error: str) -> str:
    for pattern, code in _LEGACY_ERRORS:
        m = pattern.match(error)
        if m:
            return code.format(*m.groups())
    return error


_ZH: dict[str, str] = {
    "term.keep": "保留",
    "term.reject": "淘汰",

    "metric.fwhm": "FWHM",
    "metric.eccentricity": "離心率",
    "metric.n_stars": "星點數",
    "metric.background": "背景",
    "metric.snr": "SNR",

    "error.read_failed": "讀取失敗：{detail}",
    "error.blank": "背景雜訊為 0，可能是空白影像",
    "error.no_stars": "偵測不到星點",
    "error.few_fit_stars": "只有 {detail} 顆星能擬合，可能被雲遮住或只剩熱像素",
    "error.measure_failed": "量測失敗：{detail}",
    "error.crashed": "量這張時程式當掉了，檔案可能壞了",

    "reason.unscorable": "無法評分",
    "reason.manual_keep": "手動保留",
    "reason.manual_reject": "手動淘汰",
    "reason.score_low": "分數 {score:.1f} < {threshold:.1f}（弱項：{metric} {ratio:.2f}）",
    "reason.fwhm_high": "FWHM {value:.2f} > {limit:.2f}",
    "reason.fwhm_max": "FWHM {value:.2f} > 上限 {limit}",
    "reason.stars_low": "星點數 {value} < {limit:.0f}",
    "reason.stars_min": "星點數 {value} < 下限 {limit}",
    "reason.ecc_high": "離心率 {value:.2f} > {limit:.2f}",
    "reason.ecc_max": "離心率 {value:.2f} > 上限 {limit}",
    "reason.bkg_high": "背景 {value:.0f} > {limit:.0f}",
    "reason.saturated_max": "飽和比例 {value:.4f} > 上限 {limit}",
    "reason.trail_max": "星點拖尾 {value:.2f} > 上限 {limit}",

    "group.filter": "濾鏡 {value}",
    "group.no_filter": "無濾鏡",
    "group.exposure": "曝光 {value}",
    "group.night": "{value} 晚",
    "group.iso": "ISO {value}",
    "group.gain": "增益 {value}",
    "group.no_gain": "ISO／增益未知",
    "group.folder": "資料夾 {value}",
    "group.top_folder": "最上層資料夾",
    "group.sep": "／",
    "group.all": "全部",

    "summary.reference": "範本（各指標最好的一段取平均）：{parts}",
    "summary.part_sep": "、",
    "summary.stats": "分數眾數 {mode:.1f}，MAD {mad:.1f}，及格線 {pass_line:.0f}",
    "summary.threshold": "保留門檻＝{threshold:.1f}（{how}）",
    "summary.how.mode": "由眾數決定",
    "summary.how.pass_line": "由及格線決定",
    "summary.how.min_score": "指定最低分數",
    "summary.how.keep_best": "只留最好的 {n} 張",
    "summary.no_measurable": "這組沒有任何一張能量測，全部淘汰",
    "summary.group_header": "【{label}】{n} 張",
    "summary.total": "共 {n} 張，保留 {keep}，淘汰 {reject}",
    "summary.reject_list": "淘汰清單（分數低到高）：",

    "plot.score": "分數",
    "plot.fwhm": "FWHM (px)",
    "plot.eccentricity": "離心率",
    "plot.n_stars": "星點數",
    "plot.background": "背景 (ADU)",
    "plot.snr": "SNR",
    "plot.altitude": "仰角 (°)",
    "plot.target": "目標",
    "plot.moon": "月亮",
    "plot.moon_phase": "月相 {p:.0f}%",
    "plot.title": "共 {n} 張：保留 {keep}，淘汰 {reject}",
    "plot.xlabel": "拍攝順序",
    "plot.placeholder": "量測完成後，這裡會顯示各指標的趨勢圖",

    "gui.no_folder": "尚未開啟資料夾",
    "gui.btn.open": "開啟",
    "gui.btn.open.help": "開啟放 light frames 的資料夾（{shortcut}）",
    "gui.menu.about": "關於 APU Pick",
    "gui.menu.file": "檔案",
    "gui.menu.open": "開啟資料夾…",
    "gui.menu.edit": "編輯",
    "gui.menu.copy": "拷貝",
    "gui.menu.select_all": "全選",
    "gui.menu.window": "視窗",
    "gui.menu.help": "說明",
    "gui.menu.check_updates": "開啟時檢查新版本",
    "gui.menu.releases": "下載頁面",
    "gui.update.badge": "↓ 新版 v{version}",
    "gui.update.help": "有新版本 {version}（目前是 {current}）。按一下用瀏覽器下載：{file}\n"
                       "只會連到 GitHub 查版本，一天最多一次；不想檢查可以在「說明」選單關掉。",
    "gui.update.page": "下載頁面",
    "gui.btn.measure": "量測",
    "gui.btn.remeasure": "重新量測",
    "gui.btn.measure.help": "量測每張的 FWHM、離心率、星點數與背景；幾百張約需幾分鐘",
    "gui.btn.stop": "停止",
    "gui.btn.move": "搬移淘汰片",
    "gui.btn.move.help": "把淘汰的片搬到淘汰片資料夾；隨時可以全部還原",
    "gui.btn.load": "讀取上次結果",
    "gui.btn.measure_new": "量測新檔案",
    "gui.btn.measure_new.help": "只量還沒有結果的檔案（新拍的、上次按停止沒量完的），量完加進現有的結果",
    "gui.measure_new.nothing": "沒有新檔案：資料夾裡的片都已經有量測結果了。",
    "gui.status.added": "已加入 {n} 張新量測的片，共 {total} 張",
    "gui.status.cancelled_kept": "已停止量測；量好的 {n} 張留著，按右側「量測」的「量測新檔案」可以補完剩下的",
    "gui.err.unexpected": "發生沒預期到的錯誤：\n{error}\n\n詳細內容記在：\n{log}\n回報問題時請附上這個檔案。",
    "gui.err.no_log": "（紀錄檔寫不進去）",
    "gui.btn.change": "變更…",
    "gui.btn.restore": "全部還原…",
    "gui.details": "說明",
    "gui.welcome.hint": "按右上角「開啟」，選擇放 light frames 的資料夾",
    "gui.welcome.ready": "按右上角「量測」開始",
    "gui.welcome.measuring": "量測中，完成後會在這裡顯示結果",

    "gui.group.result": "結果",
    "gui.group.result.info": "目前門檻下的保留與淘汰張數。門檻或分組一改，這裡、趨勢圖和清單都會立刻更新。",
    "gui.metric.frames": "張數",
    "gui.metric.kept": "保留",
    "gui.metric.rejected": "淘汰",
    "gui.metric.threshold": "門檻",
    "gui.metric.per_group": "各組不同",
    "gui.metric.ref_fwhm": "範本 FWHM",
    "gui.group.threshold": "保留門檻",
    "gui.group.threshold.info": "每張 0~100 分，是跟這批最好的 10% 比出來的。\n"
                                "自動：取「分數眾數−1.5×MAD」和及格線兩者較高的，大部分情況用這個就好。\n"
                                "最低分數：分數低於這個值就淘汰。\n"
                                "只留最好：只保留分數最高的這個比例。",
    "gui.method.auto": "自動",
    "gui.method.min_score": "最低分數",
    "gui.method.keep_best": "只留最好",
    "gui.slider.pass_line": "及格線",
    "gui.slider.min_score": "最低分數",
    "gui.slider.keep_best": "保留比例",
    "gui.value.points": "{v:.0f} 分",
    "gui.group.weights": "評分權重",
    "gui.group.weights.info": "每個指標在總分裡佔多少。滑桿是相對比例，右邊會換算成百分比；設成 0 就不看這一項。\n"
                              "建議權重（FWHM 35%、離心率 30%、星點數 20%、背景 15%）是對照肉眼挑片調出來的。\n"
                              "SNR 是亮星的訊噪比，薄雲、背景變亮都會讓它下降；預設 0（不計分），需要時再打開。\n"
                              "改了權重，分數分布和自動門檻都會跟著變。",
    "gui.weights.recommended": "建議權重",
    "gui.weights.custom": "自訂權重",
    "gui.btn.reset_weights": "恢復建議值",
    "gui.status.no_weights": "權重不能全部是 0",
    "summary.weights": "權重：{parts}",
    "gui.group.grouping": "分組",
    "gui.group.grouping.info": "每組各自算範本和門檻。不同濾鏡、曝光時間的背景和星點數差很多，混在一起算，"
                               "整組窄頻或短曝光的片會全部被淘汰。多晚的資料可以開「每晚分開」，每晚各自比較。"
                               "單眼的 B 快門計時常有一兩秒誤差（例如 301、302 秒），曝光差在「曝光誤差容許」以內的算同一組。\n\n"
                               "依 ISO／增益分開：單眼看 ISO、天文相機看增益（GAIN），不同 ISO 的背景和雜訊差很多。"
                               "每晚分開是看拍攝時間：相鄰兩張隔超過 8 小時算不同晚，跨過午夜沒關係。"
                               "依子資料夾分開：用「包含子資料夾」一次處理多個資料夾時（例如每晚一個資料夾），"
                               "每個資料夾各自比較；關閉時整批一起比。",
    "gui.toggle.filter": "依濾鏡分開",
    "gui.toggle.exposure": "依曝光時間分開",
    "gui.toggle.night": "每晚分開",
    "gui.toggle.gain": "依 ISO／增益分開",
    "gui.toggle.folder": "依子資料夾分開",
    "gui.slider.exposure_tolerance": "曝光誤差容許",
    "gui.value.seconds": "{v:.0f} 秒",
    "gui.group.measure": "量測",
    "gui.group.measure.info": "平行處理數越大越快，但也越吃記憶體，電腦變卡就調低。"
                              "量完的結果會存成資料夾裡的 selection_report.csv，下次開同一個資料夾會自動讀取。\n\n"
                              "監看資料夾：拍攝時打開，每 10 秒檢查一次，新檔案寫完就自動量測、加進結果，"
                              "門檻跟著整批重算。只量測不搬檔，搬檔還是要自己按。\n\n"
                              "包含子資料夾：一次處理底下所有子資料夾的影像（例如 light／iso800／每晚一個資料夾），"
                              "淘汰片搬到各自資料夾裡的 rejected。開啟的資料夾本身沒有影像、子資料夾有時會自動打開。"
                              "名稱含 dark、flat、bias、master、calibrated 的資料夾會跳過。",
    "gui.slider.workers": "平行處理數",
    "gui.toggle.watch": "監看資料夾",
    "gui.toggle.recursive": "包含子資料夾",
    "gui.status.watching": "監看中：共 {n} 張，有新檔案會自動量測",
    "gui.status.watch_measuring": "監看中：量測 {n} 張新檔案…",
    "gui.status.watch_added": "監看中：新增 {n} 張，最新是 {name}，共 {total} 張",
    "gui.status.watch_off": "已停止監看資料夾",
    "gui.group.rejects": "淘汰片",
    "gui.group.rejects.info": "淘汰的片只會搬到這個資料夾，不會刪除；按「全部還原」就會搬回原位。\n"
                              "用 PixInsight WBPP 的「+ Directory」加入整個 light 資料夾時，子資料夾也會被加進去，"
                              "可以把這裡改到 light 資料夾外面。\n"
                              "包含子資料夾時，預設搬到各資料夾裡的 rejected；改到別的地方時，會照原本的子資料夾結構放"
                              "（例如 目的地／0101／DSC00001.ARW），方便集中再挑一次，全部還原也搬得回去。",
    "gui.reject_folder": "淘汰片資料夾",
    "gui.reject_each": "各資料夾裡的 rejected",
    "gui.tab.plot": "趨勢圖",
    "gui.tab.list": "清單",
    "gui.tab.details": "門檻細節",
    "gui.only_reject": "只看淘汰片",
    "gui.btn.force_keep": "強制保留",
    "gui.btn.force_reject": "強制淘汰",
    "gui.btn.clear_override": "改回自動",
    "gui.override.help": "選取清單裡的片（{shortcut} / Shift 可多選）再按這裡，或在清單上按右鍵；手動決定會一直保留，重新量測或調門檻都不會改掉。\n"
                         "也可以在清單上直接按鍵：K 強制保留、X 強制淘汰、A 改回自動，只選一張時會接著跳到下一張"
                         "（注音等輸入法要先切到英數）",
    "gui.metric.manual": "手動覆寫",
    "gui.preview.hint": "點清單裡的一張片，這裡會顯示預覽",
    "gui.preview.loading": "載入中…",
    "gui.preview.failed": "無法預覽：{error}",
    "gui.preview.missing": "找不到這個檔案",
    "gui.preview.closeup": "放大 ×2（點縮圖換位置）",
    "gui.preview.sky_moon_up": "目標仰角 {alt:.0f}°｜月亮仰角 {moon:.0f}°，照亮 {illum:.0f}%，離目標 {sep:.0f}°",
    "gui.preview.sky_moon_down": "目標仰角 {alt:.0f}°｜月亮在地平線下（照亮 {illum:.0f}%）",
    "gui.col.file": "檔名",
    "gui.col.folder": "資料夾",
    "gui.col.result": "結果",
    "gui.col.score": "分數",
    "gui.col.fwhm": "FWHM",
    "gui.col.ecc": "離心率",
    "gui.col.stars": "星點數",
    "gui.col.bkg": "背景",
    "gui.col.snr": "SNR",
    "gui.col.alt": "仰角",
    "gui.col.moon": "月亮仰角",
    "gui.col.group": "分組",
    "gui.col.reason": "原因",
    "gui.pick_folder": "選擇放 light frames 的資料夾",
    "gui.pick_reject": "選擇淘汰片要搬去的資料夾",
    "gui.status.start": "按「開啟」選擇放 light frames 的資料夾",
    "gui.status.no_folder": "找不到資料夾：{folder}",
    "gui.status.found": "資料夾裡有 {n} 張 FITS，按「量測」開始",
    "gui.status.found_dirs": "{k} 個資料夾裡共有 {n} 張影像，按「量測」開始",
    "gui.status.no_fits": "這個資料夾裡沒有 FITS 檔案",
    "gui.status.loaded": "已讀取上次的量測結果（{n} 張），調門檻會即時更新",
    "gui.status.loaded_new": "。注意：有 {n} 張新檔案不在上次結果裡，按右側「量測」的「量測新檔案」只量這幾張",
    "gui.err.load": "讀取上次結果失敗：\n{error}",
    "gui.warn.pick_folder": "請先開啟放 light frames 的資料夾",
    "gui.status.measuring": "量測中 0/{n}{extra}…",
    "gui.status.includes_rejected": "（含之前淘汰的 {n} 張）",
    "gui.status.stopping": "停止中，等正在量的幾張做完…",
    "gui.status.progress": "量測中 {i}/{n}{left}：{name}",
    "gui.status.left_min": "，約剩 {m:.0f} 分",
    "gui.status.left_sec": "，約剩 {s:.0f} 秒",
    "gui.warn.report_save": "報表存不進去：{error}",
    "gui.status.done": "量測完成：{n} 張，花了 {m:.1f} 分",
    "gui.status.done_errors": "，其中 {n} 張量不到星",
    "gui.status.done_saved": "。結果已存到 {report}，下次開這個資料夾會直接讀取",
    "gui.status.cancelled": "已停止量測",
    "gui.status.failed": "量測失敗",
    "gui.err.measure": "量測時發生錯誤：\n\n{error}",
    "gui.status.bad_threshold": "門檻數字不合理：分數要在 0~100，只留最好的要在 1~100%",
    "gui.summary": "共 {n} 張：保留 {keep}，淘汰 {reject}{extra}",
    "gui.summary.one_threshold": "，門檻 {t:.1f} 分",
    "gui.summary.groups": "，{g} 組各自算門檻",
    "gui.move.nothing": "檔案位置已經跟目前的結果一致，不用搬。",
    "gui.move.out": "把 {n} 張淘汰片搬到：\n{dir}",
    "gui.move.out_each": "把 {n} 張淘汰片搬到各自資料夾裡的 rejected：",
    "gui.move.dir_line": "{dir}：{n} 張",
    "gui.move.more_dirs": "…還有 {n} 個資料夾",
    "gui.move.where_each": "（各資料夾裡的 rejected）",
    "gui.move.back": "把 {n} 張之前淘汰、現在變成保留的搬回原位",
    "gui.move.confirm": "確定要搬嗎？之後可以用「全部還原」搬回來。",
    "gui.move.error": "搬移時發生錯誤：\n{error}\n\n已經搬好的有記錄，可以用「全部還原」搬回。",
    "gui.move.done_out": "已搬移 {n} 張淘汰片",
    "gui.move.done_back": "已搬回 {n} 張",
    "gui.move.sep": "，",
    "gui.move.where": "（{dir}）",
    "gui.restore.nothing": "淘汰片資料夾裡沒有可以搬回的檔案。",
    "gui.restore.confirm": "把 {dir} 裡的 {n} 張 FITS 全部搬回原位？\n（手動放進去的也會一起搬回 light 資料夾）",
    "gui.restore.confirm_each": "把各資料夾裡 rejected 的 {n} 張全部搬回原位？\n（手動放進去的也會一起搬回所在的資料夾）",
    "gui.restore.error": "搬回時發生錯誤：\n{error}",
    "gui.restore.done": "已搬回 {n} 張",
    # 0.6
    "gui.slider.edit_help": "點一下可以直接輸入數字",
    "gui.btn.default_reject": "改回預設",
    "gui.reject_mirror": "（照原本的子資料夾結構放）",
    "gui.move.out_mirror": "把 {n} 張淘汰片搬到 {dir}，照原本的子資料夾結構放：",
    "gui.metric.kept_exposure": "保留片總曝光",
    "gui.metric.exposure_row": "{t}（{n} 張）",
    "summary.exposure": "保留片總曝光：{t}（{n} 張）",
    "summary.exposure_missing": "（其中 {n} 張沒有曝光時間，沒算進去）",
    "summary.exposure_line": "  {label}：保留 {n} 張，{t}",
    "summary.exposure_nights": "每晚：",
    "gui.plot.coord": "{name}（點一下到清單看這張）",
    "gui.status.loaded_renamed": "，其中 {n} 張的位置變了、依檔名認回",
    "gui.group.organize": "整理檔案",
    "gui.group.organize.info": "同一個資料夾混了多台相機、多個濾鏡或多種曝光時，依勾選的參數把影像搬進子資料夾，"
                               "例如 ASI2600MC／Ha／300s。原本就在子資料夾裡的（例如每晚一個資料夾）會保留那一層。"
                               "要先量測（或讀上次的結果）才能整理；量測結果、手動覆寫會跟著換位置，不用重新量測。\n\n"
                               "整理完會自動打開「包含子資料夾」。按「復原整理」可以全部搬回原位。"
                               "相機型號讀 FITS 的 INSTRUME、相機 RAW 裡相機寫的型號；讀不到的放在 UnknownCamera。",
    "gui.organize.camera": "依相機",
    "gui.organize.filter": "依濾鏡",
    "gui.organize.exposure": "依曝光時間",
    "gui.organize.gain": "依 ISO／增益",
    "gui.organize.night": "每晚一個資料夾",
    "gui.btn.organize": "整理…",
    "gui.btn.undo_organize": "復原整理",
    "gui.organize.no_keys": "請至少勾一個要依據的參數。",
    "gui.organize.nothing": "檔案已經照這些參數放好了，不用搬。",
    "gui.organize.restore_first": "有淘汰片還在淘汰片資料夾裡，請先按「全部還原」再整理或復原。",
    "gui.organize.confirm": "把 {n} 張影像搬進這些資料夾：\n{dirs}\n\n量測結果、手動覆寫會跟著換位置。之後可以按「復原整理」搬回原位。",
    "gui.organize.error": "整理時發生錯誤：\n{error}\n\n已經搬好的有記錄，可以用「復原整理」搬回。",
    "gui.organize.done": "已把 {n} 張整理進 {k} 個資料夾",
    "gui.organize.undo_nothing": "沒有可以搬回原位的整理紀錄。",
    "gui.organize.undo_confirm": "把整理過的 {n} 張搬回原位？",
    "gui.organize.undo_done": "已把 {n} 張搬回原位",
    # 0.7：清單右邊的資訊、直方圖
    "gui.pane.preview": "預覽",
    "gui.pane.info": "資訊",
    "gui.pane.hist": "直方圖",
    "info.shot": "拍攝",
    "info.time": "時間",
    "info.exposure": "曝光",
    "info.gain": "ISO／增益",
    "info.offset": "（偏移 {v}）",
    "info.filter": "濾鏡",
    "info.camera": "相機",
    "info.telescope": "望遠鏡",
    "info.focal": "焦長",
    "info.pixel": "像素大小",
    "info.scale": "像素尺度",
    "info.binning": "Binning",
    "info.temp": "感光元件溫度",
    "info.temp_set": "（設定 {t:.0f} °C）",
    "info.size": "影像尺寸",
    "info.object": "目標",
    "info.sky": "天空",
    "info.loading": "讀取檔案中…",
    "info.result": "結果",
    "info.verdict": "判定",
    "info.manual": "（手動）",
    "info.score": "分數",
    "info.score_value": "{s:.1f}（門檻 {t:.1f}）",
    "info.rank": "組內排名",
    "info.rank_value": "第 {r} 名／共 {n} 張",
    "info.group": "分組",
    "info.reasons": "原因",
    "info.trail": "星點拖尾",
    "info.trail_value": "{v:.2f}（上限 {limit}；正常約 1.1～1.3）",
    "info.breakdown": "分數拆解",
    "info.breakdown_row": "範本的 {pct:.0f}% × 權重 {w:.0f}% → {pts:.1f} 分（扣 {lost:.1f}）",
    "info.total": "合計",
    "info.no_score": "這張量不出分數（量測失敗或找不到星點）",
    "info.compare": "跟同組比",
    "info.compare_row": "{v}　中位數 {med}（{diff:+.0f}%）",
    "info.compare_ref": "　範本 {ref}",
    "gui.hist.loading": "讀取中…",
    "gui.hist.background": "背景",
    "gui.hist.saturation": "飽和",
    "gui.hist.adu": "ADU（對數）",
    "gui.hist.stretched": "拉伸後",
    "gui.hist.linear": "拉伸前",
    "gui.hist.rgb": "分色",
    "gui.hist.lum": "亮度",
    "gui.hist.stretched_axis": "亮度（跟預覽一樣拉伸過，0～255）",
    "gui.hist.mono": "L",
    "gui.hist.stats_head": "ADU\t背景\t最暗\t最亮\t飽和",
    "gui.hist.cast": "背景色偏：R/G {r:.2f}、B/G {b:.2f}（1.00 是中性）",
    # 像場分析
    "gui.pane.field": "像場",
    "field.single": "單張",
    "field.average": "最好 {n} 張平均",
    "field.view.grid": "九宮格",
    "field.view.quad": "四邊形",
    "field.legend.grid": "九宮格：照片四角、四邊、正中央各裁一塊（{n} px）；數字是那一區的星點大小（FWHM 中位數，px），紅色是最大的角",
    "field.legend.grid_best": "。照片取自分數最高的那張，數字是幾張的平均",
    "field.legend.quad": "四邊形：哪個角的星點大就往外凸（差異放大 {gain:g} 倍），虛線是完全平整的樣子；數字是 FWHM（px），短線是星點拉長的方向",
    "field.measuring": "量測像場中…（單張幾秒，平均要多等一下）",
    "field.no_frames": "還沒有保留的片可以平均",
    "field.failed": "量測失敗：{error}",
    "field.tilt": "傾斜",
    "field.tilt_value": "{v:.1f}%，{corner}最大（{level}）",
    "field.level.ok": "正常",
    "field.level.mild": "輕微",
    "field.level.bad": "明顯，建議調整",
    "field.curvature": "場曲",
    "field.curv_value": "{v:+.1f}%（四角比中間{dir}）",
    "field.bigger": "大",
    "field.smaller": "小",
    "field.center": "中心 FWHM",
    "field.corners": "四角 FWHM",
    "field.corners_value": "左上 {tl:.2f}、右上 {tr:.2f}、左下 {bl:.2f}、右下 {br:.2f}",
    "field.corner.tl": "左上角",
    "field.corner.tr": "右上角",
    "field.corner.bl": "左下角",
    "field.corner.br": "右下角",
    "field.pattern": "星點拉長",
    "field.pattern.none": "四角沒有明顯比中間拉長",
    "field.pattern.radial": "四角都朝中心方向拉長：常見是平場鏡／減焦鏡的後焦距不對",
    "field.pattern.tangential": "四角都繞著中心拉長：常見是平場鏡／減焦鏡的後焦距不對",
    "field.pattern.one_side": "只有一側拉長：比較像感光元件傾斜",
    "field.frames": "{n} 張平均；每區最多量 25 顆星",
    "field.frames_single": "每區最多量 25 顆星；單張會受當下視寧度影響，可以切到平均比較穩",
    "field.note.blank": "這張是空白的，量不到東西",
    "field.note.no_stars": "找不到星點",
    "field.note.few_stars": "有些區域星點太少（例如被星雲擋住），那一區不算",
    "field.note.undersampled": "星點很小（FWHM 不到 2 px），數字比較不準",
    "field.note.trailed": "星點本身都拖線，FWHM 被拉大，傾斜的數字只能參考",
    "gui.close.confirm": "還在量測中，確定要關閉嗎？",
}

_EN: dict[str, str] = {
    "term.keep": "Keep",
    "term.reject": "Reject",

    "metric.fwhm": "FWHM",
    "metric.eccentricity": "eccentricity",
    "metric.n_stars": "star count",
    "metric.background": "background",
    "metric.snr": "SNR",

    "error.read_failed": "Could not read file: {detail}",
    "error.blank": "Background noise is zero, possibly a blank image",
    "error.no_stars": "No stars detected",
    "error.few_fit_stars": "Only {detail} stars could be fitted, probably clouds or only hot pixels",
    "error.measure_failed": "Measurement failed: {detail}",
    "error.crashed": "The app crashed while measuring this frame; the file may be damaged",

    "reason.unscorable": "Could not be scored",
    "reason.manual_keep": "Kept manually",
    "reason.manual_reject": "Rejected manually",
    "reason.score_low": "Score {score:.1f} < {threshold:.1f} (weakest: {metric} {ratio:.2f})",
    "reason.fwhm_high": "FWHM {value:.2f} > {limit:.2f}",
    "reason.fwhm_max": "FWHM {value:.2f} > max {limit}",
    "reason.stars_low": "Stars {value} < {limit:.0f}",
    "reason.stars_min": "Stars {value} < min {limit}",
    "reason.ecc_high": "Eccentricity {value:.2f} > {limit:.2f}",
    "reason.ecc_max": "Eccentricity {value:.2f} > max {limit}",
    "reason.bkg_high": "Background {value:.0f} > {limit:.0f}",
    "reason.saturated_max": "Saturated fraction {value:.4f} > max {limit}",
    "reason.trail_max": "Star trails {value:.2f} > max {limit}",

    "group.filter": "Filter {value}",
    "group.no_filter": "No filter",
    "group.exposure": "{value} exposure",
    "group.night": "Night of {value}",
    "group.iso": "ISO {value}",
    "group.gain": "Gain {value}",
    "group.no_gain": "Unknown ISO / gain",
    "group.folder": "Folder {value}",
    "group.top_folder": "Top folder",
    "group.sep": " / ",
    "group.all": "All frames",

    "summary.reference": "Reference (average of the best frames per metric): {parts}",
    "summary.part_sep": ", ",
    "summary.stats": "Score mode {mode:.1f}, MAD {mad:.1f}, pass line {pass_line:.0f}",
    "summary.threshold": "Keep threshold = {threshold:.1f} ({how})",
    "summary.how.mode": "set by the score distribution",
    "summary.how.pass_line": "held at the pass line",
    "summary.how.min_score": "minimum score you set",
    "summary.how.keep_best": "keeping the best {n} frames",
    "summary.no_measurable": "No frame in this group could be measured; all rejected",
    "summary.group_header": "[{label}] {n} frames",
    "summary.total": "{n} frames: {keep} kept, {reject} rejected",
    "summary.reject_list": "Rejected frames (lowest score first):",

    "plot.score": "Score",
    "plot.fwhm": "FWHM (px)",
    "plot.eccentricity": "Eccentricity",
    "plot.n_stars": "Stars",
    "plot.background": "Background (ADU)",
    "plot.snr": "SNR",
    "plot.altitude": "Altitude (°)",
    "plot.target": "Target",
    "plot.moon": "Moon",
    "plot.moon_phase": "Moon {p:.0f}%",
    "plot.title": "{n} frames: {keep} kept, {reject} rejected",
    "plot.xlabel": "Capture order",
    "plot.placeholder": "Trend charts appear here after measuring",

    "gui.no_folder": "No folder open",
    "gui.btn.open": "Open",
    "gui.btn.open.help": "Open a folder of light frames ({shortcut})",
    "gui.menu.about": "About APU Pick",
    "gui.menu.file": "File",
    "gui.menu.open": "Open Folder…",
    "gui.menu.edit": "Edit",
    "gui.menu.copy": "Copy",
    "gui.menu.select_all": "Select All",
    "gui.menu.window": "Window",
    "gui.menu.help": "Help",
    "gui.menu.check_updates": "Check for New Versions at Startup",
    "gui.menu.releases": "Download Page",
    "gui.update.badge": "↓ New v{version}",
    "gui.update.help": "Version {version} is available (you have {current}). Click to download it in your browser: {file}\n"
                       "Only GitHub is contacted, at most once a day; turn this off in the Help menu.",
    "gui.update.page": "download page",
    "gui.btn.measure": "Measure",
    "gui.btn.remeasure": "Measure Again",
    "gui.btn.measure.help": "Measure FWHM, eccentricity, star count and background of every frame; "
                            "a few hundred frames take a few minutes",
    "gui.btn.stop": "Stop",
    "gui.btn.move": "Move Rejects",
    "gui.btn.move.help": "Move rejected frames to the reject folder; you can restore them any time",
    "gui.btn.load": "Load Last Results",
    "gui.btn.measure_new": "Measure New Files",
    "gui.btn.measure_new.help": "Measures only files without results yet (newly shot, or left over after Stop) and adds them to the current results",
    "gui.measure_new.nothing": "No new files: every frame in the folder already has results.",
    "gui.status.added": "Added {n} newly measured frames, {total} in total",
    "gui.status.cancelled_kept": "Measuring stopped; the {n} finished frames are kept. Use Measure New Files in the Measure group to do the rest.",
    "gui.err.unexpected": "An unexpected error occurred:\n{error}\n\nDetails were saved to:\n{log}\nPlease attach this file when reporting the problem.",
    "gui.err.no_log": "(the log file could not be written)",
    "gui.btn.change": "Change…",
    "gui.btn.restore": "Restore All…",
    "gui.details": "Details",
    "gui.welcome.hint": "Click “Open” at the top right to choose a folder of light frames",
    "gui.welcome.ready": "Click “Measure” at the top right to start",
    "gui.welcome.measuring": "Measuring… results appear here when done",

    "gui.group.result": "Result",
    "gui.group.result.info": "Kept and rejected counts at the current threshold. Changing the threshold or grouping "
                             "updates this, the trends and the frame list immediately.",
    "gui.metric.frames": "Frames",
    "gui.metric.kept": "Kept",
    "gui.metric.rejected": "Rejected",
    "gui.metric.threshold": "Threshold",
    "gui.metric.per_group": "Per group",
    "gui.metric.ref_fwhm": "Reference FWHM",
    "gui.group.threshold": "Keep Threshold",
    "gui.group.threshold.info": "Every frame gets 0–100 points, compared with the best 10% of this batch.\n"
                                "Auto: the higher of “score mode − 1.5 × MAD” and the pass line. Right for most nights.\n"
                                "Min Score: frames below this score are rejected.\n"
                                "Keep Best: keep only this share of the highest-scoring frames.",
    "gui.method.auto": "Auto",
    "gui.method.min_score": "Min Score",
    "gui.method.keep_best": "Keep Best",
    "gui.slider.pass_line": "Pass Line",
    "gui.slider.min_score": "Minimum Score",
    "gui.slider.keep_best": "Keep Ratio",
    "gui.value.points": "{v:.0f}",
    "gui.group.weights": "Score Weights",
    "gui.group.weights.info": "How much each metric counts toward the score. Sliders are relative; the right side shows "
                              "the resulting share. Set one to 0 to ignore it.\n"
                              "The recommended weights (FWHM 35%, eccentricity 30%, stars 20%, background 15%) were "
                              "tuned against hand-picked frames.\n"
                              "SNR is the signal-to-noise of the bright stars; thin cloud or a brighter sky lowers it. "
                              "It defaults to 0 (not scored); turn it up if you need it.\n"
                              "Changing weights also changes the score distribution and the auto threshold.",
    "gui.weights.recommended": "Recommended",
    "gui.weights.custom": "Custom",
    "gui.btn.reset_weights": "Restore Recommended",
    "gui.status.no_weights": "Weights can't all be 0",
    "summary.weights": "Weights: {parts}",
    "gui.group.grouping": "Grouping",
    "gui.group.grouping.info": "Each group gets its own reference and threshold. Different filters and exposures differ "
                               "a lot in background and star count; scored together, a whole narrowband or short-exposure "
                               "set would be rejected. For several nights, turn on By Night to compare each night separately. "
                               "Camera bulb timing is often off by a second or two (301 s vs 302 s); exposures within "
                               "Exposure Tolerance of each other count as one group.\n\n"
                               "By ISO / Gain: ISO for cameras, GAIN for astronomy cameras; background and noise differ "
                               "a lot between ISO settings. By Night looks at capture times: a gap of more than 8 hours "
                               "between frames starts a new night, so crossing midnight is fine. By Subfolder: with "
                               "Include Subfolders (for example one folder per night), each folder is compared on its "
                               "own; when off, everything is compared together.",
    "gui.toggle.filter": "By Filter",
    "gui.toggle.exposure": "By Exposure",
    "gui.toggle.night": "By Night",
    "gui.toggle.gain": "By ISO / Gain",
    "gui.toggle.folder": "By Subfolder",
    "gui.slider.exposure_tolerance": "Exposure Tolerance",
    "gui.value.seconds": "{v:.0f} s",
    "gui.group.measure": "Measurement",
    "gui.group.measure.info": "More parallel workers is faster but uses more memory; lower it if the computer slows down. "
                              "Results are saved as selection_report.csv in the folder and load automatically next time.\n\n"
                              "Watch Folder: turn it on while shooting. The folder is checked every 10 seconds; "
                              "new files are measured once they finish writing and added to the results, "
                              "and thresholds are recalculated for the whole set. It only measures; "
                              "moving files is still up to you.\n\n"
                              "Include Subfolders: handle the images in every subfolder at once (for example "
                              "light / iso800 / one folder per night); rejected frames go to the rejected folder inside "
                              "their own folder. It turns on by itself when the folder you open has no images but its "
                              "subfolders do. Folders named dark, flat, bias, master or calibrated are skipped.",
    "gui.slider.workers": "Parallel Workers",
    "gui.toggle.watch": "Watch Folder",
    "gui.toggle.recursive": "Include Subfolders",
    "gui.status.watching": "Watching: {n} frames. New files will be measured automatically.",
    "gui.status.watch_measuring": "Watching: measuring {n} new files…",
    "gui.status.watch_added": "Watching: added {n}, latest {name}, {total} frames in total",
    "gui.status.watch_off": "Stopped watching the folder",
    "gui.group.rejects": "Rejected Frames",
    "gui.group.rejects.info": "Rejected frames are only moved to this folder, never deleted; Restore All puts them back.\n"
                              "PixInsight WBPP's “+ Directory” also adds subfolders of the light folder, "
                              "so you may want this folder outside the light folder.\n"
                              "With Include Subfolders, rejects go to the rejected folder inside each folder by default; "
                              "choose another folder and the subfolder structure is kept there (for example "
                              "destination / 0101 / DSC00001.ARW), handy for a second pass. Restore All still puts "
                              "everything back.",
    "gui.reject_folder": "Reject folder",
    "gui.reject_each": "The rejected folder inside each folder",
    "gui.tab.plot": "Trends",
    "gui.tab.list": "Frames",
    "gui.tab.details": "Threshold Details",
    "gui.only_reject": "Rejects Only",
    "gui.btn.force_keep": "Force Keep",
    "gui.btn.force_reject": "Force Reject",
    "gui.btn.clear_override": "Back to Auto",
    "gui.override.help": "Select frames in the list ({shortcut} / Shift for several), then click here or right-click the list. "
                         "Manual choices stick through re-measuring and threshold changes.\n"
                         "Or press a key in the list: K force keep, X force reject, A back to auto; with one frame "
                         "selected, the next one is selected afterwards.",
    "gui.metric.manual": "Manual overrides",
    "gui.preview.hint": "Select a frame in the list to preview it",
    "gui.preview.loading": "Loading…",
    "gui.preview.failed": "Can't preview: {error}",
    "gui.preview.missing": "File not found",
    "gui.preview.closeup": "Close-up ×2 (click the thumbnail to move)",
    "gui.preview.sky_moon_up": "Target altitude {alt:.0f}° | Moon {moon:.0f}° up, {illum:.0f}% lit, {sep:.0f}° away",
    "gui.preview.sky_moon_down": "Target altitude {alt:.0f}° | Moon below horizon ({illum:.0f}% lit)",
    "gui.col.file": "File",
    "gui.col.folder": "Folder",
    "gui.col.result": "Result",
    "gui.col.score": "Score",
    "gui.col.fwhm": "FWHM",
    "gui.col.ecc": "Eccentricity",
    "gui.col.stars": "Stars",
    "gui.col.bkg": "Background",
    "gui.col.snr": "SNR",
    "gui.col.alt": "Altitude",
    "gui.col.moon": "Moon Alt",
    "gui.col.group": "Group",
    "gui.col.reason": "Reason",
    "gui.pick_folder": "Choose the folder with your light frames",
    "gui.pick_reject": "Choose where rejected frames go",
    "gui.status.start": "Click “Open” to choose a folder of light frames",
    "gui.status.no_folder": "Folder not found: {folder}",
    "gui.status.found": "Found {n} FITS files. Click “Measure” to start.",
    "gui.status.found_dirs": "Found {n} images in {k} folders. Click “Measure” to start.",
    "gui.status.no_fits": "No FITS files in this folder",
    "gui.status.loaded": "Loaded last results ({n} frames). Threshold changes update instantly.",
    "gui.status.loaded_new": " Note: {n} new files aren't in the last results. Use Measure New Files to measure just those.",
    "gui.err.load": "Could not load the last results:\n{error}",
    "gui.warn.pick_folder": "Open a folder of light frames first",
    "gui.status.measuring": "Measuring 0/{n}{extra}…",
    "gui.status.includes_rejected": " (including {n} previously rejected)",
    "gui.status.stopping": "Stopping after the frames in progress…",
    "gui.status.progress": "Measuring {i}/{n}{left}: {name}",
    "gui.status.left_min": ", about {m:.0f} min left",
    "gui.status.left_sec": ", about {s:.0f} s left",
    "gui.warn.report_save": "Could not save the report: {error}",
    "gui.status.done": "Done: {n} frames in {m:.1f} min",
    "gui.status.done_errors": ", {n} with no measurable stars",
    "gui.status.done_saved": ". Results saved to {report} and will load automatically next time.",
    "gui.status.cancelled": "Measuring stopped",
    "gui.status.failed": "Measuring failed",
    "gui.err.measure": "An error occurred while measuring:\n\n{error}",
    "gui.status.bad_threshold": "Invalid threshold: scores must be 0–100 and “Keep Best” 1–100%",
    "gui.summary": "{n} frames: {keep} kept, {reject} rejected{extra}",
    "gui.summary.one_threshold": ", threshold {t:.1f}",
    "gui.summary.groups": ", separate thresholds for {g} groups",
    "gui.move.nothing": "Files already match the current results. Nothing to move.",
    "gui.move.out": "Move {n} rejected frames to:\n{dir}",
    "gui.move.out_each": "Move {n} rejected frames into the rejected folder inside each folder:",
    "gui.move.dir_line": "{dir}: {n}",
    "gui.move.more_dirs": "…and {n} more folders",
    "gui.move.where_each": " (rejected folder inside each folder)",
    "gui.move.back": "Move {n} previously rejected frames that are now kept back to their original folder",
    "gui.move.confirm": "Go ahead? You can undo this later with “Restore All”.",
    "gui.move.error": "An error occurred while moving files:\n{error}\n\n"
                      "Files already moved are logged and can be put back with “Restore All”.",
    "gui.move.done_out": "Moved {n} rejected frames",
    "gui.move.done_back": "moved {n} back",
    "gui.move.sep": ", ",
    "gui.move.where": " ({dir})",
    "gui.restore.nothing": "There is nothing to restore in the reject folder.",
    "gui.restore.confirm": "Move all {n} FITS files in {dir} back?\n"
                           "(Files you put there by hand also go back to the light folder.)",
    "gui.restore.confirm_each": "Move all {n} files in each folder's rejected folder back?\n"
                                "(Files you put there yourself also go back to that folder.)",
    "gui.restore.error": "An error occurred while restoring:\n{error}",
    "gui.restore.done": "Restored {n} frames",
    # 0.6
    "gui.slider.edit_help": "Click to type a number",
    "gui.btn.default_reject": "Use Default",
    "gui.reject_mirror": "(keeps the subfolder structure)",
    "gui.move.out_mirror": "Move {n} rejected frames to {dir}, keeping the subfolder structure:",
    "gui.metric.kept_exposure": "Kept exposure",
    "gui.metric.exposure_row": "{t} ({n})",
    "summary.exposure": "Kept exposure: {t} ({n} frames)",
    "summary.exposure_missing": "({n} of them have no exposure time and aren't counted)",
    "summary.exposure_line": "  {label}: {n} kept, {t}",
    "summary.exposure_nights": "Per night:",
    "gui.plot.coord": "{name} (click to show it in the list)",
    "gui.status.loaded_renamed": "; {n} had moved and were matched by file name",
    "gui.group.organize": "Organize Files",
    "gui.group.organize.info": "When one folder mixes cameras, filters or exposures, move the images into subfolders by "
                               "the settings you tick, for example ASI2600MC / Ha / 300s. Images already in subfolders "
                               "(for example one folder per night) keep that level. Measure first (or load the last "
                               "results); measurements and manual overrides follow the files, so there's no need to "
                               "measure again.\n\nInclude Subfolders turns on afterwards. Undo Organize moves everything "
                               "back. The camera model comes from INSTRUME in FITS files and from the model the camera writes into "
                               "RAW files; frames without one go to UnknownCamera.",
    "gui.organize.camera": "By Camera",
    "gui.organize.filter": "By Filter",
    "gui.organize.exposure": "By Exposure",
    "gui.organize.gain": "By ISO / Gain",
    "gui.organize.night": "One Folder per Night",
    "gui.btn.organize": "Organize…",
    "gui.btn.undo_organize": "Undo Organize",
    "gui.organize.no_keys": "Tick at least one setting to organize by.",
    "gui.organize.nothing": "Files are already organized this way. Nothing to move.",
    "gui.organize.restore_first": "Some rejected frames are still in the reject folder. Use “Restore All” first.",
    "gui.organize.confirm": "Move {n} images into these folders:\n{dirs}\n\nMeasurements and manual overrides follow "
                            "the files. You can move them back later with “Undo Organize”.",
    "gui.organize.error": "An error occurred while organizing:\n{error}\n\n"
                          "Files already moved are recorded; “Undo Organize” moves them back.",
    "gui.organize.done": "Organized {n} images into {k} folders",
    "gui.organize.undo_nothing": "There's nothing organized to move back.",
    "gui.organize.undo_confirm": "Move the {n} organized images back to where they were?",
    "gui.organize.undo_done": "Moved {n} images back",
    # 0.7: info and histogram beside the frame list
    "gui.pane.preview": "Preview",
    "gui.pane.info": "Info",
    "gui.pane.hist": "Histogram",
    "info.shot": "Capture",
    "info.time": "Time",
    "info.exposure": "Exposure",
    "info.gain": "ISO / Gain",
    "info.offset": " (offset {v})",
    "info.filter": "Filter",
    "info.camera": "Camera",
    "info.telescope": "Telescope",
    "info.focal": "Focal length",
    "info.pixel": "Pixel size",
    "info.scale": "Pixel scale",
    "info.binning": "Binning",
    "info.temp": "Sensor temp",
    "info.temp_set": " (set {t:.0f} °C)",
    "info.size": "Image size",
    "info.object": "Target",
    "info.sky": "Sky",
    "info.loading": "Reading the file…",
    "info.result": "Result",
    "info.verdict": "Verdict",
    "info.manual": " (manual)",
    "info.score": "Score",
    "info.score_value": "{s:.1f} (threshold {t:.1f})",
    "info.rank": "Rank in group",
    "info.rank_value": "{r} of {n}",
    "info.group": "Group",
    "info.reasons": "Reasons",
    "info.trail": "Star trails",
    "info.trail_value": "{v:.2f} (max {limit}; normal is about 1.1–1.3)",
    "info.breakdown": "Score Breakdown",
    "info.breakdown_row": "{pct:.0f}% of reference × weight {w:.0f}% → {pts:.1f} pts (−{lost:.1f})",
    "info.total": "Total",
    "info.no_score": "No score for this frame (measurement failed or no stars found)",
    "info.compare": "Compared with the Group",
    "info.compare_row": "{v}  median {med} ({diff:+.0f}%)",
    "info.compare_ref": "  reference {ref}",
    "gui.hist.loading": "Loading…",
    "gui.hist.background": "Background",
    "gui.hist.saturation": "Saturation",
    "gui.hist.adu": "ADU (log)",
    "gui.hist.stretched": "Stretched",
    "gui.hist.linear": "Linear",
    "gui.hist.rgb": "RGB",
    "gui.hist.lum": "Luminance",
    "gui.hist.stretched_axis": "Brightness (stretched like the preview, 0–255)",
    "gui.hist.mono": "L",
    "gui.hist.stats_head": "ADU\tBackground\tLowest\tHighest\tSaturated",
    "gui.hist.cast": "Background color: R/G {r:.2f}, B/G {b:.2f} (1.00 is neutral)",
    # field analysis
    "gui.pane.field": "Field",
    "field.single": "This Frame",
    "field.average": "Best {n} Average",
    "field.view.grid": "Grid",
    "field.view.quad": "Quad",
    "field.legend.grid": "Grid: crops ({n} px) from the corners, edges and center of the photo; numbers are the star size in that cell (median FWHM, px), red marks the largest corner",
    "field.legend.grid_best": ". Crops come from the best-scoring frame; numbers are the average",
    "field.legend.quad": "Quad: a corner with larger stars bulges outward (differences ×{gain:g}); the dashed square is a perfectly flat field. Numbers are FWHM (px), short lines show the elongation direction",
    "field.measuring": "Measuring the field… (a few seconds per frame)",
    "field.no_frames": "No kept frames to average yet",
    "field.failed": "Measurement failed: {error}",
    "field.tilt": "Tilt",
    "field.tilt_value": "{v:.1f}%, largest at the {corner} ({level})",
    "field.level.ok": "fine",
    "field.level.mild": "slight",
    "field.level.bad": "noticeable, worth adjusting",
    "field.curvature": "Curvature",
    "field.curv_value": "{v:+.1f}% (corners {dir} than the center)",
    "field.bigger": "larger",
    "field.smaller": "smaller",
    "field.center": "Center FWHM",
    "field.corners": "Corner FWHM",
    "field.corners_value": "TL {tl:.2f}, TR {tr:.2f}, BL {bl:.2f}, BR {br:.2f}",
    "field.corner.tl": "top left",
    "field.corner.tr": "top right",
    "field.corner.bl": "bottom left",
    "field.corner.br": "bottom right",
    "field.pattern": "Elongation",
    "field.pattern.none": "Corners aren't noticeably more elongated than the center",
    "field.pattern.radial": "All corners stretch toward the center: often the flattener / reducer spacing is off",
    "field.pattern.tangential": "All corners stretch around the center: often the flattener / reducer spacing is off",
    "field.pattern.one_side": "Only one side is stretched: looks more like sensor tilt",
    "field.frames": "Average of {n} frames; up to 25 stars per cell",
    "field.frames_single": "Up to 25 stars per cell; one frame depends on the seeing, the average is steadier",
    "field.note.blank": "This frame is blank",
    "field.note.no_stars": "No stars found",
    "field.note.few_stars": "Some cells have too few stars (nebula in the way, for example) and are left out",
    "field.note.undersampled": "Stars are very small (FWHM under 2 px); the numbers are less reliable",
    "field.note.trailed": "The stars are trailed, which inflates FWHM; treat the tilt number as a rough guide",
    "gui.close.confirm": "Measuring is still running. Close anyway?",
}

_CATALOG = {"zh": _ZH, "en": _EN}
