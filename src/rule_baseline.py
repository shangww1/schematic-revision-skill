# -*- coding: utf-8 -*-
"""规则基线（阶段 2）：规则文件哈希 + 阈值快照 + 禁用类别登记。

目的：让"改阈值过关 / 关规则假装通过"不可能悄悄发生——
- `rules/pcb-rules.baseline.json` 记录每个规则文件的 sha256 与 hs_bga 规则的
  阈值/开关快照（R1–R5）；
- 加载处 `verify_rules_file()` 校验：已登记文件哈希不等 → `RULE_BASELINE_MISMATCH`
  （调用方拒绝运行）；未登记文件（如测试用临时规则）→ `unregistered`，允许跑但
  报告必须标 `unregistered`，不得作为验收证据；
- `verify_rules_doc()` 逐规则核对：规则被禁用 → `RULE_DISABLED`；阈值/级别/列表规模
  变化 → `RULE_BASELINE_MISMATCH`；
- `check_disabled_categories()`：禁用类别必须在 `allowed_disabled_categories` 白名单
  内（当前为空：一个都不许关），否则 `RULE_CATEGORY_DISABLED`。

用法：
    python src/rule_baseline.py --write-baseline     # 生成/刷新 rules/pcb-rules.baseline.json
    python src/rule_baseline.py --verify             # 校验当前规则文件与基线一致
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = ROOT / "rules" / "pcb-rules.baseline.json"
BASELINE_SCHEMA = "pcb-rules-baseline/1"

# 纳入哈希基线的规则文件（相对仓库根，posix 分隔）
BASELINE_FILES = (
    "rules/pcb-rules.hs_bga.json",
    "rules/pcb-rules.ina199.json",
    "rules/pcb-rules.json",
    "rules/jlc-dfm-standards.json",
    "rules/board-profile.hs_bga.json",
)
# 需要逐规则阈值快照的文件
RULES_SNAPSHOT_FILES = ("rules/pcb-rules.hs_bga.json",)

DRC_CODES = ("D001", "D002", "D003", "D004", "D005", "D006")


class RuleBaselineError(RuntimeError):
    """规则基线缺失/不可解析。`code` 为原因码（RULE_BASELINE_MISSING / RULE_BASELINE_INVALID）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(path: Path) -> str | None:
    """仓库内相对路径（posix）；仓库外返回 None（视为未登记）。"""
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return None
    except OSError:
        return None


def _rule_snapshot(rule: dict[str, Any]) -> dict[str, Any]:
    """单条规则的快照：enabled / level / 数值阈值 / 列表规模（防悄悄改阈值或删条目）。"""
    return {
        "enabled": bool(rule.get("enabled", True)),
        "level": rule.get("level"),
        "thresholds": {
            k: v for k, v in rule.items()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        },
        "listSizes": {
            k: len(v) for k, v in rule.items() if isinstance(v, list)
        },
    }


def load_baseline(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_BASELINE
    if not p.is_file():
        raise RuleBaselineError("RULE_BASELINE_MISSING", "基线文件不存在: %s" % p)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise RuleBaselineError("RULE_BASELINE_INVALID", "基线不可解析: %s" % exc) from exc
    if not isinstance(doc, dict) or doc.get("schema") != BASELINE_SCHEMA:
        raise RuleBaselineError("RULE_BASELINE_INVALID", "schema 不是 %s" % BASELINE_SCHEMA)
    if not isinstance(doc.get("files"), dict) or not doc["files"]:
        raise RuleBaselineError("RULE_BASELINE_INVALID", "files 为空")
    return doc


def verify_rules_file(
    rules_path: str | Path,
    *,
    baseline: dict[str, Any] | None = None,
    baseline_path: str | Path | None = None,
) -> dict[str, Any]:
    """校验单个规则文件是否与基线一致。

    返回 {status: match|mismatch|unregistered|error, reason_code, sha256, path, expectedSha256}。
    - match：已登记且 sha256 相等；
    - mismatch：已登记但被改过（reason_code=RULE_BASELINE_MISMATCH）→ 调用方应拒绝运行；
    - unregistered：文件不在基线 files（如测试用 tmp 规则）→ 允许跑但须如实标注；
    - error：基线缺失/不可解析（RULE_BASELINE_MISSING / RULE_BASELINE_INVALID）。
    """
    p = Path(rules_path)
    sha = _sha256_file(p) if p.is_file() else None
    rel = _rel(p)
    if baseline is None:
        try:
            baseline = load_baseline(baseline_path)
        except RuleBaselineError as exc:
            return {"status": "error", "reason_code": exc.code, "sha256": sha,
                    "path": rel, "expectedSha256": None, "message": str(exc)}
    files = baseline.get("files") or {}
    entry = files.get(rel) if rel is not None else None
    if not isinstance(entry, dict) or not entry.get("sha256"):
        return {
            "status": "unregistered",
            "reason_code": None,
            "sha256": sha,
            "path": rel,
            "expectedSha256": None,
            "note": "未登记规则文件（不在 rules/pcb-rules.baseline.json）——允许运行，但不得作为验收证据",
        }
    expected = str(entry["sha256"])
    if sha == expected:
        return {"status": "match", "reason_code": None, "sha256": sha,
                "path": rel, "expectedSha256": expected}
    return {
        "status": "mismatch",
        "reason_code": "RULE_BASELINE_MISMATCH",
        "sha256": sha,
        "path": rel,
        "expectedSha256": expected,
        "note": "规则文件与基线哈希不一致：阈值/规则被改动，拒绝运行",
    }


def verify_rules_doc(
    rules_doc: dict[str, Any],
    baseline_entry: dict[str, Any],
) -> dict[str, Any]:
    """逐规则核对规则文档与基线快照（enabled / level / thresholds / listSizes）。"""
    checks: list[dict[str, Any]] = []
    codes: list[str] = []

    def add(name: str, ok: bool, code: str | None = None, detail: Any = None) -> None:
        checks.append({"name": name, "passed": bool(ok),
                       "reason_code": None if ok else code, "detail": detail})
        if not ok and code and code not in codes:
            codes.append(code)

    doc_rules = (rules_doc or {}).get("rules") if isinstance(rules_doc, dict) else None
    exp_rules = (baseline_entry or {}).get("rules") if isinstance(baseline_entry, dict) else None
    if not isinstance(doc_rules, dict) or not isinstance(exp_rules, dict):
        return {"passed": False, "reason_codes": ["RULE_BASELINE_INVALID"],
                "checks": [{"name": "shape", "passed": False,
                            "reason_code": "RULE_BASELINE_INVALID", "detail": None}]}

    for rid in sorted(exp_rules):
        exp = exp_rules[rid] if isinstance(exp_rules[rid], dict) else {}
        got = doc_rules.get(rid)
        if not isinstance(got, dict):
            add("%s_present" % rid, False, "RULE_BASELINE_MISMATCH",
                {"rule": rid, "missing": True})
            continue
        if exp.get("enabled") and got.get("enabled") is False:
            add("%s_enabled" % rid, False, "RULE_DISABLED",
                {"rule": rid, "baselineEnabled": True, "docEnabled": False})
        if got.get("level") != exp.get("level"):
            add("%s_level" % rid, False, "RULE_BASELINE_MISMATCH",
                {"rule": rid, "expected": exp.get("level"), "actual": got.get("level")})
        snap = _rule_snapshot(got)
        if snap["thresholds"] != (exp.get("thresholds") or {}):
            add("%s_thresholds" % rid, False, "RULE_BASELINE_MISMATCH",
                {"rule": rid, "expected": exp.get("thresholds"), "actual": snap["thresholds"]})
        if snap["listSizes"] != (exp.get("listSizes") or {}):
            add("%s_listSizes" % rid, False, "RULE_BASELINE_MISMATCH",
                {"rule": rid, "expected": exp.get("listSizes"), "actual": snap["listSizes"]})

    unknown = sorted(set(doc_rules) - set(exp_rules))
    add("no_unexpected_rules", not unknown, "RULE_BASELINE_MISMATCH",
        {"unexpected": unknown} if unknown else None)

    return {"passed": not codes, "reason_codes": codes, "checks": checks}


def check_disabled_categories(
    disabled: Iterable[str] | None,
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """禁用类别必须在基线白名单内（当前白名单为空：一个都不许关）。"""
    dis = sorted({str(x) for x in (disabled or [])})
    allowed: list[str] = []
    if isinstance(baseline, dict):
        allowed = sorted({str(x) for x in (baseline.get("allowed_disabled_categories") or [])})
    not_allowed = sorted(set(dis) - set(allowed))
    if not_allowed:
        return {"passed": False, "reason_code": "RULE_CATEGORY_DISABLED",
                "disabled": dis, "allowed": allowed, "notAllowed": not_allowed}
    return {"passed": True, "reason_code": None, "disabled": dis, "allowed": allowed,
            "notAllowed": []}


def _drc_meta(drc_docs: Iterable[Any] | None) -> tuple[str | None, list[str]]:
    """从 drc before/after 文档（完整 arc 或 summary）取 mode 与 skipped 列表。"""
    modes: list[str] = []
    skipped: set[str] = set()
    for doc in (drc_docs or []):
        if not isinstance(doc, dict):
            continue
        inner = doc.get("drc") if isinstance(doc.get("drc"), dict) else doc
        if inner.get("mode"):
            modes.append(str(inner.get("mode")))
        sk = inner.get("skipped")
        if isinstance(sk, list):
            skipped.update(str(x) for x in sk)
    return (modes[0] if modes else None), sorted(skipped)


def derive_disabled_categories(
    drc_docs: Iterable[Any] | None = None,
    rules_doc: dict[str, Any] | None = None,
) -> list[str]:
    """本 run 被禁用的类别 = DRC skipped 的 code ∪ 规则文件里 enabled=false 的规则 id。"""
    _, skipped = _drc_meta(drc_docs)
    out = set(skipped)
    for rid, spec in ((rules_doc or {}).get("rules") or {}).items():
        if isinstance(spec, dict) and spec.get("enabled") is False:
            out.add(str(rid))
    return sorted(out)


def build_constraint_gate(
    rules_doc: dict[str, Any] | None,
    *,
    review_doc: dict[str, Any] | None = None,
    highspeed_summary: dict[str, Any] | None = None,
    drc_docs: Iterable[Any] | None = None,
    rule_set_sha256: str | None = None,
    computed_by: str = "pcb_orchestrator.run_pcb_route",
    pending_stage4_rerun: bool = False,
) -> dict[str, Any]:
    """生成统一的 constraint_gate 块（P5/P6/P10 报告与离线回填共用同一实现）。"""
    r_doc = (rules_doc or {}).get("rules") or {}
    rv_rules = ((review_doc or {}).get("rules") or {}) if isinstance(review_doc, dict) else {}

    out_rules: list[dict[str, Any]] = []
    enforced_ids: list[str] = []
    declared_ids: list[str] = []
    for rid in sorted(r_doc):
        spec = r_doc[rid] if isinstance(r_doc[rid], dict) else {}
        rv = rv_rules.get(rid) if isinstance(rv_rules.get(rid), dict) else None
        entry: dict[str, Any] = {"id": rid, "name": spec.get("name"), "level": spec.get("level")}
        if spec.get("enabled") is False:
            entry["enforced"] = False
            entry["reason"] = "规则在规则文件中被禁用（enabled=false）"
        elif rv is None:
            entry["enforced"] = "declared_only"
            entry["reason"] = "no review entry（review 文档未含该规则）"
        elif rv.get("status") in ("pass", "fail"):
            entry["enforced"] = True
            entry["reviewStatus"] = rv.get("status")
            if "violations_count" in rv:
                entry["violations"] = rv.get("violations_count")
            pairs = spec.get("pairs")
            if isinstance(pairs, list):
                entry["checked"] = len(pairs)
        else:
            entry["enforced"] = "declared_only"
            entry["reviewStatus"] = rv.get("status")
            entry["reason"] = rv.get("reason") or ("review status=%r" % (rv.get("status"),))
        out_rules.append(entry)
        if entry["enforced"] is True:
            enforced_ids.append(rid)
        elif entry["enforced"] == "declared_only":
            declared_ids.append(rid)

    hs: dict[str, Any] = {
        "enforced": "declared_only",
        "reason": "无铺铜：阻抗/差分/等长/参考平面/串扰仅为声明（见 s2/summary.json 的 scope）",
    }
    if isinstance(highspeed_summary, dict):
        if isinstance(highspeed_summary.get("counts"), dict):
            hs["counts"] = dict(highspeed_summary["counts"])
        sc = highspeed_summary.get("scope")
        if isinstance(sc, dict) and sc.get("declaredOnlyScope"):
            hs["declaredOnlyScope"] = sc["declaredOnlyScope"]

    mode, skipped = _drc_meta(drc_docs)
    drc_block: dict[str, Any] = {
        "codes": list(DRC_CODES),
        "enabled": [c for c in DRC_CODES if c not in skipped],
        "disabled": list(skipped),
    }
    if mode:
        drc_block["mode"] = mode

    return {
        "schema": "constraint-gate/1",
        "ruleSetSha256": rule_set_sha256,
        "rules": out_rules,
        "highspeed": hs,
        "drc": drc_block,
        "summary": {"enforced": enforced_ids, "declaredOnly": declared_ids + ["highspeed"]},
        "computedBy": computed_by,
        "pendingStage4Rerun": bool(pending_stage4_rerun),
    }


def build_baseline_doc(
    files: Iterable[str] | None = None,
    rules_snapshot_files: Iterable[str] | None = None,
) -> dict[str, Any]:
    """从当前磁盘上的规则文件生成基线文档（仅用于 `--write-baseline` 与测试）。"""
    out_files: dict[str, Any] = {}
    for rel in (files or BASELINE_FILES):
        p = ROOT / rel
        if p.is_file():
            out_files[rel] = {"sha256": _sha256_file(p), "size": p.stat().st_size}
    out_rules: dict[str, Any] = {}
    for rel in (rules_snapshot_files or RULES_SNAPSHOT_FILES):
        p = ROOT / rel
        if not p.is_file():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        out_rules[rel] = {
            rid: _rule_snapshot(r) for rid, r in (doc.get("rules") or {}).items()
            if isinstance(r, dict)
        }
    return {
        "schema": BASELINE_SCHEMA,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "note": (
            "规则与阈值不可悄悄放宽：已登记规则文件字节变化或阈值调整会在加载处被拒"
            "（RULE_BASELINE_MISMATCH）；不允许禁用任何 DRC 类别（allowed_disabled_categories 为空）。"
            "改动规则文件后须重新生成本基线；基线自身由 cases/test_rule_baseline.py 守卫。"
        ),
        "files": out_files,
        "rules": out_rules,
        "allowed_disabled_categories": [],
        "allowed_disabled_rules": [],
    }


def write_baseline(path: str | Path | None = None) -> Path:
    p = Path(path) if path else DEFAULT_BASELINE
    p.write_text(json.dumps(build_baseline_doc(), ensure_ascii=False, indent=2) + "\n",
                 encoding="utf-8")
    return p


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--write-baseline" in args:
        out = write_baseline()
        print("wrote %s" % out.relative_to(ROOT).as_posix())
        return 0
    if "--verify" in args or not args:
        try:
            baseline = load_baseline()
        except RuleBaselineError as exc:
            print("FAIL %s" % exc)
            return 1
        bad = 0
        for rel in baseline.get("files", {}):
            r = verify_rules_file(ROOT / rel, baseline=baseline)
            print("%s: %s" % (rel, r["status"]))
            if r["status"] != "match":
                bad += 1
        for rel, entry in (baseline.get("rules") or {}).items():
            p = ROOT / rel
            if p.is_file():
                res = verify_rules_doc(json.loads(p.read_text(encoding="utf-8")), {"rules": entry})
                print("%s rules: %s %s" % (rel, "PASS" if res["passed"] else "FAIL",
                                           res["reason_codes"]))
                if not res["passed"]:
                    bad += 1
        return 0 if bad == 0 else 1
    print("usage: python src/rule_baseline.py [--write-baseline | --verify]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
