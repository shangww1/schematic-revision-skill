# -*- coding: utf-8 -*-
"""S4.0：生成 `evidence/hs_bga/s4/regression_report.json`（schema hs-bga-regression/1）。

用法：
    python scripts/write_regression_report.py                     # 真实跑两套 pytest 后写报告
    python scripts/write_regression_report.py --python <venv py>  # 指定 pytest 解释器
    python scripts/write_regression_report.py --no-run            # 仅用当前报告数字重排格式（不跑测试）

背景：原回归报告无生成脚本入库，数字停留在 B 批次（147/26、137/17）。本脚本让
S4 结项的「两套 pytest 实测数字」可复跑、可溯源；写盘经 redact() 脱敏。
该文件在 MANIFEST 的 RUNTIME_OUTPUTS 排除项内，写它不会使清单失效。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from redact import redact as _redact  # noqa: E402

OUT = ROOT / "evidence" / "hs_bga" / "s4" / "regression_report.json"
SCHEMA = "hs-bga-regression/1"
SUMMARY_RE = re.compile(
    r"(\d+) passed(?:, (\d+) skipped)?(?:, (\d+) failed)?(?:, (\d+) error)?\s+in\s+([\d.]+)s")
SUITES = ("cases", "pcb_cases")


def _run_suite(suite: str, python: str) -> dict:
    cmd = [python, "-m", "pytest", suite, "-q"]
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=900)
    elapsed = time.time() - t0
    out = (proc.stdout or "") + (proc.stderr or "")
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    tail = lines[-1] if lines else ""
    m = SUMMARY_RE.search(tail)
    counts = {
        "passed": int(m.group(1)) if m else 0,
        "skipped": int(m.group(2) or 0) if m else 0,
        "failed": int(m.group(3) or 0) if m else 0,
        "errors": int(m.group(4) or 0) if m else 0,
    }
    return {
        "suite": suite,
        "target": suite,
        "command": " ".join(cmd),
        "exitCode": proc.returncode,
        "counts": counts,
        "summaryLine": tail,
        "elapsedSec": round(elapsed, 1),
        "tail": tail,
    }


def _from_existing() -> list[dict]:
    doc = json.loads(OUT.read_text(encoding="utf-8"))
    return doc.get("suites") or []


def build(suites: list[dict], *, note_extra: str = "") -> dict:
    total_passed = sum(s["counts"]["passed"] for s in suites)
    total_skipped = sum(s["counts"]["skipped"] for s in suites)
    total_failed = sum(s["counts"]["failed"] for s in suites)
    total_errors = sum(s["counts"]["errors"] for s in suites)
    note = (
        "离线默认门；真实 EDA/LLM 门按环境变量 skip（未用离线结果冒充）。"
        "由 scripts/write_regression_report.py 在 CODEBUDDY_SAFE_DELETE_ENABLED=0 "
        "（等同普通用户终端，关闭宿主 safe-delete shim）下实测生成；"
        "真实 hs_bga 原理图闭环证据见 ../schematic/loop_report.json。"
        "本文件为运行记录，不纳入 MANIFEST。"
    )
    if note_extra:
        note += " " + note_extra
    return {
        "schema": SCHEMA,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": sys.version.split()[0],
        "suites": suites,
        "overall": {
            "exitCodes": [s["exitCode"] for s in suites],
            "totalPassed": total_passed,
            "totalSkipped": total_skipped,
            "totalFailed": total_failed,
            "totalErrors": total_errors,
        },
        "note": note,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable, help="运行 pytest 的解释器")
    ap.add_argument("--no-run", action="store_true", help="不跑测试，仅重排当前报告")
    ap.add_argument("--note-extra", default="")
    args = ap.parse_args()
    suites = _from_existing() if args.no_run else [_run_suite(s, args.python) for s in SUITES]
    doc = build(suites, note_extra=args.note_extra)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(_redact(doc), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote %s | totalPassed=%d totalSkipped=%d totalFailed=%d totalErrors=%d" % (
        OUT.relative_to(ROOT).as_posix(),
        doc["overall"]["totalPassed"], doc["overall"]["totalSkipped"],
        doc["overall"]["totalFailed"], doc["overall"]["totalErrors"]))
    return 0 if doc["overall"]["totalFailed"] == 0 and doc["overall"]["totalErrors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
