# -*- coding: utf-8 -*-
"""S2 高速能力离线测试：highspeed 算法自测、五份报告、约束链扩展与 I009–I012。

全部离线、无 EDA、无 LLM。报告由 scripts/highspeed_report.js 生成。
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pcb_constraints as pc  # noqa: E402
import pcb_translate as pt  # noqa: E402

S2 = ROOT / "evidence" / "hs_bga" / "s2"
PCBS = ROOT / "examples" / "hs_bga" / "pcb" / "PCB1.epcb2"


def _node(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=180)


def test_highspeed_selftest_all_green():
    """公式/反解/几何/合成铜线实测 12 项断言必须全绿。"""
    r = _node(str(ROOT / "scripts" / "highspeed_report.js"), "--selftest")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    doc = json.loads(r.stdout)
    assert doc["passed"] == doc["total"] and doc["total"] >= 12, doc


@pytest.mark.parametrize("name,key", [
    ("impedance_report.json", "rows"),
    ("diff_pair_report.json", "rows"),
    ("length_match.json", "rows"),
    ("reference_plane.json", "rows"),
    ("crosstalk.json", "pairs"),
])
def test_five_reports_exist(name, key):
    doc = json.loads((S2 / name).read_text(encoding="utf-8"))
    assert key in doc
    assert doc["schema"].startswith("hs-")


def test_reports_tiers_are_honest_for_placement_only_board():
    """hs_bga 只有放置、无铜：所有报告必须标 declared only / no_copper，不得谎称 measured。"""
    imp = json.loads((S2 / "impedance_report.json").read_text(encoding="utf-8"))
    assert imp["rows"]
    for r in imp["rows"]:
        assert r["status"] == "no_copper"
        assert r["tier"] == "declared only"
        assert r["solvedPerLayer"], "no-copper 行应给出逐层解算表"
    diff = json.loads((S2 / "diff_pair_report.json").read_text(encoding="utf-8"))
    for r in diff["rows"]:
        assert r["status"] == "no_copper"
        assert r["tier"] == "declared only"
    ln = json.loads((S2 / "length_match.json").read_text(encoding="utf-8"))
    assert len(ln["rows"]) == 3
    for r in ln["rows"]:
        assert r["status"] == "no_copper" and r["tier"] == "declared only"
    xt = json.loads((S2 / "crosstalk.json").read_text(encoding="utf-8"))
    assert xt["status"] == "no_copper"


def test_impedance_targets_cover_usb_sdio_qspi():
    imp = json.loads((S2 / "impedance_report.json").read_text(encoding="utf-8"))
    nets = {r["net"] for r in imp["rows"]}
    assert "SD_CLK" in nets and "QSPI_CLK" in nets
    # USB_DP/DN 是差分对成员：90Ω 属差分目标，不能算单端 90Ω 列表里
    assert "USB_DP" not in nets and "USB_DN" not in nets
    diff = json.loads((S2 / "diff_pair_report.json").read_text(encoding="utf-8"))
    usb = diff["rows"][0]
    assert usb["name"] == "USB" and usb["targetZdiff"] == 90 and usb["gapMil"] == 6


def test_constraints_chain_accepts_highspeed_fields():
    board = pc.load_board_summary(PCBS)
    c = json.loads((S2 / "constraints_sample.json").read_text(encoding="utf-8"))
    res = pc.check_constraints(c, board)
    assert res["passed"], res
    tr = pt.translate(c, board)
    ec = tr["props"]["engineConfig"]
    for k in ("impedance", "length_groups", "reference_planes", "stackup"):
        assert k not in ec, "声明字段不得塞进 engineConfig: %s" % k
    rows = {r["from"]: r for r in tr["field_map"]}
    for k in ("impedance", "length_groups", "reference_planes", "stackup"):
        assert rows[k]["tier"] == "declared_only" and rows[k]["present"] is True
    assert any("declared_only" in w for w in tr["warnings"])
    assert any("impedance" in s["field"] for s in tr["skipped"])


def test_board_checks_reject_bad_highspeed_fields():
    board = pc.load_board_summary(PCBS)
    base = json.loads((S2 / "constraints_sample.json").read_text(encoding="utf-8"))

    c = copy.deepcopy(base)
    c["impedance"][0]["net"] = "NO_SUCH_NET"
    codes = {e["code"] for e in pc.validate_against_board(c, board)}
    assert "UNKNOWN_NET" in codes

    c = copy.deepcopy(base)
    c["reference_planes"][0]["layer_id"] = 99
    codes = {e["code"] for e in pc.validate_against_board(c, board)}
    assert "UNKNOWN_LAYER" in codes

    c = copy.deepcopy(base)
    c["length_groups"][0]["nets"] = ["USB_DP"]
    codes = {e["code"] for e in pc.validate_against_board(c, board)}
    assert "LENGTH_GROUP_TOO_SMALL" in codes

    c = copy.deepcopy(base)
    c["impedance"][0]["target_ohm"] = 5
    errs = pc.validate_record(c, ROOT / "rules" / "pcb-constraint-schema.json")
    assert errs, "schema 应拒绝 5Ω（<20Ω）"


def test_intent_reports_highspeed_rule_violations():
    """I009–I012：错误声明必须被 intent 门拦下。"""
    script = r"""
const path = require('path');
const D = require('./scripts/lib/design');
const { runIntent } = require('./scripts/lib/intent');
function make(nets, expect) {
  return { name: 't', parts: [{ id: 'R1', symbol: 'RES', footprint: 'R0603', value: '1k', pins: { 1: 'A', 2: 'B' } }],
           powers: {}, nets, expect };
}
case1 = D.normalize(make({ GHOST: { impedance: 90 } }, null), 't.json');
r1 = runIntent(case1, { placedOnly: true });
case2 = D.normalize(make({}, { highspeed: { diffPairs: [{ name: 'X', positive: 'USB_DP', negative: 'USB_DN' }] } }), 't.json');
r2 = runIntent(case2, { placedOnly: true });
case3 = D.normalize(make({}, { highspeed: { lengthGroups: [{ name: 'G', nets: ['A'], toleranceMil: 5 }] } }), 't.json');
r3 = runIntent(case3, { placedOnly: true });
case4 = D.normalize(make({}, { highspeed: { referencePlanes: [{ net: 'GND', layer: 9 }] } }), 't.json');
r4 = runIntent(case4, { placedOnly: true });
console.log(JSON.stringify({
  i009: r1.errors.map(e => e.id), i010: r2.errors.map(e => e.id),
  i011: r3.errors.map(e => e.id), i012: r4.warnings.map(e => e.id)
}));
"""
    r = _node("-e", script)
    assert r.returncode == 0, r.stderr[-1500:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert "I009" in out["i009"], out
    assert "I010" in out["i010"], out
    assert "I011" in out["i011"], out
    assert "I012" in out["i012"], out
