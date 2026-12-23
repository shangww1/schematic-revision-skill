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


# --------------------------------------------------------------------------- 接线：spec_gate 拒绝 → 任何写操作都不得发生
class _FakeBridge:
    """只实现到 spec_gate 为止会用到的桥接方法，并记录每一次调用。"""

    def __init__(self, netlist: dict):
        self.calls: list[tuple] = []
        self.netlist = netlist

    def doctor(self):
        return {"bridgeVersion": "fake-bridge-0"}

    def reap_stale_sessions(self, path_prefix=None):
        return []

    def open_project(self, path):
        self.calls.append(("open_project", str(path)))
        return "sid-fake"

    def invoke(self, session, js_name, *, args=None, timeout_ms=60000, log_name=None, out=None):
        self.calls.append(("invoke", js_name))
        if js_name == "export_netlist.js":
            if out is not None:
                p = Path(out)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"netlist": self.netlist}, ensure_ascii=False), encoding="utf-8")
            return {"netlist": self.netlist}
        if js_name == "drc_probe.js":
            return {"errors": [], "gate": True, "errorCount": 0, "warnCount": 0}
        raise AssertionError("unexpected invoke: %s" % js_name)

    def validate_structure(self, project_dir, out_log=None):
        self.calls.append(("validate_structure",))
        return {"errors": [], "warnings": []}

    def close_session(self, session):
        self.calls.append(("close_session", session))
        return {"ok": True}

    def session_list(self):
        return {"value": []}


_FAKE_NETLIST = {
    "components": {
        "c1": {"props": {"Designator": "U2", "Name": "MPU"},
               "pinInfoMap": {"1": {"number": "1", "name": "VCC", "net": "3V3"},
                              "2": {"number": "2", "name": "GND", "net": "GND"},
                              "3": {"number": "3", "name": "SCL", "net": "I2C_SCL"},
                              "4": {"number": "4", "name": "SDA", "net": "I2C_SDA"}}},
        "c2": {"props": {"Designator": "R1", "Name": "RES"},
               "pinInfoMap": {"1": {"number": "1", "name": "1", "net": "3V3"},
                              "2": {"number": "2", "name": "2", "net": "I2C_SDA"}}},
    }
}


def test_run_real_revision_rejects_spec_before_any_mutation(tmp_path):
    """spec_gate 不过 → SPEC_REJECTED，且不调用任何 mutate（负对照/布局都不许跑）。

    这里让"意图 scope（规则兜底按 I2C 模块给出 J2/R1/R2/U2/U3/U7）"与合成网表的
    设计位号（只有 U2/R1）不一致 → spec_gate 必然报 SPEC_UNKNOWN_REF。
    """
    import agent

    ev = tmp_path / "ev"
    proj_dir = tmp_path / "pen_mb"
    proj_dir.mkdir(parents=True)
    project_index = proj_dir / "pen_mb.eprj3"

    bridge = _FakeBridge(_FAKE_NETLIST)
    rep = agent.run_real_revision(
        bridge, project_index, "把 I2C 相关器件聚拢，其它别动",
        require_page_count=1, evidence_dir=ev,
    )

    assert rep["status"] == "SPEC_REJECTED" and rep["verdict"] == "SPEC_REJECTED"
    assert rep["reason_code"] == "SPEC_UNKNOWN_REF"
    assert "SPEC_UNKNOWN_REF" in rep["reason_codes"]
    # 关键：在 APPLY（含负对照）之前就被拦住 —— 没有任何 mutate 调用
    invoked = [c[1] for c in bridge.calls if c[0] == "invoke"]
    assert "mutate_layout.js" not in invoked
    assert "mutate_designator.js" not in invoked
    assert "export_netlist.js" in invoked  # 只做了只读导出
    assert any(c[0] == "close_session" for c in bridge.calls)
    # 证据落盘
    assert (ev / "revision_spec.json").is_file() and (ev / "spec_gate.json").is_file()
    guard = json.loads((ev / "guard_real_path.json").read_text(encoding="utf-8"))
    assert guard["status"] == "SPEC_REJECTED" and guard["reason_codes"] == ["SPEC_UNKNOWN_REF"]


# --------------------------------------------------------------------------- 接线：spec_gate 拒绝 → 任何写操作都不得发生
class _FakeBridge:
    """只实现到 spec_gate 为止会用到的桥接方法，并记录每一次调用。"""

    def __init__(self, netlist: dict):
        self.calls: list[tuple] = []
        self.netlist = netlist

    def doctor(self):
        return {"bridgeVersion": "fake-bridge-0"}

    def reap_stale_sessions(self, path_prefix=None):
        return []

    def open_project(self, path):
        self.calls.append(("open_project", str(path)))
        return "sid-fake"

    def invoke(self, session, js_name, *, args=None, timeout_ms=60000, log_name=None, out=None):
        self.calls.append(("invoke", js_name))
        if js_name == "export_netlist.js":
            if out is not None:
                p = Path(out)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"netlist": self.netlist}, ensure_ascii=False), encoding="utf-8")
            return {"netlist": self.netlist}
        if js_name == "drc_probe.js":
            return {"errors": [], "gate": True, "errorCount": 0, "warnCount": 0}
        raise AssertionError("unexpected invoke: %s" % js_name)

    def validate_structure(self, project_dir, out_log=None):
        self.calls.append(("validate_structure",))
        return {"errors": [], "warnings": []}

    def close_session(self, session):
        self.calls.append(("close_session", session))
        return {"ok": True}

    def session_list(self):
        return {"value": []}


_FAKE_NETLIST = {
    "components": {
        "c1": {"props": {"Designator": "U2", "Name": "MPU"},
               "pinInfoMap": {"1": {"number": "1", "name": "VCC", "net": "3V3"},
                              "2": {"number": "2", "name": "GND", "net": "GND"},
                              "3": {"number": "3", "name": "SCL", "net": "I2C_SCL"},
                              "4": {"number": "4", "name": "SDA", "net": "I2C_SDA"}}},
        "c2": {"props": {"Designator": "R1", "Name": "RES"},
               "pinInfoMap": {"1": {"number": "1", "name": "1", "net": "3V3"},
                              "2": {"number": "2", "name": "2", "net": "I2C_SDA"}}},
    }
}


def test_run_real_revision_rejects_spec_before_any_mutation(tmp_path):
    """spec_gate 不过 → SPEC_REJECTED，且不调用任何 mutate（负对照/布局都不许跑）。

    这里让"意图 scope（规则兜底按 I2C 模块给出 J2/R1/R2/U2/U3/U7）"与合成网表的
    设计位号（只有 U2/R1）不一致 → spec_gate 必然报 SPEC_UNKNOWN_REF。
    """
    import agent

    ev = tmp_path / "ev"
    proj_dir = tmp_path / "pen_mb"
    proj_dir.mkdir(parents=True)
    project_index = proj_dir / "pen_mb.eprj3"

    bridge = _FakeBridge(_FAKE_NETLIST)
    rep = agent.run_real_revision(
        bridge, project_index, "把 I2C 相关器件聚拢，其它别动",
        require_page_count=1, evidence_dir=ev,
    )

    assert rep["status"] == "SPEC_REJECTED" and rep["verdict"] == "SPEC_REJECTED"
    assert rep["reason_code"] == "SPEC_UNKNOWN_REF"
    assert "SPEC_UNKNOWN_REF" in rep["reason_codes"]
    # 关键：在 APPLY（含负对照）之前就被拦住 —— 没有任何 mutate 调用
    invoked = [c[1] for c in bridge.calls if c[0] == "invoke"]
    assert "mutate_layout.js" not in invoked
    assert "mutate_designator.js" not in invoked
    assert "export_netlist.js" in invoked  # 只做了只读导出
    assert any(c[0] == "close_session" for c in bridge.calls)
    # 证据落盘
    assert (ev / "revision_spec.json").is_file() and (ev / "spec_gate.json").is_file()
    guard = json.loads((ev / "guard_real_path.json").read_text(encoding="utf-8"))
    assert guard["status"] == "SPEC_REJECTED" and guard["reason_codes"] == ["SPEC_UNKNOWN_REF"]
