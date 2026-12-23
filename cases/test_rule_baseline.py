# -*- coding: utf-8 -*-
"""阶段 2：规则基线（规则哈希 + 阈值快照 + 禁用类别登记）离线测试。

守什么：
- 仓库里的规则文件与 `rules/pcb-rules.baseline.json` 一致（verify_rules_file → match）；
- 改任一阈值 / 禁用任一规则 / 删条目 / 加规则 / 改级别 → REJECT 且带原因码；恢复 → 通过；
- 规则文件哈希被改（与基线不符）→ RULE_BASELINE_MISMATCH；未登记文件 → unregistered；
- 禁用类别（如 D004/D006）不在白名单里 → RULE_CATEGORY_DISABLED（白名单为空：一个都不许关）；
- `rules/pcb-rules.hs_bga.json` 的 `constraint_gate` 标注存在，且 R1–R5 阈值数值未动。

纯离线：不调用 EDA、不调用 LLM、不修改仓库内任何文件。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import rule_baseline as rb  # noqa: E402

RULES_HS = ROOT / "rules" / "pcb-rules.hs_bga.json"


def _doc() -> dict:
    return json.loads(RULES_HS.read_text(encoding="utf-8"))


def _entry(baseline: dict) -> dict:
    rel = "rules/pcb-rules.hs_bga.json"
    return {"rules": baseline["rules"][rel]}


# --------------------------------------------------------------------------- 基线存在且一致
def test_baseline_loads_and_all_registered_files_match():
    baseline = rb.load_baseline()
    assert baseline["schema"] == "pcb-rules-baseline/1"
    assert baseline["allowed_disabled_categories"] == []
    assert "rules/pcb-rules.hs_bga.json" in baseline["files"]
    for rel in baseline["files"]:
        res = rb.verify_rules_file(ROOT / rel, baseline=baseline)
        assert res["status"] == "match", (rel, res)


def test_rules_doc_matches_baseline_snapshot():
    baseline = rb.load_baseline()
    res = rb.verify_rules_doc(_doc(), _entry(baseline))
    assert res["passed"] is True, res["reason_codes"]


# --------------------------------------------------------------------------- 改阈值 → 拒绝；恢复 → 通过
def test_threshold_change_rejected_and_restore_passes():
    baseline = rb.load_baseline()
    orig = _doc()
    tampered = copy.deepcopy(orig)
    assert tampered["rules"]["R5"]["clearance_mil"] == 3.94
    tampered["rules"]["R5"]["clearance_mil"] = 9.0  # 悄悄放宽间距阈值
    bad = rb.verify_rules_doc(tampered, _entry(baseline))
    assert bad["passed"] is False and "RULE_BASELINE_MISMATCH" in bad["reason_codes"]
    # 恢复 → 通过
    good = rb.verify_rules_doc(copy.deepcopy(orig), _entry(baseline))
    assert good["passed"] is True


def test_disabled_rule_rejected():
    baseline = rb.load_baseline()
    tampered = copy.deepcopy(_doc())
    tampered["rules"]["R5"]["enabled"] = False  # 关掉 error 级规则假装通过
    res = rb.verify_rules_doc(tampered, _entry(baseline))
    assert res["passed"] is False and "RULE_DISABLED" in res["reason_codes"]


def test_level_change_rejected():
    baseline = rb.load_baseline()
    tampered = copy.deepcopy(_doc())
    tampered["rules"]["R5"]["level"] = "warn"  # error → warn 降级
    res = rb.verify_rules_doc(tampered, _entry(baseline))
    assert res["passed"] is False and "RULE_BASELINE_MISMATCH" in res["reason_codes"]


def test_list_size_change_rejected():
    baseline = rb.load_baseline()
    tampered = copy.deepcopy(_doc())
    tampered["rules"]["R3"]["pairs"] = tampered["rules"]["R3"]["pairs"][:-1]
    res = rb.verify_rules_doc(tampered, _entry(baseline))
    assert res["passed"] is False and "RULE_BASELINE_MISMATCH" in res["reason_codes"]


def test_unknown_rule_rejected():
    baseline = rb.load_baseline()
    tampered = copy.deepcopy(_doc())
    tampered["rules"]["R6"] = {"id": "R6", "name": "随意新增", "enabled": True, "level": "warn"}
    res = rb.verify_rules_doc(tampered, _entry(baseline))
    assert res["passed"] is False and "RULE_BASELINE_MISMATCH" in res["reason_codes"]


# --------------------------------------------------------------------------- 文件哈希 / 未登记 / 缺失
def test_file_hash_mismatch_rejected():
    baseline = rb.load_baseline()
    tampered = copy.deepcopy(baseline)
    rel = "rules/pcb-rules.hs_bga.json"
    tampered["files"][rel]["sha256"] = "0" * 64
    res = rb.verify_rules_file(RULES_HS, baseline=tampered)
    assert res["status"] == "mismatch" and res["reason_code"] == "RULE_BASELINE_MISMATCH"


def test_unregistered_rules_file_is_flagged(tmp_path):
    copy_path = tmp_path / "strict_rules.json"
    copy_path.write_text(RULES_HS.read_text(encoding="utf-8"), encoding="utf-8")
    res = rb.verify_rules_file(copy_path)
    assert res["status"] == "unregistered", res
    assert res["reason_code"] is None
    assert res["sha256"] and len(res["sha256"]) == 64


def test_missing_baseline_reported(tmp_path):
    with pytest.raises(rb.RuleBaselineError) as ei:
        rb.load_baseline(tmp_path / "no-such-baseline.json")
    assert ei.value.code == "RULE_BASELINE_MISSING"
    res = rb.verify_rules_file(RULES_HS, baseline_path=tmp_path / "no-such-baseline.json")
    assert res["status"] == "error" and res["reason_code"] == "RULE_BASELINE_MISSING"


# --------------------------------------------------------------------------- 禁用类别登记
def test_disabled_categories_registry():
    baseline = rb.load_baseline()
    ok = rb.check_disabled_categories([], baseline)
    assert ok["passed"] is True
    bad = rb.check_disabled_categories(["D004"], baseline)
    assert bad["passed"] is False and bad["reason_code"] == "RULE_CATEGORY_DISABLED"
    assert bad["notAllowed"] == ["D004"]
    # 白名单里显式允许时才放行
    allow = copy.deepcopy(baseline)
    allow["allowed_disabled_categories"] = ["D004"]
    assert rb.check_disabled_categories(["D004"], allow)["passed"] is True


# --------------------------------------------------------------------------- rules 标注 + 真实证据派生
def test_rules_file_has_constraint_gate_annotation_and_thresholds_intact():
    doc = _doc()
    cg = doc.get("constraint_gate")
    assert isinstance(cg, dict) and cg.get("schema") == "constraint-gate/1"
    assert cg["rules"]["R5"]["enforced"] is True
    assert cg["rules"]["R1"]["enforced"] == "declared_only"
    assert cg["highspeed"]["enforced"] == "declared_only"
    r5 = doc["rules"]["R5"]
    assert r5["clearance_mil"] == 3.94 and r5["min_track_mil"] == 3.75
    assert doc["rules"]["R4"]["groups"] == []


def test_build_constraint_gate_from_real_evidence():
    """用 hs_bga commit 证据（review_after / drc before+after / rules）派生 constraint_gate。"""
    ev = ROOT / "evidence" / "hs_bga" / "pcb" / "commit"
    doc = _doc()
    review = json.loads((ev / "review_after.json").read_text(encoding="utf-8"))
    drc_before = json.loads((ev / "drc_before.json").read_text(encoding="utf-8"))
    drc_after = json.loads((ev / "drc_after.json").read_text(encoding="utf-8"))
    baseline = rb.load_baseline()
    sha = rb.verify_rules_file(RULES_HS, baseline=baseline)["sha256"]

    gate = rb.build_constraint_gate(doc, review_doc=review,
                                    drc_docs=[drc_before, drc_after],
                                    rule_set_sha256=sha)
    assert gate["schema"] == "constraint-gate/1" and gate["ruleSetSha256"] == sha
    assert gate["summary"]["enforced"] == ["R3", "R5"]
    assert set(gate["summary"]["declaredOnly"]) == {"R1", "R2", "R4", "highspeed"}
    by_id = {r["id"]: r for r in gate["rules"]}
    assert by_id["R5"]["enforced"] is True and by_id["R5"]["violations"] == 0
    assert by_id["R3"]["enforced"] is True and by_id["R3"].get("checked") == 20
    assert by_id["R1"]["enforced"] == "declared_only" and by_id["R1"].get("reason")
    assert gate["drc"]["mode"] == "routed" and gate["drc"]["disabled"] == []
    assert gate["drc"]["enabled"] == list(rb.DRC_CODES)

    dis = rb.derive_disabled_categories([drc_before, drc_after], doc)
    assert dis == []
    assert rb.check_disabled_categories(dis, baseline)["passed"] is True
