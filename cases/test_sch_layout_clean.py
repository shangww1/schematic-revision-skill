"""S4+/二次整改：原理图排版干净度守卫（离线、只读）。

度量实现见 `scripts/sch_layout_metrics.py`（与真实客户端 `.esch2` 记录同口径）：
  TT 文字×文字 / TB 文字×元件体 / TW 文字×走线 / WB 走线穿旗标或端口体 / BB 元件体×元件体
  outParts / outTexts 元件或文字越出模块框

本文件锁定二次整改的验收线：
  1. 三页的 TT / TB / TW / BB / outParts / outTexts 必须为 0（文字之间、文字压元件、
     文字压走线、元件互相压、文字/元件越框——用户投诉的「元素与文字重合」全部清零）；
  2. 10 个框选标记 RECT、10 条中文标题、3 条页面注记必须原样保留（逐字相同，不得删改）；
  3. 页面尺寸不得超过旧版（MCU_CLK 从 A0 3670×3940 收到 ≤2430×2650；IO_MECH 不变；POWER_USB 不变）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCH_DIR = ROOT / "examples" / "hs_bga" / "sch" / "Schematic1"
DESIGN = ROOT / "evidence" / "hs_bga" / "s1" / "hs_bga_design.json"

sys.path.insert(0, str(ROOT / "scripts"))
import sch_layout_metrics as M  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")

# 旧版（整改前）页面尺寸上限：新页不得超过
PAGE_MAX = {
    "POWER_USB": (1300, 1050),
    "MCU_CLK": (2430, 2650),
    "IO_MECH": (1710, 1810),
}

TITLES = [
    "电源 POWER", "USB 接口 USB", "主控 MCU", "时钟 CLOCK", "QSPI 闪存 QSPI",
    "去耦电容 DECOUP", "SD 卡接口 SDIO", "调试与交互 DEBUG", "模拟采集 ADC", "机械与测试点 MECH",
]


def _pages():
    return {p.stem: M.load_page(str(p)) for p in sorted(SCH_DIR.glob("*.esch2"))}


def test_no_text_or_body_overlap_on_any_page():
    res = M.scan_sch_dir(str(SCH_DIR))
    pages = {k: v for k, v in res.items() if v["hasFrames"]}
    assert set(pages) == {"POWER_USB", "MCU_CLK", "IO_MECH"}, pages.keys()
    bad = {}
    for name, v in pages.items():
        c = v["counts"]
        if any(c[k] for k in ("TT", "TB", "TW", "BB", "outParts", "outTexts")):
            bad[name] = {k: c[k] for k in ("TT", "TB", "TW", "BB", "outParts", "outTexts")}
    assert not bad, "文字/元件/走线仍有重合：%s\n%s" % (
        bad, json.dumps({n: pages[n]["details"] for n in bad}, ensure_ascii=False)[:1500])


def test_wire_through_flag_bodies_reduced_to_known_tail():
    """WB（走线穿过旗标/端口符号体）：整改前 21 处；现为 ≤6（残余是 GND 旗标短桩贴着
    旗标符号体边缘 1–4 mil 的「贴边」，不是文字/元件重叠；已如实记录在 s4 报告）。"""
    res = M.scan_sch_dir(str(SCH_DIR))
    total = sum(v["counts"]["WB"] for k, v in res.items() if v["hasFrames"])
    assert total <= 6, "WB 走线穿符号体仍有 %d 处" % total


def test_frames_titles_notes_preserved_verbatim():
    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    want_titles = sorted(b["title"] for b in design["blocks"])
    want_notes = sorted(design["sheetNotes"][k] for k in design["sheetNotes"])
    got_titles, got_notes, frames_total = [], [], 0
    for p in sorted(SCH_DIR.glob("*.esch2")):
        d = M.load_page(str(p))
        frames_total += len(d["frames"])
        for t in d["texts"]:
            if t["key"] == "TEXT":
                if t["fs"] == 14:
                    got_titles.append(t["val"])
                elif t["fs"] == 10 and t["val"].startswith("注："):
                    got_notes.append(t["val"])
    assert frames_total == 10, frames_total
    assert sorted(got_titles) == want_titles == sorted(TITLES)
    assert sorted(got_notes) == want_notes
    # 说明文字：每块至少一行，且所有字号 9 的行拼回去包含原说明（自动折行不改字）
    joined = {}
    for p in sorted(SCH_DIR.glob("*.esch2")):
        d = M.load_page(str(p))
        buf = []
        for t in d["texts"]:
            if t["key"] == "TEXT" and t["fs"] == 9:
                buf.append(re.sub(r"\s+", "", t["val"]))
        joined[p.stem] = "".join(buf)
    all_desc = "".join(re.sub(r"\s+", "", b["desc"]) for b in design["blocks"])
    # 每个块的说明去掉空白后必须能在页面文字中找到（跨行拼接）
    blob = "".join(joined.values())
    for b in design["blocks"]:
        key = re.sub(r"\s+", "", b["desc"])
        assert key in blob, "说明文字被改动或丢失：%s …" % b["title"]


def test_page_sizes_not_larger_than_previous_revision():
    res = M.scan_sch_dir(str(SCH_DIR))
    for name, (mw, mh) in PAGE_MAX.items():
        w, h = res[name]["page_size"]
        assert w <= mw and h <= mh, "%s 页面 %sx%s 超过上限 %sx%s" % (name, w, h, mw, mh)
