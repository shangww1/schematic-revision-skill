# -*- coding: utf-8 -*-
"""S1.4 离线单测：pin_landing / intent_fulfilled / 重连 stub 几何检查。

不依赖 EDA 客户端、不依赖网络。除单元用例外，还用 S1.3 已落盘的真实 CLI 证据
（evidence/mode_a_reattach/s1_3/run_u2_move）做一次回算，验证 pin_landing 与
stub 几何检查在真实重连结果上都判通过。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from intent_compiler import intent_fulfilled  # noqa: E402
from netlist_diff import pin_landing  # noqa: E402
from orthogonal_check import (  # noqa: E402
    check_reattach_stubs,
    check_stub_integrity,
)

REAL_S1_3 = ROOT / "evidence" / "mode_a_reattach" / "s1_3" / "run_u2_move"


def _nl(comp_pins: dict[str, dict[str, str | None]]) -> dict:
    """构造最小网表：{位号: {引脚号: 网名}} → CLI 导出网表结构。"""
    comps = {}
    for ref, pins in comp_pins.items():
        comps["id_" + ref] = {
            "props": {"Designator": ref},
            "pinInfoMap": {
                pn: {"number": pn, "name": "P" + pn, "net": net}
                for pn, net in pins.items()
            },
        }
    return {"components": comps}


# ---------------------------------------------------------------- pin_landing
def test_pin_landing_normal_kept():
    b = _nl({"U2": {"1": "3V3", "3": "I2C_SCL"}, "U1": {"1": "3V3"}})
    a = _nl({"U2": {"1": "3V3", "3": "I2C_SCL"}, "U1": {"1": "3V3"}})
    r = pin_landing(b, a)
    assert r["passed"] is True and r["orphan"] == [] and r["kept"] == 3


def test_pin_landing_orphan_detached():
    b = _nl({"U2": {"1": "3V3", "3": "I2C_SCL"}})
    a = _nl({"U2": {"1": "3V3", "3": None}})  # U2.3 脱线
    r = pin_landing(b, a)
    assert r["passed"] is False
    assert ["U2", "3"] in r["orphan"]
    assert r["changes"][0]["afterNet"] is None


def test_pin_landing_wrong_net():
    b = _nl({"U2": {"1": "3V3", "3": "I2C_SCL"}})
    a = _nl({"U2": {"1": "3V3", "3": "I2C_SDA"}})  # U2.3 换到了别的网
    r = pin_landing(b, a)
    assert r["passed"] is False
    assert ["U2", "3"] in r["orphan"]
    assert r["changes"][0]["beforeNet"] == "I2C_SCL" and r["changes"][0]["afterNet"] == "I2C_SDA"


def test_pin_landing_accepts_cli_envelope():
    b = {"netlist": _nl({"U2": {"1": "3V3"}})}
    a = {"netlist": _nl({"U2": {"1": "3V3"}})}
    assert pin_landing(b, a)["passed"] is True


# ---------------------------------------------------------------- intent_fulfilled
def test_intent_fulfilled_true_for_scope_move():
    intent = {"scope_refs": ["J2", "R1", "U2"]}
    ld = {"moved_ref": "U2", "before": {"x": 1580, "y": 350}, "after": {"x": 1500, "y": 350}}
    r = intent_fulfilled(intent, ld)
    assert r["intent_fulfilled"] is True and r["moved_in_scope"] is True


def test_intent_fulfilled_false_for_carrier_mh1():
    # 真实闭环里实际移动的是 MH1（不在 scope），scope 内元件未动 → 不能算意图达成
    intent = {"scope_refs": ["J2", "R1", "U2"]}
    ld = {"layout_ref": "MH1", "before": {"x": 300, "y": 100}, "after": {"x": 500, "y": 100}}
    r = intent_fulfilled(intent, ld)
    assert r["intent_fulfilled"] is False and r["moved_in_scope"] is False


# ---------------------------------------------------------------- check_reattach_stubs
def test_reattach_stubs_valid_pass():
    stubs = [
        {"pin": "1", "net": "3V3", "tip": [1455, 335], "end": [1415, 335], "flagPos": [1415, 335]},
        {"pin": "2", "net": "GND", "tip": [1545, 335], "end": [1585, 335], "flagPos": [1585, 335]},
    ]
    pins = {"1": (1455, 335), "2": (1545, 335)}
    bodies = [(1705, 330, 1755, 370)]  # U7 体，远离 stub
    r = check_reattach_stubs(stubs, pin_positions=pins, body_boxes=bodies)
    assert r["passed"] is True and r["checked"] == 2 and r["problems"] == []
    # 接入 check_stub_integrity 总门
    net_map = {"3V3": {("U2", "1", "P1")}, "GND": {("U2", "2", "P2")}}
    g = check_stub_integrity(
        net_map, before_map=dict(net_map),
        reattach_stubs=stubs, pin_positions=pins, body_boxes=bodies,
    )
    assert g["passed"] is True


def test_reattach_stubs_rejects_diagonal_offpin_and_body():
    pins = {"1": (1455, 335), "2": (1455, 345)}
    bodies = [(1415, 330, 1440, 340)]
    # 1) 斜线 + 起点不在引脚热点
    bad1 = [{"pin": "1", "net": "3V3", "tip": [1456, 336], "end": [1415, 350], "flagPos": [1415, 350]}]
    r1 = check_reattach_stubs(bad1, pin_positions=pins, body_boxes=bodies)
    assert r1["passed"] is False
    reasons = " ".join(p["reason"] for p in r1["problems"])
    assert "non-orthogonal stub" in reasons and "does not land on pin tip" in reasons
    # 2) 正交但压符号体
    bad2 = [{"pin": "2", "net": "GND", "tip": [1455, 335], "end": [1415, 335], "flagPos": [1415, 335]}]
    r2 = check_reattach_stubs(bad2, pin_positions={"2": (1455, 335)}, body_boxes=bodies)
    assert r2["passed"] is False
    assert any(p["reason"] == "stub crosses symbol body" for p in r2["problems"])


# ---------------------------------------------------------------- 真实 S1.3 证据回算
@pytest.mark.skipif(not (REAL_S1_3 / "report.json").exists(), reason="S1.3 真实证据未生成")
def test_real_s1_3_evidence_passes_new_guards():
    report = json.loads((REAL_S1_3 / "report.json").read_text(encoding="utf-8"))
    b = json.loads((REAL_S1_3 / "netlist_before.json").read_text(encoding="utf-8"))
    a = json.loads((REAL_S1_3 / "netlist_after.json").read_text(encoding="utf-8"))
    pl = pin_landing(b, a)
    assert pl["passed"] is True and pl["orphan"] == [], pl
    assert pl["kept"] == 77, pl["kept"]

    chosen = report["chosen"]
    dx, dy = chosen["displacement"]["dx"], chosen["displacement"]["dy"]
    pins_doc = json.loads(
        (ROOT / "evidence" / "mode_a_reattach" / "s1_1" / "analysis.json").read_text(encoding="utf-8")
    )
    pin_tips = {}
    for p in pins_doc["u2"]["pins"]:
        tx, ty = p["tip"]
        pin_tips[str(p["num"])] = (tx + dx, ty + dy)
    reattached = report["mutate"]["reattached"]
    geo = check_reattach_stubs(reattached, pin_positions=pin_tips)
    assert geo["passed"] is True and geo["checked"] == len(reattached), geo
