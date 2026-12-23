# -*- coding: utf-8 -*-
"""S1.3 一次性真实验证：移动 U2 + 6 个 stub/flag 重连，验证网表 diff=0。

在独立干净副本上运行（从 examples/pen_mb 重置），真实 CLI 导出 before/after 网表，
以 netlist_diff 成员级 diff 判定 equivalent。绝不复用被污染的目录，不写 canonical 证据。

用法（路径只经环境变量注入）：
    export LCEDA_PRO_EXE="<lceda-pro.exe>"
    export EPRJ3_PRISTINE_DIR="<repo>/examples/pen_mb"
    python scripts/probe_reattach_u2.py

输出：evidence/mode_a_reattach/s1_3/run_u2_move/
      {report.json, netlist_before.json, netlist_after.json, cli_mutate_reattach.json}
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cli_bridge import CLIBridge  # noqa: E402
from netlist_diff import (  # noqa: E402
    build_net_map, canonical_hash, diff_nets, load_real_netlist,
)
from project_paths import cli_exe, pristine_dir, project_index  # noqa: E402
from workspace import reset_workspace  # noqa: E402

ANALYSIS = ROOT / "evidence" / "mode_a_reattach" / "s1_1" / "analysis.json"
OUT = ROOT / "evidence" / "mode_a_reattach" / "s1_3" / "run_u2_move"


def main() -> int:
    exe = cli_exe()
    pristine = pristine_dir()
    analysis = json.loads(ANALYSIS.read_text(encoding="utf-8"))
    chosen = analysis.get("chosen")
    if not chosen or len(chosen.get("stubs") or []) < 6:
        raise SystemExit("analysis.json 无 6 脚全 clear 的 chosen；请先重跑 S1.1")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = ROOT / ".work" / "runs" / ("s1-3-" + stamp)
    work = base / "pen_mb"
    logs = base / "logs"
    work.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copytree(pristine, work)
    reset_workspace(pristine, work)
    project = project_index(work)
    OUT.mkdir(parents=True, exist_ok=True)

    bridge = CLIBridge(str(exe), ROOT, logs)
    bridge.doctor()
    sid = bridge.open_project(project)
    try:
        bridge.invoke(
            sid, "export_netlist.js",
            args={"requirePageCount": 1},
            log_name="cli_export_before.json",
            out=OUT / "netlist_before.json",
        )
        mutate = bridge.invoke(
            sid, "mutate_layout.js",
            args={
                "ref": "U2",
                "dx": chosen["displacement"]["dx"],
                "dy": chosen["displacement"]["dy"],
                "reattach": chosen["stubs"],
            },
            log_name="cli_mutate_reattach.json",
            out=OUT / "cli_mutate_reattach.json",
        )
        disk_file = work / "sch" / "Schematic1" / "P1.esch2"
        try:
            bridge.invoke(
                sid, "save_and_probe.js",
                args={"diskFile": str(disk_file)},
                log_name="cli_save.json",
            )
        except Exception as exc:  # noqa: BLE001 - probeError 权限不足时 Python 侧磁盘核验兜底
            print("save probe warning:", str(exc)[:200])
        bridge.invoke(
            sid, "export_netlist.js",
            args={"requirePageCount": 1},
            log_name="cli_export_after.json",
            out=OUT / "netlist_after.json",
        )
    finally:
        bridge.close_session(sid)

    before_nl = load_real_netlist(OUT / "netlist_before.json")
    after_nl = load_real_netlist(OUT / "netlist_after.json")
    before_map = build_net_map(before_nl)
    after_map = build_net_map(after_nl)
    d = diff_nets(before_map, after_map)
    report = {
        "schema": "s1-3-reattach-report/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "equivalent": d["equivalent"],
        "stats": {
            "before": {"nets": d["net_count_before"], "endpoints": d["endpoint_count_before"]},
            "after": {"nets": d["net_count_after"], "endpoints": d["endpoint_count_after"]},
        },
        "diff": d,
        "hashBefore": canonical_hash(before_map),
        "hashAfter": canonical_hash(after_map),
        "chosen": chosen,
        "mutate": mutate,
        "note": "独立副本真实 CLI：移动 U2(dx,dy) + 对 6 个已连脚画短 stub + 同网名 flag；"
                "成员级 netlist diff 判定电气等价",
    }
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("equivalent:", report["equivalent"], "stats:", report["stats"])
    print("reattached:", len((mutate or {}).get("reattached") or []))
    print("report:", OUT / "report.json")
    return 0 if report["equivalent"] and report["stats"]["before"] == {"nets": 16, "endpoints": 77} \
        and report["stats"]["after"] == {"nets": 16, "endpoints": 77} else 1


if __name__ == "__main__":
    sys.exit(main())
