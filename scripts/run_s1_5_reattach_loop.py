# -*- coding: utf-8 -*-
"""S1.5：move+reattach 模式的完整真实闭环（硬门 2）。

在独立干净工作副本上跑 run_real_revision(layout_mode="move+reattach")：
真实 CLI 导出 before → LLM 意图编译 → 负对照(U7→U7_PROBE) → 回退 → 移动 U2
并重连 8 脚 → 落盘 → 读回 → DRC/结构相对基线 → COMMIT/ROLLBACK。

用法（路径只经环境变量注入；key 用 scripts/load_models_env.py 注入子进程）：
    export LCEDA_PRO_EXE="<lceda-pro.exe>"
    export EPRJ3_PRISTINE_DIR="<repo>/examples/pen_mb"
    python scripts/load_models_env.py --provider deepseek -- \
        python scripts/run_s1_5_reattach_loop.py

输出：evidence/mode_a_reattach/s1_5/（real_loop_report.json、网表、layout_decision.json 等）
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from agent import run_real_revision  # noqa: E402
from cli_bridge import CLIBridge  # noqa: E402
from project_paths import cli_exe, pristine_dir, project_index  # noqa: E402

INTENT = "把 I2C 相关器件聚拢，其它别动"
OUT = ROOT / "evidence" / "mode_a_reattach" / "s1_5"
ANALYSIS = ROOT / "evidence" / "mode_a_reattach" / "s1_1" / "analysis.json"


def main() -> int:
    exe = cli_exe()
    pristine = pristine_dir()
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = ROOT / ".work" / "runs" / ("s1-5-" + stamp)
    work = base / "pen_mb"
    logs = base / "logs"
    work.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copytree(pristine, work)
    project = project_index(work)

    bridge = CLIBridge(str(exe), ROOT, logs)
    rep = run_real_revision(
        bridge,
        project,
        INTENT,
        require_page_count=1,
        layout_mode="move+reattach",
        reattach_analysis=ANALYSIS,
        pristine_dir=pristine,
        evidence_dir=OUT,
        llm_evidence_path=OUT / "llm_call.json",
    )
    (OUT / "run_info.json").write_text(
        json.dumps(
            {
                "work": work.relative_to(ROOT).as_posix(),
                "logs": logs.relative_to(ROOT).as_posix(),
                "intentText": INTENT,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    ld = rep.get("layoutDecision") or {}
    print("status:", rep.get("status"), "verdict:", rep.get("verdict"), "intentSource:", rep.get("intentSource"))
    print("netlistStats:", json.dumps(rep.get("netlistStats"), ensure_ascii=False))
    print("layoutDiff.equivalent:", (rep.get("layoutDiff") or {}).get("equivalent"))
    print("moved_ref:", ld.get("moved_ref"), "before/after:", ld.get("before"), ld.get("after"))
    print("intent_fulfilled:", ld.get("intent_fulfilled"))
    pl = rep.get("pinLanding") or {}
    print("pin_landing: passed=", pl.get("passed"), "orphan=", pl.get("orphan"), "kept=", pl.get("kept"))
    print("persisted:", (rep.get("diskEvidence") or {}).get("persisted"))
    print("hash before/readback:", rep.get("beforeHash"), rep.get("readbackHash"))
    print("report:", OUT / "real_loop_report.json")
    return 0 if rep.get("verdict") == "COMMIT" else 1


if __name__ == "__main__":
    sys.exit(main())
