# -*- coding: utf-8 -*-
"""E1 公开判分：safe-carrier 规格契约（MH1 0 引脚载体）与判据边界。

候选答案 E1.json：{"case":"E1","spec":{...}}（spec 由 build_spec 依 intent+快照确定性生成）。
"""
from __future__ import annotations

import hashlib

import common


def _self_hash_spec_id(spec: dict) -> str:
    """按 spec 自身内容重算 spec_id（与 revision_spec.build_spec 的算法一致），
    防止候选答案改内容却沿用旧 spec_id。"""
    import revision_spec as rs

    core = {k: v for k, v in spec.items() if k != "spec_id"}
    return "spec-" + hashlib.sha256(rs._canonical(core).encode("utf-8")).hexdigest()[:12]


def grade(answer: dict) -> dict:
    import revision_spec as rs

    snap = common.load_snapshot("E1")["files"]
    intent = snap["intent.json"]
    snapshot = snap["snapshot.json"]
    evidence = snap["evidence.json"]

    spec = answer.get("spec") if isinstance(answer, dict) else None
    if not isinstance(spec, dict):
        return common.summarize("E1", [common.check("spec_is_object", False,
                                                    {"type": type(spec).__name__},
                                                    ["ANSWER_NOT_OBJECT"])])

    checks = []

    expected = rs.build_spec(
        intent, snapshot_sha256=snapshot["snapshot_sha256"], design_refs=snapshot["refs"],
        layout_mode="safe-carrier", carrier_ref="MH1")
    self_id = _self_hash_spec_id(spec)
    sid_ok = spec.get("spec_id") == expected["spec_id"] == self_id
    checks.append(common.check("spec_id_matches", sid_ok,
                               {"got": spec.get("spec_id"), "expected": expected["spec_id"],
                                "self_hash": self_id},
                               None if sid_ok else ["SPEC_ID_MISMATCH"]))

    gate = rs.spec_gate(spec, snapshot)
    checks.append(common.check("spec_gate_passed", gate.get("passed") is True,
                               {"reason_codes": gate.get("reason_codes")},
                               gate.get("reason_codes") or (None if gate.get("passed") else ["SPEC_REJECTED"])))

    res = rs.criteria_check(spec, evidence)
    checks.append(common.check("criteria_all_passed", res.get("passed") is True,
                               {"evaluated": res.get("evaluated"), "failed": res.get("failed")},
                               res.get("reason_codes") or (None if res.get("passed") else ["CRITERIA_FAILED"])))

    types = {r.get("type") for r in (res.get("results") or [])}
    mode_ok = spec.get("layout_mode") == "safe-carrier" and spec.get("carrier_ref") == "MH1"
    boundary = mode_ok and "carrier_not_in_scope" in types and "intent_fulfilled" not in types
    bcodes = []
    if not mode_ok:
        bcodes.append("LAYOUT_MODE_NOT_SAFE_CARRIER")
    if "carrier_not_in_scope" not in types:
        bcodes.append("MISSING_CARRIER_CRITERION")
    if "intent_fulfilled" in types:
        bcodes.append("SAFE_CARRIER_CLAIMS_INTENT_FULFILLED")
    checks.append(common.check("safe_carrier_boundary", boundary,
                               {"layout_mode": spec.get("layout_mode"),
                                "carrier_ref": spec.get("carrier_ref"),
                                "criteria_types": sorted(str(t) for t in types)},
                               bcodes or None))

    return common.summarize("E1", checks)
