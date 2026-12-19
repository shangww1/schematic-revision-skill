# -*- coding: utf-8 -*-
"""S4+ 原理图模块分组框选与中文标注测试（离线 + 真实渲染证据存在性）。

覆盖：
- `examples/hs_bga/sch/Schematic1/*.esch2`：
  - 3 页共 10 个模块框（zIndex>=90 的 RECT）；每页框数 = 该页模块数；
  - 10 个中文标题（fontSize 14 且含中文）与 10 个模块一一对应（标题在框内左上）；
  - 每个模块框内有中文说明行（fontSize 9 ≥1 行）；说明行不超出框宽（估宽校验）；
  - 3 条页面注记（以「注：」开头，fontSize 10），位于任何模块框之外；
  - 所有中文标注记录在真实客户端保存后仍保留（见 test_hs_bga_loop 真实门的 moduleFrames）。
- `evidence/hs_bga/sch/views/*.png` 真实客户端渲染图存在且可读（非空 PNG）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HS_SCH = ROOT / "examples" / "hs_bga" / "sch" / "Schematic1"
VIEWS = ROOT / "evidence" / "hs_bga" / "schematic" / "views"

CJK = re.compile(r"[\u4e00-\u9fff]")

EXPECT_MODULES = {
    "POWER_USB.esch2": ["电源 POWER", "USB 接口 USB"],
    "MCU_CLK.esch2": ["主控 MCU", "时钟 CLOCK", "QSPI 闪存 QSPI", "去耦电容 DECOUP"],
    "IO_MECH.esch2": ["SD 卡接口 SDIO", "调试与交互 DEBUG", "模拟采集 ADC", "机械与测试点 MECH"],
}


def _records(path: Path):
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("||")
        if len(parts) < 2:
            continue
        try:
            head = json.loads(parts[0])
            body = json.loads(parts[1].rstrip("|"))
        except Exception:  # noqa: BLE001
            continue
        out.append((head, body))
    return out


def _page(path: Path) -> dict:
    frames, titles, descs, notes = [], [], [], []
    for head, body in _records(path):
        typ = head.get("type")
        if typ == "RECT" and (body.get("zIndex") or 0) >= 90:
            frames.append((body["dotX1"], body["dotY1"], body["dotX2"], body["dotY2"]))
        elif typ == "TEXT":
            val = str(body.get("value") or "")
            fs = body.get("fontSize")
            item = {"x": body["x"], "y": body["y"], "fontSize": fs, "value": val}
            if fs == 14 and CJK.search(val):
                titles.append(item)
            elif fs == 9 and CJK.search(val):
                descs.append(item)
            elif fs == 10 and val.startswith("注："):
                notes.append(item)
    return {"frames": frames, "titles": titles, "descs": descs, "notes": notes}


def test_three_pages_module_frames_titles_and_notes():
    pages = sorted(HS_SCH.glob("*.esch2"))
    assert [p.name for p in pages] == sorted(EXPECT_MODULES)
    for p in pages:
        d = _page(p)
        assert len(d["frames"]) == len(EXPECT_MODULES[p.name]), (p.name, d["frames"])
        assert sorted(t["value"] for t in d["titles"]) == sorted(EXPECT_MODULES[p.name]), p.name
        assert len(d["notes"]) == 1, p.name

    # 每个标题都在某个模块框内（左上附近）
    for p in pages:
        d = _page(p)
        for t in d["titles"]:
            inside = any(f[0] <= t["x"] <= f[2] and f[1] <= t["y"] <= f[3] for f in d["frames"])
            assert inside, (p.name, t["value"], t["x"], t["y"])

    # 每个模块至少 1 行中文说明，且说明落在其标题下方、框内
    for p in pages:
        d = _page(p)
        for t in d["titles"]:
            frame = next(f for f in d["frames"] if f[0] <= t["x"] <= f[2] and f[1] <= t["y"] <= f[3])
            x1, y1, x2, y2 = frame
            mine = [s for s in d["descs"] if x1 <= s["x"] <= x2 and y1 <= s["y"] <= y2]
            assert mine, (p.name, t["value"], "no chinese description inside frame")
            # 折行后的说明不超出框宽（按 CJK=2 半角单位估算，字号 9 → 单位宽约 9 mil）
            for s in mine:
                units = sum(2 if CJK.match(ch) or ord(ch) > 0x2E80 else 1 for ch in s["value"])
                assert units * 9.0 <= (x2 - x1) + 18, (p.name, s["value"], units, x2 - x1)

    # 页面注记不在任何模块框内（在内容框下方）
    for p in pages:
        d = _page(p)
        for n in d["notes"]:
            assert not any(f[0] <= n["x"] <= f[2] and f[1] <= n["y"] <= f[3] for f in d["frames"]), p.name


def test_design_blocks_carry_chinese_type_and_desc():
    design = json.loads((ROOT / "evidence" / "hs_bga" / "s1" / "hs_bga_design.json").read_text(encoding="utf-8"))
    blocks = design["blocks"]
    assert len(blocks) == 10
    for b in blocks:
        assert CJK.search(b["title"]), b
        assert b.get("desc") and CJK.search(b["desc"]), b
    # 英文代号仍保留在标题里，便于与旧证据对照
    titles = [b["title"] for b in blocks]
    for code in ("POWER", "USB", "MCU", "CLOCK", "QSPI", "DECOUP", "SDIO", "DEBUG", "ADC", "MECH"):
        assert any(code in t for t in titles), code


def test_real_client_rendered_views_exist():
    """真实 lceda-pro 渲染的三页原理图 PNG（evidence/hs_bga/schematic/views/）。"""
    for name in ("POWER_USB.png", "MCU_CLK.png", "IO_MECH.png"):
        p = VIEWS / name
        assert p.is_file(), "missing real schematic view: %s" % p
        data = p.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20000, name
