# -*- coding: utf-8 -*-
"""规格门（spec gate）与验收判据（criteria check）——阶段 2。

把「用户意图 → 允许的改动 → 验收判据」写成机器可检契约：

- `build_spec(intent, snapshot_sha256=..., design_refs=..., layout_mode=...)`
  把意图编译结果落成 spec（7 个必需字段：spec_id / snapshot_sha256 / scope_refs /
  allowed_actions / forbidden_refs / pass_criteria / rollback_policy）；
- `spec_gate(spec, snapshot)`：纯函数。规格不过门 → 不允许任何写操作（原因码见下）；
- `criteria_check(spec, evidence, phase=None)`：纯函数。逐条判据核对证据，严格判定
  （`is True`）并做证据自洽校验（防伪造）。

原因码：
- spec_gate：SPEC_INVALID / SPEC_STALE / SPEC_UNKNOWN_REF / SPEC_FORBIDDEN_OVERLAP /
  SPEC_NO_ACTIONS / SPEC_UNKNOWN_ACTION / SPEC_UNKNOWN_CRITERION / SPEC_BAD_ROLLBACK_POLICY
- criteria_check：CRITERION_FAILED / EVIDENCE_MISSING / EVIDENCE_CONTRADICTORY

设计约定（不夸大）：
- `snapshot_sha256` 取网表规范化哈希 `beforeHash`（`netlist_diff.canonical_hash`），
  不另造快照哈希；
- `forbidden_refs` = 设计位号全集 − `scope_refs`（scope 之外一律不许动）；
- 判据 `phase`：`pre`（APPLY 后、保存前可判）/ `post`（保存与读回之后才可判）。
  `criteria_check(..., phase=None)` 评全部；给 `phase` 只评该阶段的判据。
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

SPEC_SCHEMA = "revision-spec/1"

_HEX64 = re.compile(r"^[0-9a-f]{64}$")

REQUIRED_SPEC_FIELDS = (
    "spec_id",
    "snapshot_sha256",
    "scope_refs",
    "allowed_actions",
    "forbidden_refs",
    "pass_criteria",
    "rollback_policy",
)

# 允许的写动作（阶段 3 的 action-registry 必须与此对齐）
KNOWN_ACTIONS: dict[str, str] = {
    "mutate_layout": "移动元件（scripts/mutate_layout.js，含可选 reattach 重连）",
    "mutate_designator_probe": "负对照探针：临时改位号证明 diff≠0，随后回退（不得留痕）",
}

# 判据类型 → 语义（criteria_check 逐条按此判定）
KNOWN_CRITERIA: dict[str, str] = {
    "netlist_equivalent": "整张网表成员级 diff=0（layoutDiff.equivalent is True 且 changes 为空）",
    "netlist_stats_preserved": "before/afterLayout/readback 三组 nets 与 endpoints 全等且 >0",
    "negative_control_broken": "负对照 status=PASS 且 diff.equivalent is False（diff 非循环论证）",
    "revert_equivalent": "负对照回退后 revertDiff.equivalent is True",
    "moved_ref_in_scope": "layoutDecision.moved_ref ∈ scope_refs 且位移≠0",
    "moved_ref_not_forbidden": "layoutDecision.moved_ref ∉ forbidden_refs",
    "carrier_not_in_scope": "safe-carrier 载波不在 scope_refs 内（未改 scope 内有引脚元件）",
    "intent_fulfilled": "layoutDecision.intent_fulfilled is True（scope 元件真的被搬动）",
    "pin_landing_clean": "pinLanding.passed is True 且 orphan == []",
    "stub_integrity": "guards.stub.passed is True（无端点丢失）",
    "persisted": "diskEvidence.persisted is True（落盘已与母本有差异）",
    "readback_hash_equal": "beforeHash == readbackHash（均非空 64 位 hex）",
    "drc_no_new_errors": "drc.newErrors == []（相对基线无新增 DRC 错误）",
    "structure_no_new_errors": "structure.newErrorCount == 0（相对基线无新增结构错误）",
}

ROLLBACK_POLICY_CHOICES: dict[str, set[str]] = {
    "gate_fail": {"SPEC_REJECTED"},
    "criteria_fail": {"ROLLBACK"},
    "no_persist": {"IN-MEMORY-ONLY"},
}


def _canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _criteria_for(layout_mode: str) -> list[dict[str, Any]]:
    """按 layout_mode 产出判据清单（id 顺序固定，便于证据比对）。

    pre 阶段（APPLY 后、保存前可判）：网表等价 / 负对照 / 回退 / 移动目标合法性 / stub 完整；
    post 阶段（保存与读回后）：三组网表规模保持 / 落盘 / 读回哈希 / DRC 无新增 / 结构无新增。
    """
    pre: list[str] = [
        "netlist_equivalent",
        "negative_control_broken",
        "revert_equivalent",
        "moved_ref_not_forbidden",
        "stub_integrity",
    ]
    if layout_mode == "move+reattach":
        pre += ["moved_ref_in_scope", "intent_fulfilled", "pin_landing_clean"]
    else:
        pre += ["carrier_not_in_scope"]
    post: list[str] = [
        "netlist_stats_preserved",
        "persisted",
        "readback_hash_equal",
        "drc_no_new_errors",
        "structure_no_new_errors",
    ]
    out: list[dict[str, Any]] = []
    for i, t in enumerate(pre + post, start=1):
        out.append({
            "id": "C%d" % i,
            "type": t,
            "phase": "pre" if t in pre else "post",
            "rule": KNOWN_CRITERIA[t],
        })
    return out


def build_spec(
    intent: dict[str, Any],
    *,
    snapshot_sha256: str,
    design_refs: list[str] | tuple[str, ...] | set[str],
    layout_mode: str = "move+reattach",
    carrier_ref: str | None = None,
) -> dict[str, Any]:
    """由意图编译结果生成 revision spec（确定性：同输入 → 同 spec_id）。

    `carrier_ref` 仅在 `layout_mode="safe-carrier"` 时使用（如 MH1）：该 0 引脚图元
    是本模式的合法载体，不计入 forbidden_refs（scope 之外其余位号仍然禁止改动）。
    """
    if layout_mode not in ("safe-carrier", "move+reattach"):
        raise ValueError("unknown layout_mode: %r" % layout_mode)
    if layout_mode == "safe-carrier" and not carrier_ref:
        raise ValueError("safe-carrier spec requires carrier_ref (e.g. 'MH1')")
    scope = sorted({str(x) for x in (intent.get("scope_refs") or [])})
    refs = sorted({str(x) for x in (design_refs or [])})
    reserved = {str(carrier_ref)} if layout_mode == "safe-carrier" else set()
    forbidden = sorted(set(refs) - set(scope) - reserved)
    allowed = ["mutate_layout", "mutate_designator_probe"]
    criteria = _criteria_for(layout_mode)
    rollback_policy = {"gate_fail": "SPEC_REJECTED", "criteria_fail": "ROLLBACK",
                       "no_persist": "IN-MEMORY-ONLY"}
    core = {
        "schema": SPEC_SCHEMA,
        "snapshot_sha256": str(snapshot_sha256),
        "scope_refs": scope,
        "allowed_actions": allowed,
        "forbidden_refs": forbidden,
        "pass_criteria": criteria,
        "rollback_policy": rollback_policy,
        "layout_mode": layout_mode,
        "carrier_ref": str(carrier_ref) if layout_mode == "safe-carrier" else None,
    }
    spec_id = "spec-" + hashlib.sha256(_canonical(core).encode("utf-8")).hexdigest()[:12]
    spec = {"spec_id": spec_id}
    spec.update(core)
    return spec


# --------------------------------------------------------------------------- spec_gate
def spec_gate(spec: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    """规格门：不过门 → 拒绝（不调用任何写操作）。

    snapshot: {"snapshot_sha256": "<64 hex>", "refs": [设计位号...]}
    """
    checks: list[dict[str, Any]] = []
    codes: list[str] = []

    def add(name: str, ok: bool, code: str | None = None, detail: Any = None) -> None:
        if ok:
            checks.append({"name": name, "passed": True, "reason_code": None, "detail": detail})
            return
        checks.append({"name": name, "passed": False, "reason_code": code, "detail": detail})
        if code and code not in codes:
            codes.append(code)

    if not isinstance(spec, dict):
        return {
            "passed": False,
            "reason_codes": ["SPEC_INVALID"],
            "checks": [{"name": "spec_is_object", "passed": False,
                        "reason_code": "SPEC_INVALID", "detail": type(spec).__name__}],
        }

    missing = [f for f in REQUIRED_SPEC_FIELDS if f not in spec]
    add("required_fields", not missing, "SPEC_INVALID", {"missing": missing} if missing else None)

    scope = spec.get("scope_refs")
    scope_ok = isinstance(scope, list) and all(isinstance(x, str) and x for x in scope)
    add("scope_refs_is_string_list", scope_ok, "SPEC_INVALID",
        None if scope_ok else {"type": type(scope).__name__})

    forbidden = spec.get("forbidden_refs")
    forbidden_ok = isinstance(forbidden, list) and all(isinstance(x, str) for x in forbidden)
    add("forbidden_refs_is_string_list", forbidden_ok, "SPEC_INVALID",
        None if forbidden_ok else {"type": type(forbidden).__name__})

    spec_hash = str(spec.get("snapshot_sha256") or "")
    add("snapshot_sha256_format", bool(_HEX64.match(spec_hash)), "SPEC_INVALID",
        {"snapshot_sha256": spec_hash[:16]})

    snap_hash = str((snapshot or {}).get("snapshot_sha256") or "")
    add("snapshot_fresh", bool(spec_hash) and spec_hash == snap_hash, "SPEC_STALE",
        {"spec": spec_hash[:16], "snapshot": snap_hash[:16]})

    refs_raw = (snapshot or {}).get("refs")
    refs = {str(x) for x in refs_raw} if isinstance(refs_raw, (list, tuple, set)) else None
    if refs is None:
        add("snapshot_refs_provided", False, "SPEC_INVALID", "snapshot.refs 缺失")
    elif scope_ok:
        unknown = sorted(set(scope) - refs)
        add("scope_refs_known", not unknown, "SPEC_UNKNOWN_REF",
            {"unknown": unknown} if unknown else None)
    else:
        add("scope_refs_known", False, "SPEC_INVALID", "scope_refs 非字符串列表")

    if scope_ok and forbidden_ok:
        overlap = sorted(set(scope) & set(forbidden))
        add("scope_forbidden_disjoint", not overlap, "SPEC_FORBIDDEN_OVERLAP",
            {"overlap": overlap} if overlap else None)
    else:
        add("scope_forbidden_disjoint", False, "SPEC_INVALID", None)

    actions = spec.get("allowed_actions")
    if not isinstance(actions, list) or not actions:
        add("allowed_actions_non_empty", False, "SPEC_NO_ACTIONS",
            {"type": type(actions).__name__})
    else:
        add("allowed_actions_non_empty", True)
        unknown_actions = sorted(set(str(a) for a in actions) - set(KNOWN_ACTIONS))
        add("allowed_actions_known", not unknown_actions, "SPEC_UNKNOWN_ACTION",
            {"unknown": unknown_actions} if unknown_actions else None)

    criteria = spec.get("pass_criteria")
    if not isinstance(criteria, list) or not criteria:
        add("pass_criteria_non_empty", False, "SPEC_UNKNOWN_CRITERION",
            {"type": type(criteria).__name__})
    else:
        add("pass_criteria_non_empty", True)
        unknown_types: list[str] = []
        bad_items: list[int] = []
        for i, c in enumerate(criteria):
            if not isinstance(c, dict) or not c.get("type"):
                bad_items.append(i)
                continue
            if str(c.get("type")) not in KNOWN_CRITERIA:
                unknown_types.append(str(c.get("type")))
        add("pass_criteria_known", not unknown_types and not bad_items,
            "SPEC_UNKNOWN_CRITERION",
            {"unknown": unknown_types, "bad_indexes": bad_items}
            if (unknown_types or bad_items) else None)

    rp = spec.get("rollback_policy")
    rp_ok = isinstance(rp, dict) and all(
        key in rp and rp.get(key) in choices for key, choices in ROLLBACK_POLICY_CHOICES.items()
    )
    add("rollback_policy_valid", rp_ok, "SPEC_BAD_ROLLBACK_POLICY",
        None if rp_ok else {"rollback_policy": rp})

    return {"passed": not codes, "reason_codes": codes, "checks": checks}


# --------------------------------------------------------------------------- criteria_check
def _d(val: Any) -> bool | None:
    """严格布尔：只有 `is True` 才算 True；缺省/其他类型返回 None。"""
    if val is True:
        return True
    if val is False:
        return False
    return None


def _moved_ref(ld: dict[str, Any]) -> str:
    return str(ld.get("moved_ref") or ld.get("layout_ref") or "")


def _displacement(ld: dict[str, Any]) -> tuple[float, float]:
    dx, dy = ld.get("dx"), ld.get("dy")
    if dx is None and isinstance(ld.get("before"), dict) and isinstance(ld.get("after"), dict):
        dx = (ld["after"].get("x") or 0) - (ld["before"].get("x") or 0)
        dy = (ld["after"].get("y") or 0) - (ld["before"].get("y") or 0)
    try:
        return float(dx or 0), float(dy or 0)
    except (TypeError, ValueError):
        return 0.0, 0.0


def _eval_criterion(ctype: str, spec: dict[str, Any], ev: dict[str, Any]) -> tuple[bool, str | None, Any]:
    """单条判据判定 → (passed, reason_code, detail)。"""

    def missing(what: str) -> tuple[bool, str, Any]:
        return False, "EVIDENCE_MISSING", {"missing": what}

    def failed(detail: Any) -> tuple[bool, str, Any]:
        return False, "CRITERION_FAILED", detail

    def contradiction(detail: Any) -> tuple[bool, str, Any]:
        return False, "EVIDENCE_CONTRADICTORY", detail

    if ctype == "netlist_equivalent":
        ld = ev.get("layoutDiff")
        if not isinstance(ld, dict) or "equivalent" not in ld:
            return missing("layoutDiff")
        eq = _d(ld.get("equivalent"))
        if eq is True and (ld.get("changes") or []) != []:
            return contradiction({"equivalent": True, "changes": ld.get("changes")})
        if eq is not True:
            return failed({"equivalent": ld.get("equivalent")})
        return True, None, {"equivalent": True}

    if ctype == "netlist_stats_preserved":
        ns = ev.get("netlistStats")
        if not isinstance(ns, dict):
            return missing("netlistStats")
        blocks = [ns.get(k) for k in ("before", "afterLayout", "readback")]
        if not all(isinstance(b, dict) for b in blocks):
            return missing("netlistStats.before/afterLayout/readback")
        vals = []
        for b in blocks:
            try:
                vals.append((int(b.get("nets") or 0), int(b.get("endpoints") or 0)))
            except (TypeError, ValueError):
                return failed({"block": b})
        if vals[0][0] <= 0 or vals[0][1] <= 0:
            return failed({"before": vals[0]})
        if not (vals[0] == vals[1] == vals[2]):
            return failed({"before": vals[0], "afterLayout": vals[1], "readback": vals[2]})
        return True, None, {"nets": vals[0][0], "endpoints": vals[0][1]}

    if ctype == "negative_control_broken":
        nc = ev.get("negativeControl")
        if not isinstance(nc, dict):
            return missing("negativeControl")
        status = nc.get("status")
        diff = nc.get("diff") if isinstance(nc.get("diff"), dict) else {}
        eq = _d(diff.get("equivalent"))
        if status == "PASS" and eq is True:
            return contradiction({"status": status, "diff.equivalent": True})
        if status == "PASS" and eq is False:
            return True, None, {"status": status}
        return failed({"status": status, "diff.equivalent": diff.get("equivalent")})

    if ctype == "revert_equivalent":
        rd = ev.get("revertDiff")
        if not isinstance(rd, dict) or "equivalent" not in rd:
            return missing("revertDiff")
        if _d(rd.get("equivalent")) is True:
            return True, None, {"equivalent": True}
        return failed({"equivalent": rd.get("equivalent")})

    if ctype == "moved_ref_in_scope":
        ld = ev.get("layoutDecision")
        if not isinstance(ld, dict) or not _moved_ref(ld):
            return missing("layoutDecision")
        moved = _moved_ref(ld)
        dx, dy = _displacement(ld)
        scope = set(spec.get("scope_refs") or [])
        if moved in scope and (dx or dy):
            return True, None, {"moved_ref": moved, "dx": dx, "dy": dy}
        return failed({"moved_ref": moved, "in_scope": moved in scope, "dx": dx, "dy": dy})

    if ctype == "moved_ref_not_forbidden":
        ld = ev.get("layoutDecision")
        if not isinstance(ld, dict) or not _moved_ref(ld):
            return missing("layoutDecision")
        moved = _moved_ref(ld)
        forbidden = set(spec.get("forbidden_refs") or [])
        if moved not in forbidden:
            return True, None, {"moved_ref": moved}
        return failed({"moved_ref": moved, "forbidden": True})

    if ctype == "carrier_not_in_scope":
        ld = ev.get("layoutDecision")
        if not isinstance(ld, dict) or not _moved_ref(ld):
            return missing("layoutDecision")
        moved = _moved_ref(ld)
        scope = set(spec.get("scope_refs") or [])
        carrier = str(spec.get("carrier_ref") or "")
        if moved and moved not in scope and (not carrier or moved == carrier):
            return True, None, {"moved_ref": moved, "carrier_ref": carrier or None}
        return failed({"moved_ref": moved, "in_scope": moved in scope,
                       "carrier_ref": carrier or None})

    if ctype == "intent_fulfilled":
        ld = ev.get("layoutDecision")
        if not isinstance(ld, dict) or "intent_fulfilled" not in ld:
            return missing("layoutDecision.intent_fulfilled")
        if ld.get("intent_fulfilled") is True:
            return True, None, {"intent_fulfilled": True}
        return failed({"intent_fulfilled": ld.get("intent_fulfilled")})

    if ctype == "pin_landing_clean":
        pl = ev.get("pinLanding")
        if not isinstance(pl, dict):
            return missing("pinLanding")
        if pl.get("passed") is True and pl.get("orphan") == []:
            return True, None, {"kept": pl.get("kept")}
        return failed({"passed": pl.get("passed"), "orphan": pl.get("orphan")})

    if ctype == "stub_integrity":
        g = ev.get("guards")
        st = g.get("stub") if isinstance(g, dict) else None
        if not isinstance(st, dict) or "passed" not in st:
            return missing("guards.stub")
        if st.get("passed") is True:
            return True, None, {"passed": True}
        return failed({"passed": st.get("passed")})

    if ctype == "persisted":
        de = ev.get("diskEvidence")
        if not isinstance(de, dict) or "persisted" not in de:
            return missing("diskEvidence")
        if de.get("persisted") is True:
            return True, None, {"persisted": True}
        return failed({"persisted": de.get("persisted")})

    if ctype == "readback_hash_equal":
        bh, rh = ev.get("beforeHash"), ev.get("readbackHash")
        if not isinstance(bh, str) or not _HEX64.match(bh):
            return missing("beforeHash(64 hex)")
        if not isinstance(rh, str) or not _HEX64.match(rh):
            return missing("readbackHash(64 hex)")
        if bh == rh:
            return True, None, {"hash": bh[:12]}
        return failed({"beforeHash": bh[:12], "readbackHash": rh[:12]})

    if ctype == "drc_no_new_errors":
        drc = ev.get("drc")
        if not isinstance(drc, dict) or "newErrors" not in drc:
            return missing("drc.newErrors")
        if drc.get("newErrors") == []:
            return True, None, {"newErrors": []}
        return failed({"newErrors": drc.get("newErrors")})

    if ctype == "structure_no_new_errors":
        st = ev.get("structure")
        if not isinstance(st, dict) or "newErrorCount" not in st:
            return missing("structure.newErrorCount")
        if st.get("newErrorCount") == 0:
            return True, None, {"newErrorCount": 0}
        return failed({"newErrorCount": st.get("newErrorCount")})

    return False, "SPEC_UNKNOWN_CRITERION", {"type": ctype}


def criteria_check(
    spec: dict[str, Any],
    evidence: dict[str, Any],
    *,
    phase: str | None = None,
) -> dict[str, Any]:
    """逐条判据核对证据（严格判定 + 证据自洽）。

    - phase=None 评全部判据；phase="pre"/"post" 只评该 phase（缺省 phase 视为 "pre"）。
    - 返回 {passed, phase, evaluated, results:[{id, type, phase, passed, reason_code, detail}]}。
    """
    criteria = list(spec.get("pass_criteria") or [])
    results: list[dict[str, Any]] = []
    for c in criteria:
        if not isinstance(c, dict):
            results.append({"id": None, "type": None, "phase": None, "passed": False,
                            "reason_code": "SPEC_UNKNOWN_CRITERION", "detail": "bad criterion item"})
            continue
        cphase = str(c.get("phase") or "pre")
        if phase is not None and cphase != phase:
            continue
        ctype = str(c.get("type") or "")
        if ctype not in KNOWN_CRITERIA:
            results.append({"id": c.get("id"), "type": ctype, "phase": cphase,
                            "passed": False, "reason_code": "SPEC_UNKNOWN_CRITERION",
                            "detail": {"type": ctype}})
            continue
        passed, code, detail = _eval_criterion(ctype, spec, evidence if isinstance(evidence, dict) else {})
        results.append({
            "id": c.get("id"),
            "type": ctype,
            "phase": cphase,
            "passed": bool(passed),
            "reason_code": code,
            "detail": detail,
        })
    failed = [r for r in results if not r["passed"]]
    return {
        "passed": not failed,
        "phase": phase,
        "evaluated": len(results),
        "failed": len(failed),
        "reason_codes": sorted({r["reason_code"] for r in failed if r.get("reason_code")}),
        "results": results,
    }


def evidence_from_report(report: dict[str, Any], negative_control: dict[str, Any] | None = None) -> dict[str, Any]:
    """把 real_loop_report.json（+ 同目录 negative_control.json）转成 criteria_check 的扁平 evidence。

    `negative_control` 显式给出时优先；否则取 `report["negativeControl"]`（若存在）。
    """
    r = report if isinstance(report, dict) else {}
    neg = negative_control if negative_control is not None else r.get("negativeControl")
    return {
        "layoutDiff": r.get("layoutDiff"),
        "netlistStats": r.get("netlistStats"),
        "revertDiff": r.get("revertDiff"),
        "layoutDecision": r.get("layoutDecision"),
        "pinLanding": r.get("pinLanding"),
        "guards": r.get("guards"),
        "diskEvidence": r.get("diskEvidence"),
        "beforeHash": r.get("beforeHash"),
        "readbackHash": r.get("readbackHash"),
        "drc": r.get("drc"),
        "structure": r.get("structure"),
        "negativeControl": neg,
        "status": r.get("status"),
        "verdict": r.get("verdict"),
        "intentSource": r.get("intentSource"),
    }
