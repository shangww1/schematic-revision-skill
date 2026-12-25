# -*- coding: utf-8 -*-
"""E4 公开判分：Mode B ECO 三重护栏（G10–G12）+ 跨封装替料拒料判定。

候选答案 E4.json：{"case":"E4","contract":{...},"cross_package_verdict":"REPLACE_REJECTED"}
"""
from __future__ import annotations

import copy

import common


def grade(answer: dict) -> dict:
    import eco_compiler
    import eco_guards
    import netlist_diff as nd

    snap = common.load_snapshot("E4")["files"]
    before = nd.build_net_map(common.netlist_of(snap["netlist_before.json"]))
    after = nd.build_net_map(common.netlist_of(snap["netlist_after.json"]))
    probe = snap["cross_package_probe.json"]

    contract = answer.get("contract") if isinstance(answer, dict) else None
    if not isinstance(contract, dict):
        return common.summarize("E4", [common.check("contract_is_object", False,
                                                    {"type": type(contract).__name__},
                                                    ["ANSWER_NOT_OBJECT"])])
    checks = []

    errors = eco_compiler.validate_eco_contract(copy.deepcopy(contract))
    schema_ok = errors == []
    checks.append(common.check("contract_schema_valid", schema_ok,
                               {"errors": errors[:8], "error_count": len(errors)},
                               None if schema_ok else ["ECO_CONTRACT_INVALID"]))

    rep = eco_guards.evaluate_eco(copy.deepcopy(contract), before, after)
    g10 = bool((rep.get("G10") or {}).get("passed"))
    g11 = bool((rep.get("G11") or {}).get("passed"))
    g12 = bool((rep.get("G12") or {}).get("passed"))
    verdict = rep.get("verdict")
    eco_ok = g10 and g11 and g12 and verdict == "COMMIT"
    codes = []
    if not g10:
        codes.append("G10_PIN_FAILED")
    if not g11:
        codes.append("G11_DIFF_FAILED")
    if not g12:
        codes.append("G12_BOM_FAILED")
    if g10 and g11 and g12 and verdict != "COMMIT":
        codes.append("ECO_VERDICT_NOT_COMMIT")
    checks.append(common.check("eco_guards_g10_g11_g12", eco_ok,
                               {"G10": g10, "G11": g11, "G12": g12, "verdict": verdict},
                               codes or None))

    # 护栏负对照必须拦住（错配 pin_map.net 后 G10 失败 → ROLLBACK）
    nc = eco_guards.negative_control(copy.deepcopy(contract), before, after)
    nc_ok = nc.get("blocked") is True
    checks.append(common.check("guard_negative_control_blocked", nc_ok,
                               {"blocked": nc.get("blocked"), "verdict": nc.get("verdict")},
                               None if nc_ok else ["GUARD_NEGATIVE_CONTROL_NOT_BLOCKED"]))

    expected_pkg = ((probe.get("error") or {}).get("code"))
    pkg = answer.get("cross_package_verdict") if isinstance(answer, dict) else None
    pkg_ok = (pkg == expected_pkg == "REPLACE_REJECTED" and probe.get("ok") is False)
    checks.append(common.check("cross_package_verdict_rejected", pkg_ok,
                               {"answer": pkg, "expected": expected_pkg, "probe_ok": probe.get("ok")},
                               None if pkg_ok else ["CROSS_PACKAGE_VERDICT_WRONG"]))

    return common.summarize("E4", checks)
