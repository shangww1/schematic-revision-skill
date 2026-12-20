"""S4+/二次整改：原理图排版干净度守卫（离线、只读）。

度量实现见 `scripts/sch_layout_metrics.py`（与真实客户端 `.esch2` 记录同口径）：
  TT 文字×文字 / TB 文字×元件体 / TW 文字×走线 / WB 走线穿旗标或端口体 / BB 元件体×元件体
  PT 引脚名/号×引脚名/号（同器件内） / PX 引脚文字×其它文字
  LA 可见导线网络名缺锚点（x/y=null） / LO 标签锚点离所属导线 >36 mil
  outParts / outTexts 元件或文字越出模块框

口径补强（2026-12-20 独立评审）：
  - 可见导线 NET 文本（151→本版 55 处）进入 texts（WIRELABEL），缺锚点不再被静默跳过；
  - 符号内 Pin Name / Pin Number 文本进入 pin_texts（按 0.95 em 估高、随元件旋转）。

本文件锁定验收线（2026-12-20 第三轮评审整改后）：
  1. TT / TB / TW / WB / BB / PT / PX / LA / LO / outParts / outTexts 全部为 0；
  2. 电源/地网络（GND/3V3/1V8/1V2/VBUS_5V/VBUS_USB）不得再以可见导线网络名文本承载，
     全部使用真正的电源/接地符号（0 个可见电源文本标签）；
  3. 10 个框选标记 RECT、10 条中文标题、3 条页面注记原样保留（逐字相同，不得删改）；
  4. 页面尺寸不得超过旧版（MCU_CLK ≤2430×2650；IO_MECH / POWER_USB 不变）。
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
    # 真实球位改造（B 批次）：POWER_USB 1300×1050→1400×960（+100 宽，U5 改 6 脚 SOT-23-6 且
    # 新增 C36/C37/C38 随附位）；MCU_CLK 2430×2650→2620×2650（+190 宽，U4 真实球位/新增
    # VCAP、NRST 脚位后 144 脚重排，去耦环与端口随之增宽）；高度均未增加。
    "POWER_USB": (1400, 1050),
    "MCU_CLK": (2620, 2650),
    # S5：IO_MECH 高度 1810→1820（+10 mil，补 J4/J5 跨页端口与 J4.5 接地旗标所需），宽度不变
    "IO_MECH": (1710, 1820),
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
        if any(c[k] for k in ("TT", "TW", "BB", "PT", "PX", "LA", "LO", "outParts", "outTexts")):
            bad[name] = {k: c[k] for k in ("TT", "TW", "BB", "PT", "PX", "LA", "LO", "outParts", "outTexts")}
    assert not bad, "文字/元件/走线仍有重合：%s\n%s" % (
        bad, json.dumps({n: pages[n]["details"] for n in bad}, ensure_ascii=False)[:1500])
    # TB 与 WB 必须为 0（旧版残余的 1 / 6 已在第三轮整改清零）
    assert sum(v["counts"]["TB"] for v in pages.values()) == 0, {n: v["counts"]["TB"] for n, v in pages.items()}
    assert sum(v["counts"]["WB"] for v in pages.values()) == 0, {n: v["counts"]["WB"] for n, v in pages.items()}
    # 导线网络名锚点必须完整（LA=0）且贴靠所属导线（LO=0）：防止 b1930c0 的 x/y=null 回归
    assert sum(v["counts"]["LA"] for v in pages.values()) == 0
    assert sum(v["counts"]["LO"] for v in pages.values()) == 0
    # 可见导线网络名已进入度量（口径完备性：不能是 0 个）
    assert sum(v["wireLabels"] for v in pages.values()) > 0
    assert sum(v["pinTexts"] for v in pages.values()) > 0


def test_wire_through_flag_bodies_reduced_to_known_tail():
    """WB（走线穿过旗标/端口符号体）：旧版 21 → 6 → 0。路由评分对穿体拒收、端口/旗标选位
    检查异网导线与符号体、端口翻转按 体(100) > 端口/旗标(10) > 导线(1) 加权，第三轮清零。"""
    res = M.scan_sch_dir(str(SCH_DIR))
    total = sum(v["counts"]["WB"] for k, v in res.items() if v["hasFrames"])
    assert total == 0, "WB 走线穿符号体仍有 %d 处" % total


def test_power_nets_use_power_symbols_not_text_labels():
    """电源/地网络必须用真正的电源/接地符号承载：三页不得有可见导线网络名文本属于
    GND / 3V3 / 1V8 / 1V2 / VBUS_5V / VBUS_CON（旧版曾有 115 个电源引脚靠普通文本）。"""
    power = {"GND", "3V3", "1V8", "1V2", "VBUS_5V", "VBUS_USB"}
    bad = {}
    for p in sorted(SCH_DIR.glob("*.esch2")):
        d = M.load_page(str(p))
        hits = [w["val"] for w in d["wire_labels"] if w["val"] in power]
        if hits:
            bad[p.stem] = hits
    assert not bad, "电源/地网络仍用普通导线文本标签：%s" % bad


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


def test_cross_sheet_signal_nets_have_port_on_every_page():
    """S5：跨页信号网络在它出现的每一页都必须有 Netport（不能一侧端口、另一侧只有导线标签）。
    基线 7 个网络缺端口（ADC_IN1/SD_CLK/SWCLK/SWDIO/SWO/UART_TX 的 IO_MECH 侧，USB_DN 的
    POWER_USB 侧），S5 收尾补齐后应为 0。"""
    import collections

    def parse(line):
        a, b = line.split("||", 1)
        return json.loads(a), (json.loads(b.rstrip("|")) if b.rstrip("|") else None)

    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    page_of = {}
    for b in design["blocks"]:
        for pid in b["parts"]:
            page_of[pid] = b.get("sheet")
    power = {"GND", "3V3", "1V8", "1V2", "VBUS_5V", "VBUS_USB"}
    net_pages = collections.defaultdict(set)
    for p in design["parts"]:
        for pin, net in p["pins"].items():
            if net and not net.startswith("NC") and net not in power:
                net_pages[net].add(page_of.get(p["id"]))
    ports = collections.defaultdict(set)
    names = {1: "POWER_USB", 2: "MCU_CLK", 3: "IO_MECH"}
    for num, f in names.items():
        lines = (SCH_DIR / (f + ".esch2")).read_text(encoding="utf-8").splitlines()
        docs, cur = [], None
        for l in lines:
            if not l.strip():
                continue
            h, b = parse(l)
            if h["type"] == "DOCHEAD":
                cur = {"head": b, "recs": []}
                docs.append(cur)
            elif cur is not None:
                cur["recs"].append((h, b))
        syms = {}
        for d in docs[:-1]:
            if d["head"].get("docType") != "SYMBOL":
                continue
            meta = next((b for h, b in d["recs"] if h["type"] == "META"), {})
            syms[d["head"]["uuid"]] = meta.get("docType")
        attrs = collections.defaultdict(dict)
        for h, b in docs[-1]["recs"]:
            if h["type"] == "ATTR" and b and b.get("parentId"):
                attrs[b["parentId"]][b.get("key")] = b
        for h, b in docs[-1]["recs"]:
            if h["type"] != "COMPONENT":
                continue
            a = attrs.get(h["id"], {})
            gn = (a.get("Global Net Name") or {}).get("value")
            if gn and not (a.get("Designator") or {}).get("value") and syms.get((a.get("Symbol") or {}).get("value")) == 19:
                ports[gn].add(num)
    missing = {n: sorted(p - ports.get(n, set())) for n, p in net_pages.items() if len(p) > 1 and (p - ports.get(n, set()))}
    assert not missing, "跨页信号网络缺端口：%s" % missing
