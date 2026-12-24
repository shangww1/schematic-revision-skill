# -*- coding: utf-8 -*-
"""阶段 3：hs_bga 附加几何检查（scripts/pcb_extra_checks.js）离线回归。

- 真实板（evidence/hs_bga/pcb/commit/after.epcb2.gz）上六类有结果，warn-only 且不参与 P6 门；
- 已知无问题类别（碎线 / 长斜线 / 盘中孔 / 板边距）必须报 0；
- 用合成几何逐类验证检测器正例（确保不是恒 0 的空壳）；
- 重跑脚本结果与落盘证据计数一致（可复现）。
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SCRIPT = ROOT / "scripts" / "pcb_extra_checks.js"
PROFILE = ROOT / "rules" / "board-profile.hs_bga.json"
EVID = ROOT / "evidence" / "hs_bga" / "pcb" / "extra_checks.json"
FACTS = ROOT / "evidence" / "hs_bga" / "facts.json"
COMMIT_REPORT = ROOT / "evidence" / "hs_bga" / "pcb" / "commit" / "pcb_run_report.json"
PCB_INPUT = ROOT / "evidence" / "hs_bga" / "pcb" / "commit" / "after.epcb2.gz"

CATEGORIES = ["short_stubs", "long_diagonals", "t_junctions", "body_crossings",
              "via_in_pad", "edge_clearance"]
CLEAN_ON_REAL_BOARD = ["edge_clearance", "long_diagonals", "short_stubs", "via_in_pad"]


def _node() -> str:
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node not on PATH")
    return exe


def test_extra_checks_evidence_and_facts_consistent():
    d = json.loads(EVID.read_text(encoding="utf-8"))
    assert d["schema"] == "pcb-extra-checks/1"
    assert d["tier"] == "warn-only" and d["warnOnly"] is True
    assert d["participationInP6Gate"] is False
    assert d["pcb"] == "evidence/hs_bga/pcb/commit/after.epcb2.gz"
    assert len(d["pcbSha256"]) == 64

    for k in CATEGORIES:
        assert k in d["categories"] and k in d["counts"], k
        assert d["categories"][k]["level"] == "warn"
        assert d["categories"][k]["count"] == d["counts"][k]
        assert len(d["categories"][k]["findings"]) <= d["categories"][k]["count"]

    # 本轮已知无问题类别报 0（若有新问题，这里会明确失败，不允许悄悄变成非 0）
    for k in CLEAN_ON_REAL_BOARD:
        assert d["counts"][k] == 0, "%s 应为 0，实际 %s" % (k, d["counts"][k])
    assert sorted(d["knownCleanCategories"]) == CLEAN_ON_REAL_BOARD
    # 穿器件 / T 分叉确有发现（warn，不是门禁）
    assert d["counts"]["body_crossings"] >= 1
    assert d["counts"]["t_junctions"] >= 1
    assert d["totalWarnings"] == sum(d["counts"].values())

    prof = json.loads(PROFILE.read_text(encoding="utf-8"))
    for k, v in prof["extra_checks"].items():
        if k == "note":
            continue
        assert d["thresholds"][k] == v, (k, d["thresholds"].get(k), v)

    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    assert facts["extraChecks"]["counts"] == d["counts"]
    assert facts["extraChecks"]["warnOnly"] is True
    assert facts["extraChecks"]["participationInP6Gate"] is False
    assert facts["extraChecks"]["source"] == "pcb/extra_checks.json"


def test_extra_checks_do_not_affect_p6_gate():
    commit = json.loads(COMMIT_REPORT.read_text(encoding="utf-8"))
    assert commit["verdict"] == "COMMIT"
    assert commit["P6"]["passed"] is True
    p6_text = json.dumps(commit["P6"], ensure_ascii=False)
    assert "extra_checks" not in p6_text and "extraChecks" not in p6_text
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    assert facts["pcbRoute"]["p6"] is True and facts["pcbRoute"]["verdict"] == "COMMIT"


def test_extra_checks_rerun_matches_evidence(tmp_path):
    out = tmp_path / "extra.json"
    proc = subprocess.run(
        [_node(), str(SCRIPT), "--pcb", str(PCB_INPUT), "--profile", str(PROFILE),
         "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    fresh = json.loads(out.read_text(encoding="utf-8"))
    saved = json.loads(EVID.read_text(encoding="utf-8"))
    assert fresh["counts"] == saved["counts"]
    assert fresh["pcbSha256"] == saved["pcbSha256"]
    assert fresh["thresholds"] == saved["thresholds"]


# 合成几何：六类各命中 1 次（验证检测器不是恒 0 空壳）
_SYNTH_GEO = {
    "pads": [
        {"ref": "R1", "num": "1", "net": "A", "x": 100, "y": 100, "w": 20, "h": 20, "hole": None, "layer": 1, "shape": "rect"},
        {"ref": "R1", "num": "2", "net": "B", "x": 140, "y": 100, "w": 20, "h": 20, "hole": None, "layer": 1, "shape": "rect"},
        {"ref": "U9", "num": "1", "net": "V", "x": 500, "y": 500, "w": 20, "h": 20, "hole": None, "layer": 1, "shape": "rect"},
    ],
    "tracks": [
        # 碎线：长 0.5 mil 且两端悬空
        {"net": "S", "layer": 1, "x1": 200, "y1": 200, "x2": 200.5, "y2": 200, "width": 5},
        # 长斜线：26.6°、长 111.8 mil
        {"net": "D", "layer": 1, "x1": 300, "y1": 300, "x2": 400, "y2": 350, "width": 5},
        # T 分叉：B 的端点 (150,600) 落在 A 的内部
        {"net": "TA", "layer": 1, "x1": 100, "y1": 600, "x2": 200, "y2": 600, "width": 5},
        {"net": "TB", "layer": 1, "x1": 150, "y1": 600, "x2": 150, "y2": 650, "width": 5},
        # 穿器件：异网走线穿过 R1 焊盘包围盒（x 90..150, y 90..110）
        {"net": "Z", "layer": 1, "x1": 80, "y1": 100, "x2": 160, "y2": 100, "width": 5},
        # 板边距：走线贴着板框（净距为负）
        {"net": "E", "layer": 1, "x1": 0, "y1": 20, "x2": 20, "y2": 20, "width": 5},
    ],
    "vias": [
        # 盘中孔：过孔中心落在焊盘 (500,500) 内
        {"net": "V", "x": 500, "y": 500, "width": 12, "hole": 6},
    ],
    "pours": [],
    "strings": [],
    "outline": {"x1": 0, "y1": 0, "x2": 1000, "y2": 1000},
}


def test_extra_checks_detector_fires_on_synthetic_geometry(tmp_path):
    geo_file = tmp_path / "geo.json"
    geo_file.write_text(json.dumps(_SYNTH_GEO), encoding="utf-8")
    code = (
        "const fs=require('fs');"
        "const m=require(%s);"
        "const geo=JSON.parse(fs.readFileSync(%s,'utf8'));"
        "process.stdout.write(JSON.stringify(m.analyzeGeometry(geo, {}).counts));"
    ) % (json.dumps(str(SCRIPT).replace("\\", "/")), json.dumps(str(geo_file).replace("\\", "/")))
    proc = subprocess.run([_node(), "-e", code], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr[-500:]
    counts = json.loads(proc.stdout)
    for k in CATEGORIES:
        assert counts[k] == 1, (k, counts)
