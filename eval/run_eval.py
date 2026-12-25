# -*- coding: utf-8 -*-
"""eval/run_eval.py — 公开层全量自检（参考解 + 内置负例），写 evidence/eval_s5/public_run.json。

- 参考解：5/5 必须 PASS、score=100；
- 内置负例：each `eval/cases/<case>/wrong/*.json` 必须被判 FAIL（否则判分器有洞，退出码 1）；
- 输出确定性：同一输入两次运行字节一致（`--check` 可复核现有 public_run.json）。

`python eval/run_eval.py`          写盘
`python eval/run_eval.py --check`  只比对、不写盘（不一致退出 1）
`python eval/run_eval.py --print`  打印到 stdout
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parent
for _p in (str(EVAL_DIR), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import common  # noqa: E402
import grader  # noqa: E402

OUT = ROOT / "evidence" / "eval_s5" / "public_run.json"
HIDDEN = ROOT / "evidence" / "eval_s5" / "hidden_commitment.json"


def build_public_run() -> dict:
    cases = []
    tot_neg = 0
    tot_block = 0
    for cid in common.CASE_IDS:
        ref = grader.grade_one(cid, common.load_reference(cid))
        negs = []
        wdir = common.CASES_DIR / cid / "wrong"
        for p in sorted(wdir.glob("*.json")):
            r = grader.grade_one(cid, common.load_json(p))
            blocked = r["passed"] is False
            negs.append({
                "name": p.stem, "blocked": blocked,
                "failed_checks": [k["name"] for k in r["checks"] if not k["passed"]],
                "reason_codes": r["reason_codes"],
            })
        n = len(negs)
        b = sum(1 for x in negs if x["blocked"])
        tot_neg += n
        tot_block += b
        cases.append({
            "case": cid,
            "reference_passed": ref["passed"] is True,
            "reference_score": ref["score"],
            "negatives_total": n,
            "negatives_blocked": b,
            "negatives": negs,
        })
    return {
        "schema": common.SCHEMA_RUN,
        "canary": common.CANARY,
        "cases": cases,
        "totals": {
            "cases": len(cases),
            "reference_passed": sum(1 for c in cases if c["reference_passed"]),
            "negatives_total": tot_neg,
            "negatives_blocked": tot_block,
        },
        "hidden_commitment_sha256": common.sha256_file(HIDDEN) if HIDDEN.is_file() else None,
        "note": ("离线公开层自检记录：参考解 5/5 PASS、内置负例全部被判 FAIL。"
                 "判分 0 LLM 裁判、0 EDA、0 网络；隐藏层（私有）不进仓库，"
                 "本文件只要记录公开层结果与 hidden_commitment 文件哈希。"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="eval 公开层自检")
    ap.add_argument("--check", action="store_true", help="只比对现有 public_run.json，不写盘")
    ap.add_argument("--print", dest="to_stdout", action="store_true", help="打印到 stdout")
    args = ap.parse_args(argv)

    doc = build_public_run()
    text = common.dumps(doc)
    ok_ref = doc["totals"]["reference_passed"] == doc["totals"]["cases"]
    ok_neg = doc["totals"]["negatives_blocked"] == doc["totals"]["negatives_total"]
    ok = ok_ref and ok_neg

    if args.to_stdout:
        sys.stdout.write(text)
        return 0 if ok else 1
    if args.check:
        existing = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        same = existing == text
        print("CHECK %s: public_run.json %s | reference %d/%d, negatives blocked %d/%d" % (
            "OK" if (same and ok) else "FAIL",
            "identical" if same else "DIFFERS",
            doc["totals"]["reference_passed"], doc["totals"]["cases"],
            doc["totals"]["negatives_blocked"], doc["totals"]["negatives_total"]))
        return 0 if (same and ok) else 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print("wrote %s | reference %d/%d, negatives blocked %d/%d" % (
        OUT.relative_to(ROOT).as_posix(), doc["totals"]["reference_passed"], doc["totals"]["cases"],
        doc["totals"]["negatives_blocked"], doc["totals"]["negatives_total"]))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
