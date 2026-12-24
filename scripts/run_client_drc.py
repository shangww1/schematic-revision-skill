# -*- coding: utf-8 -*-
"""用真实 lceda-pro 客户端跑「原理图 DRC + PCB DRC」并落盘（只读副本，不改示例工程）。

用法：
    python scripts/run_client_drc.py --exe "<lceda-pro.exe 路径>" \
        --project examples/hs_bga --out-sch evidence/hs_bga/schematic/erc_report.json \
        --out-pcb evidence/hs_bga/pcb/client_drc.json

说明：
- CLI 没有 drc/erc 子命令；DRC 引擎是编辑器 API：`eda.sch_Drc.check` / `eda.pcb_Drc.checkDetailed`，
  通过 `lceda-pro.exe invoke --session <id> --code-file scripts/sch_drc_all_pages.js` 执行。
- `eda.sch_Drc.check` 只检查「当前激活页」，所以脚本逐页打开 3 页后分别检查。
- PCB DRC 用 checkDetailed({includeGroups:true})；state=incomplete 或 failedItems>0 时不得当作通过。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cli_bridge import CLIBridge  # noqa: E402
from redact import redact as _redact  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--project", default=str(ROOT / "examples" / "hs_bga"))
    ap.add_argument("--out-sch", default=str(ROOT / "evidence" / "hs_bga" / "schematic" / "erc_report.json"))
    ap.add_argument("--out-pcb", default=str(ROOT / "evidence" / "hs_bga" / "pcb" / "client_drc.json"))
    ap.add_argument("--skip-sch", action="store_true")
    ap.add_argument("--skip-pcb", action="store_true")
    args = ap.parse_args()

    project = Path(args.project)
    if not project.is_absolute():
        project = ROOT / project
    out_sch = Path(args.out_sch)
    if not out_sch.is_absolute():
        out_sch = ROOT / out_sch
    out_pcb = Path(args.out_pcb)
    if not out_pcb.is_absolute():
        out_pcb = ROOT / out_pcb

    work_root = ROOT / ".work" / "runs" / ("drc-" + time.strftime("%H%M%S"))
    work = work_root / project.name
    shutil.copytree(project, work)
    logs = out_sch.parent / "logs" / "drc"
    logs.mkdir(parents=True, exist_ok=True)

    bridge = CLIBridge(args.exe, ROOT, logs)
    bridge.doctor()
    sid = bridge.open_project(work / (project.name + ".eprj3"))
    code = 0
    try:
        if not args.skip_sch:
            val = bridge.invoke(sid, "sch_drc_all_pages.js", timeout_ms=300000, log_name="cli_sch_drc.json")
            doc = {
                "schema": "hs-bga-client-sch-drc/1",
                "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "tool": "lceda-pro CLI + eda.sch_Drc.check (strict verbose + boolean gate), per page",
                "note": "CLI 无 drc/erc 子命令；DRC 引擎是编辑器 API。check(true,false,true) 返回明细数组，"
                        "check(true,false,false) 返回布尔门禁（strict 下 warning 也计不通过）。逐页执行。",
                "result": val,
            }
            out_sch.parent.mkdir(parents=True, exist_ok=True)
            out_sch.write_text(json.dumps(_redact(doc), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("sch drc:", json.dumps(val.get("totals"), ensure_ascii=False), "passed=", val.get("passed"))
            if not val.get("passed"):
                code = 1
        if not args.skip_pcb:
            val = bridge.invoke(sid, "pcb_drc_client.js", timeout_ms=300000, log_name="cli_pcb_drc.json")
            doc = {
                "schema": "hs-bga-client-pcb-drc/1",
                "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "tool": "lceda-pro CLI + eda.pcb_Drc.checkDetailed({includeGroups:true})",
                "note": "state=incomplete 或 failedItems>0 表示结果不完整，不得视为通过；违规明细见 violations / byRule。",
                "result": val,
            }
            out_pcb.parent.mkdir(parents=True, exist_ok=True)
            out_pcb.write_text(json.dumps(_redact(doc), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("pcb drc:", "ok=", val.get("ok"), "state=", val.get("state"),
                  "totalCount=", val.get("totalCount"), "failedItems=", val.get("failedItems"),
                  "byRule=", json.dumps(val.get("byRule"), ensure_ascii=False))
    finally:
        bridge.close_session(sid)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
