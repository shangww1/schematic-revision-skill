# -*- coding: utf-8 -*-
"""阶段 2：规格门（spec_gate）与验收判据（criteria_check）——离线测试。

两部分：
1. 正向：用仓库已有的两份真实闭环证据构建 spec 并跑 criteria_check，必须全绿：
   - evidence/mode_a_reattach/s1_5/  （move+reattach，真正移动 U2）
   - evidence/real_loop_report.json（safe-carrier，MH1 载体，+ evidence/negative_control.json）
2. 负向注入（≥8 条）：越权 ref、过期 snapshot、未知 action、未知 criterion、缺字段、
   伪造证据（equivalent=True 但 changes 非空 / 负对照自相矛盾）、persisted=False、
   读回哈希不一致、DRC 新增错误、结构新增错误、意图未达成、引脚脱线、网络规模变化、
   回滚策略非法 —— 全部必须 REJECT 且带原因码。

纯离线：不调用 EDA、不调用 LLM、不写任何证据文件。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from netlist_diff import load_real_netlist  # noqa: E402
from revision_spec import (  # noqa: E402
    KNOWN_ACTIONS,
    KNOWN_CRITERIA,
    REQUIRED_SPEC_FIELDS,
    build_spec,
    criteria_check,
    evidence_from_report,
    spec_gate,
)

S1_5 = ROOT / "evidence" / "mode_a_reattach" / "s1_5"
CANON = ROOT / "evidence"


def _load(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _design_refs(netlist_path: Path) -> list[str]:
    nl = load_real_netlist(netlist_path)
    return sorted({str(c.get("props", {}).get("Designator"))
                   for c in nl["components"].values()
                   if isinstance(c, dict) and c.get("props")})


def _s1_5_bundle():
    report = _load(S1_5 / "real_loop_report.json")
    neg = _load(S1_5 / "negative_control.json")
    refs = _design_refs(S1_5 / "netlist_before.json")
    spec = build_spec(report["intent"], snapshot_sha256=report["beforeHash"],
                      design_refs=refs, layout_mode="move+reattach")
    snap = {"snapshot_sha256": report["beforeHash"], "refs": refs}
    return spec, evidence_from_report(report, neg), snap


def _canon_bundle():
    report = _load(CANON / "real_loop_report.json")
    neg = _load(CANON / "negative_control.json")
    refs = _design_refs(CANON / "netlist_before.json")
    spec = build_spec(report["intent"], snapshot_sha256=report["beforeHash"],
                      design_refs=refs, layout_mode="safe-carrier", carrier_ref="MH1")
    snap = {"snapshot_sha256": report["beforeHash"], "refs": refs}
    return spec, evidence_from_report(report, neg), snap


def _failed_types(res: dict) -> dict[str, str]:
    return {r["type"]: r["reason_code"] for r in res["results"] if not r["passed"]}


# --------------------------------------------------------------------------- 正向：现有证据全绿
def test_build_spec_has_required_fields_and_is_deterministic():
    spec, _ev, _snap = _s1_5_bundle()
    for f in REQUIRED_SPEC_FIELDS:
        assert f in spec, "spec 缺字段 %s" % f
    assert spec["spec_id"].startswith("spec-") and len(spec["spec_id"]) == 17
    assert set(spec["allowed_actions"]) <= set(KNOWN_ACTIONS)
    types = [c["type"] for c in spec["pass_criteria"]]
    assert types and set(types) <= set(KNOWN_CRITERIA)
    assert spec["layout_mode"] == "move+reattach"
    # 同输入 → 同 spec_id
    again = build_spec({"scope_refs": list(spec["scope_refs"])},
                       snapshot_sha256=spec["snapshot_sha256"],
                       design_refs=sorted(set(spec["scope_refs"]) | set(spec["forbidden_refs"])),
                       layout_mode=spec["layout_mode"])
    assert again["spec_id"] == spec["spec_id"]


def test_spec_gate_passes_for_s1_5_and_canonical():
    for bundle in (_s1_5_bundle, _canon_bundle):
        spec, _ev, snap = bundle()
        gate = spec_gate(spec, snap)
        assert gate["passed"] is True, gate["reason_codes"]
        assert gate["reason_codes"] == []


def test_criteria_check_all_green_for_s1_5_evidence():
    spec, ev, _snap = _s1_5_bundle()
    res = criteria_check(spec, ev)
    assert res["passed"] is True, _failed_types(res)
    assert res["evaluated"] == len(spec["pass_criteria"]) and res["failed"] == 0


def test_criteria_check_all_green_for_canonical_safe_carrier_evidence():
    spec, ev, _snap = _canon_bundle()
    res = criteria_check(spec, ev)
    assert res["passed"] is True, _failed_types(res)
    types = {r["type"] for r in res["results"]}
    assert "carrier_not_in_scope" in types
    assert "intent_fulfilled" not in types  # safe-carrier 不声称意图达成


def test_criteria_check_phase_split():
    spec, ev, _snap = _s1_5_bundle()
    pre = criteria_check(spec, ev, phase="pre")
    post = criteria_check(spec, ev, phase="post")
    pre_types = {r["type"] for r in pre["results"]}
    post_types = {r["type"] for r in post["results"]}
    assert {"netlist_equivalent", "intent_fulfilled"} <= pre_types
    assert {"persisted", "readback_hash_equal"} <= post_types
    assert not (pre_types & post_types)
    assert pre["passed"] and post["passed"]
    assert pre["evaluated"] + post["evaluated"] == len(spec["pass_criteria"])


# --------------------------------------------------------------------------- 负向注入：spec_gate
def test_gate_rejects_stale_snapshot():
    spec, _ev, snap = _s1_5_bundle()
    bad = dict(snap, snapshot_sha256="0" * 64)
    gate = spec_gate(spec, bad)
    assert gate["passed"] is False and "SPEC_STALE" in gate["reason_codes"]


def test_gate_rejects_unknown_ref():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["scope_refs"] = list(bad["scope_refs"]) + ["GHOST1"]
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_UNKNOWN_REF" in gate["reason_codes"]


def test_gate_rejects_scope_forbidden_overlap():
    spec, _ev, snap = _s1_5_bundle()
    assert "C1" in spec["forbidden_refs"] and "C1" not in spec["scope_refs"]
    bad = copy.deepcopy(spec)
    bad["scope_refs"] = list(bad["scope_refs"]) + ["C1"]
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_FORBIDDEN_OVERLAP" in gate["reason_codes"]


def test_gate_rejects_unknown_action():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["allowed_actions"] = list(bad["allowed_actions"]) + ["delete_component"]
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_UNKNOWN_ACTION" in gate["reason_codes"]


def test_gate_rejects_empty_actions():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["allowed_actions"] = []
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_NO_ACTIONS" in gate["reason_codes"]


def test_gate_rejects_unknown_criterion():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["pass_criteria"] = list(bad["pass_criteria"]) + [
        {"id": "CX", "type": "no_such_criterion", "phase": "pre", "rule": "?"}
    ]
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_UNKNOWN_CRITERION" in gate["reason_codes"]


def test_gate_rejects_missing_field():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    del bad["rollback_policy"]
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_INVALID" in gate["reason_codes"]


def test_gate_rejects_bad_snapshot_format():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["snapshot_sha256"] = "not-a-sha256"
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_INVALID" in gate["reason_codes"]


def test_gate_rejects_bad_rollback_policy():
    spec, _ev, snap = _s1_5_bundle()
    bad = copy.deepcopy(spec)
    bad["rollback_policy"] = {"gate_fail": "WHATEVER", "criteria_fail": "ROLLBACK",
                              "no_persist": "IN-MEMORY-ONLY"}
    gate = spec_gate(bad, snap)
    assert gate["passed"] is False and "SPEC_BAD_ROLLBACK_POLICY" in gate["reason_codes"]


# --------------------------------------------------------------------------- 负向注入：criteria_check
def test_criteria_rejects_forged_equivalent_with_changes():
    """伪造证据：equivalent=True 但 changes 非空 → EVIDENCE_CONTRADICTORY。"""
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["layoutDiff"]["equivalent"] = True
    bad["layoutDiff"]["changes"] = [{"type": "added_net", "nets": ["GHOST"]}]
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["netlist_equivalent"] == "EVIDENCE_CONTRADICTORY"


def test_criteria_rejects_forged_negative_control():
    """伪造证据：负对照 status=PASS 但 diff.equivalent=True（自相矛盾）→ 拦截。"""
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["negativeControl"] = {"status": "PASS", "diff": {"equivalent": True}}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["negative_control_broken"] == "EVIDENCE_CONTRADICTORY"


def test_criteria_rejects_netlist_diff_not_equivalent():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["layoutDiff"] = {"equivalent": False, "changes": [{"type": "member_change"}]}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["netlist_equivalent"] == "CRITERION_FAILED"


def test_criteria_rejects_out_of_scope_move():
    """越权 ref：moved_ref 是 forbidden_refs 里的位号 → 拦截。"""
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["layoutDecision"]["moved_ref"] = "C1"
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    ft = _failed_types(res)
    assert ft.get("moved_ref_in_scope") == "CRITERION_FAILED"
    assert ft.get("moved_ref_not_forbidden") == "CRITERION_FAILED"


def test_criteria_rejects_intent_not_fulfilled():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["layoutDecision"]["intent_fulfilled"] = False
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["intent_fulfilled"] == "CRITERION_FAILED"


def test_criteria_rejects_pin_landing_orphan():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["pinLanding"] = {"passed": False, "orphan": [["U2", "3"]], "kept": 76}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["pin_landing_clean"] == "CRITERION_FAILED"


def test_criteria_rejects_stub_integrity_false():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["guards"]["stub"] = {"passed": False, "isolated_networks": {"I2C_SCL": {}}}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["stub_integrity"] == "CRITERION_FAILED"


def test_criteria_rejects_netlist_stats_changed():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["netlistStats"]["afterLayout"]["endpoints"] = 75
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["netlist_stats_preserved"] == "CRITERION_FAILED"


def test_criteria_rejects_not_persisted():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["diskEvidence"]["persisted"] = False
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["persisted"] == "CRITERION_FAILED"


def test_criteria_rejects_readback_hash_mismatch():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["readbackHash"] = "0" * 64
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["readback_hash_equal"] == "CRITERION_FAILED"


def test_criteria_rejects_drc_new_errors():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["drc"] = {"newErrors": [{"rule": "D001", "msg": "clearance"}]}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["drc_no_new_errors"] == "CRITERION_FAILED"


def test_criteria_rejects_structure_new_errors():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["structure"]["newErrorCount"] = 2
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["structure_no_new_errors"] == "CRITERION_FAILED"


def test_criteria_rejects_missing_evidence_section():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad.pop("drc")
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["drc_no_new_errors"] == "EVIDENCE_MISSING"


def test_criteria_rejects_revert_diff_not_equivalent():
    spec, ev, _snap = _s1_5_bundle()
    bad = copy.deepcopy(ev)
    bad["revertDiff"] = {"equivalent": False, "changes": [{"type": "member_change"}]}
    res = criteria_check(spec, bad)
    assert res["passed"] is False
    assert _failed_types(res)["revert_equivalent"] == "CRITERION_FAILED"


def test_negative_sample_count_at_least_8():
    """把上面的负样本聚合成一份清单，防止将来被删到不足 8 条。"""
    names = [n for n in globals() if n.startswith("test_gate_rejects_") or n.startswith("test_criteria_rejects_")]
    assert len(names) >= 8, names
