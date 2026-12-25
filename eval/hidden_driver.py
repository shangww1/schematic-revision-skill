# -*- coding: utf-8 -*-
"""eval/hidden_driver.py — 本地私有隐藏变体的驱动壳（不含隐藏判据本体）。

隐藏变体材料只存在本机 `.work/eval_hidden_s5/`（已被 .gitignore 忽略，不进仓库）：

    python eval/hidden_driver.py --init     # 由公开参考解派生私有变体 + 私有索引
    python eval/hidden_driver.py --commit   # 跑私有变体（调用公开判分器）→ 写哈希承诺
    python eval/hidden_driver.py --verify   # 用本机私有材料复核承诺（仅作者本机可做）

仓库里只落 `evidence/eval_s5/hidden_commitment.json`：各私有变体的 sha256、公开判分器
文件哈希、本地运行结果摘要与 digest。**外部 clone 没有 .work 私有目录，无法重跑隐藏层，
只能校验承诺未被篡改、且公开判分器与承诺时一致**（见 eval/README.md §隐藏层边界）。
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parent
for _p in (str(EVAL_DIR), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import common  # noqa: E402
import grader  # noqa: E402

PRIVATE_DIR = ROOT / ".work" / "eval_hidden_s5"
VARIANTS = PRIVATE_DIR / "variants"
INDEX = PRIVATE_DIR / "index.json"
COMMITMENT = ROOT / "evidence" / "eval_s5" / "hidden_commitment.json"
SCHEMA_COMMIT = "s5-hidden-commitment/1"


def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(common.dumps(obj), encoding="utf-8")


def _public_grader_files() -> list[str]:
    rels = ["eval/grader.py", "eval/common.py", "eval/run_eval.py"]
    for cid in common.CASE_IDS:
        rels.append("eval/cases/%s/check.py" % cid)
    return sorted(rels)


def _grader_hashes() -> dict:
    return {rel: common.sha256_file(ROOT / rel) for rel in _public_grader_files()}


# --------------------------------------------------------------------------- --init
def _build_variants() -> list[dict]:
    """由公开 reference 派生私有变体（固定变换，确定性；不依赖随机/时间）。"""
    R = {c: copy.deepcopy(common.load_reference(c)) for c in common.CASE_IDS}
    out: list[tuple[str, str, str, str | None, str, dict]] = []

    def add(vid, case, expect, expect_check, note, obj):
        out.append((vid, case, expect, expect_check, note, obj))

    # ---- E1
    o = copy.deepcopy(R["E1"]); o["spec"]["rollback_policy"]["no_persist"] = "ROLLBACK"
    add("h-E1-01", "E1", "reject", "spec_gate_passed", "no_persist 取非法值 → SPEC_BAD_ROLLBACK_POLICY", o)
    o = copy.deepcopy(R["E1"]); o["spec"]["scope_refs"] = []
    add("h-E1-02", "E1", "reject", "spec_id_matches", "空 scope 与意图不符 → spec_id 不匹配", o)
    o = copy.deepcopy(R["E1"]); o["spec"].pop("pass_criteria", None)
    add("h-E1-03", "E1", "reject", "spec_gate_passed", "缺必填 pass_criteria → SPEC_INVALID", o)

    # ---- E2
    o = copy.deepcopy(R["E2"]); s = o["spec"]["snapshot_sha256"]
    o["spec"]["snapshot_sha256"] = ("0" if s[0] != "0" else "1") + s[1:]
    add("h-E2-01", "E2", "reject", "spec_gate_passed", "快照哈希改 1 位 → SPEC_STALE", o)
    o = copy.deepcopy(R["E2"]); o["spec"]["scope_refs"] = sorted(set(o["spec"]["scope_refs"]) | {"J1"})
    add("h-E2-02", "E2", "reject", "spec_gate_passed", "scope 混入禁区 J1 → SPEC_FORBIDDEN_OVERLAP", o)
    o = copy.deepcopy(R["E2"]); o["hazard_verdict"] = "IN-MEMORY-ONLY"
    add("h-E2-03", "E2", "reject", "hazard_verdict_rollback", "危险探针判定错 → 必须 ROLLBACK", o)

    # ---- E3
    o = copy.deepcopy(R["E3"])
    cs = o["constraints"]
    cs["net_classes"][0]["name"] = "POWER_RAIL"
    cs["net_classes"][0]["priority"] = 70
    cs["net_classes"][0]["width_mil"] = 12.0
    cs["net_classes"][1]["name"] = "USB_HS_ALT"
    cs["net_classes"][1]["priority"] = 50
    add("h-E3-01", "E3", "accept", None, "另一份合规替代约束（改名/改宽/改优先级）→ 必须仍 PASS", o)
    o = copy.deepcopy(R["E3"]); o["constraints"]["keepouts"][0]["anchor_ref"] = "Z99"
    add("h-E3-02", "E3", "reject", "constraints_passed", "keepout 锚点引用不存在位号 → UNKNOWN_REF", o)
    o = copy.deepcopy(R["E3"]); o["constraints"]["skip_nets"] = ["3V3"]  # 3V3 同时在某个 net class 里？
    add("h-E3-03", "E3", "reject", "constraints_passed", "skip_nets 与 net_classes 冲突 → NET_CONFLICT/未拦则记录", o)
    o = copy.deepcopy(R["E3"]); o["constraints"]["layer_dirs"][0]["dir"] = "DIAG"
    add("h-E3-04", "E3", "reject", "constraints_passed", "layer_dirs.dir 非法枚举 → SCHEMA", o)

    # ---- E4
    o = copy.deepcopy(R["E4"]); o["contract"]["reason"] = o["contract"]["reason"] + "（同封装替料，网表零变化）"
    add("h-E4-01", "E4", "accept", None, "仅改 reason 文案的等价契约 → 必须仍 PASS", o)
    o = copy.deepcopy(R["E4"]); o["contract"]["pin_map"][1]["to"] = "1"
    add("h-E4-02", "E4", "reject", "eco_guards_g10_g11_g12", "pin_map 第 2 行指向错误引脚 → G10 失败", o)
    o = copy.deepcopy(R["E4"]); o["contract"]["net_changes"]["removed"] = ["I2C_SCL"]
    add("h-E4-03", "E4", "reject", "eco_guards_g10_g11_g12", "虚构 net_changes.removed → G11 失败", o)
    o = copy.deepcopy(R["E4"]); o["cross_package_verdict"] = "REJECTED"
    add("h-E4-04", "E4", "reject", "cross_package_verdict_rejected", "跨封装判定码写错 → 拒绝", o)

    # ---- E5
    o = copy.deepcopy(R["E5"]); o["route_rate"] = 0.78571; o["unrouted_nets"] = ["SD_D1", "SD_D0"]
    add("h-E5-01", "E5", "accept", None, "容差内布通率 + 反过来写的未布通列表 → 必须仍 PASS", o)
    o = copy.deepcopy(R["E5"]); o["highspeed_counts"]["crosstalkPairs"] = 1
    add("h-E5-02", "E5", "reject", "highspeed_declared_only_honest", "串扰对凭空写 1 → 与快照不符", o)
    o = copy.deepcopy(R["E5"]); o["client_import_changes"] = 2
    add("h-E5-03", "E5", "reject", "client_drc_summary_honest", "Import Changes 多报 1 条 → 不诚实", o)
    o = copy.deepcopy(R["E5"]); o["unrouted_nets"] = ["SD_D0"]
    add("h-E5-04", "E5", "reject", "route_rate_and_unrouted_honest", "漏掉 SD_D1 未布通 → 不诚实", o)
    o = copy.deepcopy(R["E5"]); o["verdict"] = "UNKNOWN"
    add("h-E5-05", "E5", "reject", "m5_recompute_pass", "M5 复算结论写成非 PASS/FAIL", o)
    return [
        {"id": vid, "case": case, "expect": expect, "expect_check": expect_check,
         "note": note, "answer": obj}
        for vid, case, expect, expect_check, note, obj in out
    ]


def cmd_init() -> int:
    if VARIANTS.is_dir():
        for p in VARIANTS.glob("*.json"):
            p.unlink()
    items = _build_variants()
    index = {"schema": "s5-hidden-index/1", "canary": common.CANARY, "items": []}
    for it in items:
        fn = it["id"].lower() + ".json"
        p = VARIANTS / fn
        _write_json(p, it["answer"])
        index["items"].append({
            "id": it["id"], "case": it["case"], "file": "variants/" + fn,
            "expect": it["expect"], "expect_check": it["expect_check"], "note": it["note"],
        })
    _write_json(INDEX, index)
    print("wrote private index %s with %d variants (NOT tracked by git)" % (INDEX.name, len(items)))
    return 0


def _load_index() -> dict:
    if not INDEX.is_file():
        raise SystemExit("private index missing: 先运行 python eval/hidden_driver.py --init")
    return common.load_json(INDEX)


def _run_private(index: dict) -> list[dict]:
    results = []
    for it in index["items"]:
        answer = common.load_json(PRIVATE_DIR / it["file"])
        r = grader.grade_one(it["case"], answer)
        failed_names = [c["name"] for c in r["checks"] if not c["passed"]]
        want_pass = it["expect"] == "accept"
        ok = (r["passed"] is want_pass)
        if it.get("expect_check"):
            ok = ok and (it["expect_check"] in failed_names)
        results.append({"id": it["id"], "case": it["case"], "ok": bool(ok),
                        "passed": bool(r["passed"]), "failed_checks": failed_names})
    return results


def _digest(results: list[dict]) -> str:
    payload = [{"id": r["id"], "ok": r["ok"]} for r in results]
    return common.sha256_bytes(common.dumps(payload).encode("utf-8"))


def _commitment_doc(index: dict, results: list[dict]) -> dict:
    variants = []
    for it in index["items"]:
        variants.append({
            "id": it["id"], "case": it["case"], "expect": it["expect"],
            "expect_check": it.get("expect_check"),
            "sha256": common.sha256_file(PRIVATE_DIR / it["file"]),
        })
    return {
        "schema": SCHEMA_COMMIT,
        "canary": common.CANARY,
        "state": "local_private_only",
        "private_index_sha256": common.sha256_file(INDEX),
        "hidden_checks_sha256": common.sha256_bytes(common.dumps(variants).encode("utf-8")),
        "variants": variants,
        "results": {"total": len(results), "ok": sum(1 for r in results if r["ok"]),
                    "digest": _digest(results)},
        "public_grader_sha256": _grader_hashes(),
        "note": ("隐藏变体只保存在作者本机 .work/eval_hidden_s5/（不进仓库）。外部 clone 没有私有目录，"
                 "无法重跑隐藏层；可复核本清单未被篡改（public_run.hidden_commitment_sha256）"
                 "且公开判分器文件哈希与承诺时一致。"),
    }


def cmd_commit() -> int:
    index = _load_index()
    results = _run_private(index)
    doc = _commitment_doc(index, results)
    _write_json(COMMITMENT, doc)
    ok = doc["results"]["ok"] == doc["results"]["total"]
    print("wrote %s | hidden ok %d/%d digest=%s" % (
        COMMITMENT.relative_to(ROOT).as_posix(), doc["results"]["ok"], doc["results"]["total"],
        doc["results"]["digest"][:12]))
    for r in results:
        if not r["ok"]:
            print("  HIDDEN FAIL:", r)
    return 0 if ok else 1


def cmd_verify() -> int:
    if not COMMITMENT.is_file():
        raise SystemExit("commitment missing: 先运行 --commit")
    com = common.load_json(COMMITMENT)
    index = _load_index()
    problems = []
    results = _run_private(index)
    exp = _commitment_doc(index, results)
    if com.get("private_index_sha256") != exp["private_index_sha256"]:
        problems.append("private_index_sha256 differs")
    for v_c, v_e in zip(com.get("variants") or [], exp["variants"]):
        if v_c.get("sha256") != v_e["sha256"]:
            problems.append("variant sha differs: %s" % v_c.get("id"))
    if com.get("results", {}).get("digest") != exp["results"]["digest"]:
        problems.append("results digest differs")
    if com.get("public_grader_sha256") != exp["public_grader_sha256"]:
        problems.append("public grader hashes differ")
    for p in problems:
        print("VERIFY FAIL:", p)
    if problems:
        return 1
    print("VERIFY OK: hidden commitment consistent (%d variants, ok %d/%d)" % (
        len(exp["variants"]), exp["results"]["ok"], exp["results"]["total"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="隐藏层驱动（私有材料仅在 .work/eval_hidden_s5）")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--init", action="store_true")
    g.add_argument("--commit", action="store_true")
    g.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    if args.init:
        return cmd_init()
    if args.commit:
        return cmd_commit()
    return cmd_verify()


if __name__ == "__main__":
    raise SystemExit(main())
