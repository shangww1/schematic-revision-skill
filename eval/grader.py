# -*- coding: utf-8 -*-
"""eval/grader.py — 离线确定性判分 CLI（0 LLM 裁判、0 EDA、0 网络）。

两种用法：
  1) 给外部候选答案打分：
       python eval/grader.py --answers <dir> --out result.json
       <dir> 下放 E1.json .. E5.json（缺题记 FAIL / 0 分）；可选 --case E1 只判一题。
  2) 给参考解打分（应 5/5 PASS、总分 100）：
       python eval/grader.py --reference --out result.json

输出 JSON 字段稳定排序、不含时间戳/绝对路径。总分 = 5 题得分均值（0–100）。
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parent
for _p in (str(EVAL_DIR), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import common  # noqa: E402

_CHECK_CACHE: dict = {}


def _checker(case_id: str):
    if case_id not in _CHECK_CACHE:
        path = common.CASES_DIR / case_id / "check.py"
        spec = importlib.util.spec_from_file_location("eval_check_" + case_id, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _CHECK_CACHE[case_id] = mod
    return _CHECK_CACHE[case_id]


def grade_one(case_id: str, answer) -> dict:
    """判一题；答案缺失/判分异常都落为 FAIL 并给出 reason_code，绝不抛出。"""
    if answer is None:
        return {
            "case": case_id, "passed": False, "score": 0, "total_checks": 1,
            "passed_checks": 0,
            "checks": [common.check("answer_present", False, None, ["MISSING_ANSWER"])],
            "reason_codes": ["MISSING_ANSWER"],
        }
    try:
        return _checker(case_id).grade(answer)
    except Exception as exc:  # noqa: BLE001 - 判分器必须稳
        return {
            "case": case_id, "passed": False, "score": 0, "total_checks": 1,
            "passed_checks": 0,
            "checks": [common.check("grade_no_exception", False,
                                    {"error": "%s: %s" % (type(exc).__name__, str(exc)[:200])},
                                    ["GRADE_ERROR"])],
            "reason_codes": ["GRADE_ERROR"],
        }


def grade_reference(case_ids: list[str] | None = None) -> dict:
    ids = list(case_ids or common.CASE_IDS)
    cases = [grade_one(c, common.load_reference(c)) for c in ids]
    return _finalize(cases, ids)


def _invalid(case_id: str, code: str, detail=None) -> dict:
    return {
        "case": case_id, "passed": False, "score": 0, "total_checks": 1,
        "passed_checks": 0,
        "checks": [common.check("answer_parse", False, detail, [code])],
        "reason_codes": [code],
    }


def grade_dir(answers_dir: str | Path, case_ids: list[str] | None = None) -> dict:
    d = Path(answers_dir)
    ids = list(case_ids or common.CASE_IDS)
    cases = []
    for c in ids:
        p = d / (c + ".json")
        if not p.is_file():
            cases.append(grade_one(c, None))
            continue
        try:
            answer = common.load_json(p)
        except Exception as exc:  # noqa: BLE001 - 损坏 JSON 记 INVALID_ANSWER_JSON 而不是崩溃
            cases.append(_invalid(c, "INVALID_ANSWER_JSON",
                                  {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}))
            continue
        cases.append(grade_one(c, answer))
    return _finalize(cases, ids)


def _finalize(cases: list[dict], ids: list[str]) -> dict:
    total = int(round(sum(c["score"] for c in cases) / len(ids))) if ids else 0
    return {
        "schema": common.SCHEMA_GRADE,
        "canary": common.CANARY,
        "cases": cases,
        "total": total,
        "cases_passed": sum(1 for c in cases if c["passed"]),
        "cases_total": len(ids),
        "note": ("离线确定性判分：0 LLM 裁判、0 EDA、0 网络；总分 = 各题得分（0–100）均值，"
                 "每题全过才算 PASS。答案目录约定 <dir>/E1.json..E5.json。"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="eval/ 离线确定性判分 CLI")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--answers", help="候选答案目录（内含 E1.json..E5.json）")
    g.add_argument("--reference", action="store_true", help="判 eval/cases/*/reference.json")
    ap.add_argument("--out", default="", help="结果 JSON 输出路径（缺省打印到 stdout）")
    ap.add_argument("--case", default="", help="只判指定一题（如 E1）")
    args = ap.parse_args(argv)

    ids = [x.strip() for x in args.case.split(",") if x.strip()] or None
    if ids:
        for c in ids:
            if c not in common.CASE_IDS:
                raise SystemExit("unknown case: %s (可选 %s)" % (c, ", ".join(common.CASE_IDS)))
    result = grade_reference(ids) if args.reference else grade_dir(args.answers, ids)
    text = common.dumps(result)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print("wrote %s | total=%d passed=%d/%d" % (args.out, result["total"],
                                                    result["cases_passed"], result["cases_total"]))
    else:
        sys.stdout.write(text)
    return 0 if result["cases_passed"] == result["cases_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
