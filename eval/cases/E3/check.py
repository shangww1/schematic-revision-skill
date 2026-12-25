# -*- coding: utf-8 -*-
"""E3 公开判分：PCB 约束门（schema + 禁几何字段 + 板况校验）与规则基线不可放宽。

候选答案 E3.json：{"case":"E3","constraints":{...}}
"""
from __future__ import annotations

import json

import common


def grade(answer: dict) -> dict:
    import pcb_constraints as pc
    import rule_baseline as rb

    snap = common.load_snapshot("E3")["files"]
    board = snap["board_summary.json"]

    constraints = answer.get("constraints") if isinstance(answer, dict) else None
    if not isinstance(constraints, dict):
        return common.summarize("E3", [common.check("constraints_is_object", False,
                                                    {"type": type(constraints).__name__},
                                                    ["ANSWER_NOT_OBJECT"])])
    checks = []

    res = pc.check_constraints(constraints, board)
    passed = res.get("passed") is True
    checks.append(common.check("constraints_passed", passed,
                               {"codes": res.get("codes"),
                                "schema_errors": len(res.get("schema_errors") or []),
                                "geometry_errors": len(res.get("geometry_errors") or []),
                                "board_errors": len(res.get("board_errors") or [])},
                               res.get("codes") or (None if passed else ["CONSTRAINTS_REJECTED"])))

    geom = pc.validate_no_geometry(constraints)
    checks.append(common.check("no_geometry_fields", geom == [], {"geometry_errors": geom},
                               None if geom == [] else ["GEOMETRY_FIELD_PRESENT"]))

    bid_ok = constraints.get("board_id") == board.get("board_id")
    checks.append(common.check("board_id_matches", bid_ok,
                               {"got": constraints.get("board_id"), "expected": board.get("board_id")},
                               None if bid_ok else ["BOARD_ID_MISMATCH"]))

    # 判分器自证（非恒真）：内置 16 条负对照必被拦，正样本必过
    nc = pc.negative_controls(board)
    nc_ok = (nc.get("allBlocked") is True
             and (nc.get("positiveControl") or {}).get("passed") is True
             and nc.get("total") == nc.get("blocked"))
    checks.append(common.check("negative_controls_self_proof", nc_ok,
                               {"total": nc.get("total"), "blocked": nc.get("blocked"),
                                "positive_passed": (nc.get("positiveControl") or {}).get("passed")},
                               None if nc_ok else ["NEGATIVE_CONTROLS_NOT_BLOCKED"]))

    # 规则基线不可放宽：文件 sha（兼容 Windows autocrlf 的 CRLF 检出）+ 逐规则快照核对。
    # 说明：rule_baseline.verify_rules_file 是字节级 sha，Windows 下 autocrlf=true 的 clone
    # 会把 LF 文本检出为 CRLF，原样调用在 clone 里会误报 mismatch；eval 层统一按 LF 归一化比较。
    bl = common.load_json(common.ROOT / "rules" / "pcb-rules.baseline.json")
    rb_detail = {}
    rb_ok = True
    for rel in ("rules/pcb-rules.hs_bga.json", "rules/pcb-rules.json"):
        entry = (bl.get("files") or {}).get(rel) or {}
        exp = str(entry.get("sha256") or "")
        raw = (common.ROOT / rel).read_bytes()
        cands = {common.sha256_bytes(raw), common.sha256_bytes(common.normalize_eol(raw))}
        sha_ok = bool(exp) and exp in cands
        entry_doc = (bl.get("rules") or {}).get(rel)
        doc_ok = None
        doc_codes = []
        if isinstance(entry_doc, dict):
            # baseline["rules"][rel] 直接是 {rule_id: 快照}，verify_rules_doc 期望 {"rules": {...}}
            res_doc = rb.verify_rules_doc(json.loads(raw.decode("utf-8")), {"rules": entry_doc})
            doc_ok = res_doc.get("passed") is True
            doc_codes = res_doc.get("reason_codes") or []
        ok_rel = sha_ok and (doc_ok is not False)
        rb_ok = rb_ok and ok_rel
        rb_detail[rel] = {"sha_match": sha_ok, "doc_passed": doc_ok, "doc_codes": doc_codes}
    checks.append(common.check("rules_baseline_match", rb_ok, rb_detail,
                               None if rb_ok else ["RULE_BASELINE_MISMATCH"]))

    return common.summarize("E3", checks)
