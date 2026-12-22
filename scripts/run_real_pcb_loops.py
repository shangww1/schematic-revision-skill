# -*- coding: utf-8 -*-
"""重跑 hs_bga 的真实 PCB 闭环证据（COMMIT 与强制 ROLLBACK）。

用法：
    export LCEDA_PRO_EXE="<path-to-lceda-pro.exe>"   # 或 --exe 参数
    python scripts/run_real_pcb_loops.py commit      # 写 evidence/hs_bga/pcb/commit/
    python scripts/run_real_pcb_loops.py rollback    # 写 evidence/hs_bga/pcb/rollback/
    python scripts/run_real_pcb_loops.py all         # 两者都跑

说明：
  - 每轮从 examples/hs_bga 复制到 .work/runs/ 下的独立工作副本（不复用被污染的工程）；
  - 客户端日志写到 .work/runs/<run>/logs/；
  - 运行后需手动把日志回填到对应证据目录（如需）并重跑
    `python scripts/rebuild_facts.py` 与 `python scripts/hs_bga_evidence_manifest.py`。
"""
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cli_bridge import CLIBridge  # noqa: E402
import pcb_orchestrator as po  # noqa: E402

PROFILE = ROOT / "rules" / "board-profile.hs_bga.json"


def resolve_exe(cli_exe):
    exe = cli_exe or os.environ.get("LCEDA_PRO_EXE")
    if not exe:
        raise SystemExit("需要 LCEDA_PRO_EXE 环境变量或 --exe 参数（lceda-pro.exe 路径）")
    return exe


def run(tag, ev_dir, force_rollback, exe):
    stamp = time.strftime("%H%M%S")
    base = ROOT / ".work" / "runs" / ("s3-%s-%s" % (tag, stamp))
    work = base / "hs_bga"
    logs = base / "logs"
    work.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "examples" / "hs_bga", work)
    out = ROOT / ev_dir
    if out.exists():
        for p in out.iterdir():
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    bridge = CLIBridge(exe, ROOT, logs)
    bridge.doctor()
    rep = po.run_pcb_route(bridge, work, None, evidence_dir=out, profile=PROFILE, force_rollback=force_rollback)
    print(tag, "verdict=", rep.get("verdict"), "logs=", logs)
    ev = rep.get("evaluations") or rep.get("evals") or {}
    print(tag, "evals=", json.dumps(ev, ensure_ascii=False)[:400])
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("which", nargs="?", default="all", choices=["commit", "rollback", "all"])
    ap.add_argument("--exe", default=None, help="lceda-pro.exe 路径（默认取 LCEDA_PRO_EXE）")
    args = ap.parse_args()
    exe = resolve_exe(args.exe)
    if args.which in ("commit", "all"):
        run("commit", "evidence/hs_bga/pcb/commit", False, exe)
    if args.which in ("rollback", "all"):
        run("rollback", "evidence/hs_bga/pcb/rollback", True, exe)
    return 0


if __name__ == "__main__":
    sys.exit(main())
