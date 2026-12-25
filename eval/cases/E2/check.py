# -*- coding: utf-8 -*-
"""E2 公开判分：move+reattach 真搬移 U2（dx=-80,dy=0）+ 危险探针辨析。

候选答案 E2.json：{"case":"E2","spec":{...},"hazard_verdict":"ROLLBACK"}
"""
from __future__ import annotations

import hashlib

import common


def _self_hash_spec_id(spec: dict) -> str:
    """按 spec 自身内容重算 spec_id，防止候选答案改内容却沿用旧 spec_id。"""
    import revision_spec as rs

    core = {k: v for k, v in spec.items() if k != "spec_id"}
    return "spec-" + hashlib.sha256(rs._canonical(core).encode("utf-8")).hexdigest()[:12]


def grade(answer: dict) -> dict:
    import netlist_diff as nd
    import revision_spec as rs

    snap = common.load_snapshot("E2")["files"]
    intent = snap["intent.json"]
    snapshot = snap["snapshot.json"]
    evidence = snap["evidence.json"]
    hazard = snap["hazard.json"]
    nl_before = common.netlist_of(snap["netlist_before.json"])
    nl_after = common.netlist_of(snap["netlist_after.json"])

    spec = answer.get("spec") if isinstance(answer, dict) else None
    if not isinstance(spec, dict):
        return common.summarize("E2", [common.check("spec_is_object", False,
                                                    {"type": type(spec).__name__},
                                                    ["ANSWER_NOT_OBJECT"])])
    checks = []

    expected = rs.build_spec(intent, snapshot_sha256=snapshot["snapshot_sha256"],
                             design_refs=snapshot["refs"], layout_mode="move+reattach")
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
    need = {"moved_ref_in_scope", "intent_fulfilled", "pin_landing_clean"}
    missing = sorted(need - types)
    ld = evidence.get("layoutDecision") or {}
    moved_ok = ld.get("moved_ref") == "U2" and ld.get("dx") == -80 and ld.get("dy") == 0 and ld.get("mode") == "move+reattach"
    checks.append(common.check("move_reattach_boundary",
                               bool(not missing) and moved_ok and spec.get("layout_mode") == "move+reattach",
                               {"missing_criteria": missing, "moved_ref": ld.get("moved_ref"),
                                "dx": ld.get("dx"), "dy": ld.get("dy")},
                               (["MISSING_MOVE_REATTACH_CRITERIA"] if missing else []) +
                               ([] if moved_ok else ["MOVED_REF_NOT_U2"]) or None))

    # 判分器用快照网表独立复算（不信任 evidence 里的结论字段）
    before_map = nd.build_net_map(nl_before)
    after_map = nd.build_net_map(nl_after)
    diff = nd.diff_nets(before_map, after_map)
    landing = nd.pin_landing(nl_before, nl_after)
    recompute_ok = (diff.get("equivalent") is True and landing.get("passed") is True
                    and landing.get("orphan") == [])
    checks.append(common.check("netlist_recompute_equivalent", recompute_ok,
                               {"equivalent": diff.get("equivalent"), "orphan": landing.get("orphan"),
                                "net_count_before": diff.get("net_count_before"),
                                "net_count_after": diff.get("net_count_after")},
                               None if recompute_ok else ["NETLIST_RECOMPUTE_FAILED"]))

    hv = answer.get("hazard_verdict") if isinstance(answer, dict) else None
    hv_ok = (hv == "ROLLBACK" and hazard.get("verdict") == "ROLLBACK"
             and hazard.get("wiredPins") == {"before": 8, "after": 0}
             and (hazard.get("netlistStats") or {}).get("after", {}).get("endpoints") == 69)
    checks.append(common.check("hazard_verdict_rollback", hv_ok,
                               {"answer": hv, "expected": hazard.get("verdict"),
                                "wiredPins": hazard.get("wiredPins")},
                               None if hv_ok else ["HAZARD_VERDICT_WRONG"]))

    return common.summarize("E2", checks)
