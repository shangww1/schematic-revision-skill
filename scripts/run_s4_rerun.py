# -*- coding: utf-8 -*-
"""阶段 4：hs_bga 统一真实重跑（staging → 门禁 → 白名单提升）+ pen_mb 当前代码验证。

设计要点（见 electric-cascade-tesla-EPuU_Hf6.md §4）：
- **全部先写 staging**（`.work/s4_staging/<stamp>/`，不在 `evidence/` 下），任一门禁不过
  就不碰 canonical，旧证据零污染；
- 全链路门禁通过后按**白名单覆盖复制**（`shutil.copytree(..., dirs_exist_ok=True)` /
  `shutil.copyfile`）提升到 `evidence/hs_bga/`，不删目录、避开宿主删除阈值；
- 所有 EDA 会话串行、每条前 reap_stale_sessions；Client DRC 与原理图闭环对**母本副本**跑；
- 干净 env 由调用方注入（清 LLM_PROVIDER/ARK_*、`CODEBUDDY_SAFE_DELETE_ENABLED=0`）；
- 写盘证据均经 redact() 脱敏（下游脚本各已处理）。

用法：
    python scripts/run_s4_rerun.py hs          # hs_bga 统一重跑（默认）
    python scripts/run_s4_rerun.py penmb       # pen_mb Mode A 两模式 + ECO（S4.2）
    python scripts/run_s4_rerun.py all         # 两者
    python scripts/run_s4_rerun.py hs --staging <dir>   # 复用已有 staging（门禁/提升）
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "cases"))

from cli_bridge import CLIBridge  # noqa: E402
from redact import redact as _redact  # noqa: E402
import project_paths  # noqa: E402

PROFILE = ROOT / "rules" / "board-profile.hs_bga.json"
EVID = ROOT / "evidence" / "hs_bga"
HS_DIR = ROOT / "examples" / "hs_bga"
NODE = shutil.which("node") or "node"
PY = sys.executable


def _j(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_redact(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fresh_bridge(cli: str, logs: Path) -> CLIBridge:
    logs.mkdir(parents=True, exist_ok=True)
    br = CLIBridge(cli, ROOT, logs)
    br.doctor()
    try:
        br.reap_stale_sessions()
    except Exception:  # noqa: BLE001
        pass
    # 连续 EDA 会话之间给渲染器冷却窗口，避免 OPEN 返回 not_activated / gerber 超时
    time.sleep(4)
    return br


def _run(cmd: list[str], *, label: str, timeout: int = 900) -> subprocess.CompletedProcess:
    print("[run] %s" % label, flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
    print("[done] %s rc=%s %s" % (label, proc.returncode, tail[0][:240]), flush=True)
    return proc


def _work_copy(tag: str) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-%d" % (int(time.time() * 1000) % 100000)
    work = ROOT / ".work" / "runs" / ("s4-%s-%s" % (tag, stamp)) / "hs_bga"
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(HS_DIR, work)
    return work


# --------------------------------------------------------------------------- hs_bga


def _step_schematic(staging: Path, cli: str, logs: Path) -> dict:
    import test_hs_bga_loop as loop

    rep = loop.run_schematic_loop(staging / "schematic", cli)
    return {"verdict": rep.get("verdict"), "stats": rep.get("stats"),
            "hashEqual": rep.get("netlistHashBefore") == rep.get("netlistHashReadback")}


def _step_client_drc(staging: Path, cli: str) -> dict:
    out_sch = staging / "schematic" / "erc_report.json"
    out_pcb = staging / "pcb" / "client_drc.json"
    proc = _run([
        PY, str(ROOT / "scripts" / "run_client_drc.py"),
        "--exe", cli, "--project", str(HS_DIR),
        "--out-sch", str(out_sch), "--out-pcb", str(out_pcb),
    ], label="client_drc(erc+pcb)", timeout=900)
    erc = _j(out_sch)["result"] if out_sch.is_file() else {}
    pcb = _j(out_pcb)["result"] if out_pcb.is_file() else {}
    return {"rc": proc.returncode, "ercPassed": erc.get("passed"), "ercTotals": erc.get("totals"),
            "pcbOk": pcb.get("ok"), "pcbFailedItems": pcb.get("failedItems")}


def _step_pcb(tag: str, staging: Path, cli: str, logs: Path, force_rollback: bool) -> dict:
    import pcb_orchestrator as po

    work = _work_copy("pcb-" + tag)
    ev = staging / "pcb" / tag
    br = _fresh_bridge(cli, logs / ("pcb-" + tag))
    rep = po.run_pcb_route(br, work, None, evidence_dir=ev, profile=PROFILE,
                           force_rollback=force_rollback)
    evals = {k: bool((rep.get(k) or {}).get("passed")) for k in ("P5", "P6", "P7", "P10")}
    return {"verdict": rep.get("verdict"), "evals": evals,
            "layoutDiff": (rep.get("layoutDiff") or {}).get("equivalent"),
            "p5": (rep.get("P5") or {}).get("detail", {}).get("rate")}


def _step_m5(staging: Path, cli: str, logs: Path) -> dict:
    import pcb_mfg

    br = _fresh_bridge(cli, logs / "m5")
    last_err: Exception | None = None
    for attempt in range(2):
        try:
            br.reap_stale_sessions()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(4)
        work = _work_copy("m5")
        try:
            rep = pcb_mfg.run_mfg(work, out_dir=staging / "pcb" / "m5",
                                  board_id="hs_bga", cli=cli, log_dir=logs / "m5",
                                  timeout_ms=480000)
            nc = staging / "pcb" / "m5" / "negative_control.json"
            mc = staging / "pcb" / "m5" / "manufacture_consistency.json"
            nc_cases = len(_j(nc).get("cases") or []) if nc.is_file() else 0
            layer_count = (_j(mc).get("config") or {}).get("layerCount") if mc.is_file() else None
            return {"verdict": rep.get("verdict"), "layerCount": layer_count,
                    "negativeControlCases": nc_cases, "attempt": attempt + 1}
        except Exception as exc:  # noqa: BLE001 - 超时/会话冲突时 reap 后重试 1 次
            last_err = exc
            print("[m5] attempt %d failed: %s" % (attempt + 1, str(exc)[:200]), flush=True)
            time.sleep(6)
    raise RuntimeError("M5 failed after 2 attempts: %s" % last_err)


def _step_layout_check(staging: Path) -> dict:
    proc = _run([
        NODE, str(ROOT / "scripts" / "pcb_layout_check.js"),
        "--pcb", str(HS_DIR / "pcb" / "PCB1.epcb2"),
        "--rules", str(ROOT / "rules" / "pcb-rules.hs_bga.json"),
    ], label="layout_check", timeout=300)
    if proc.returncode != 0:
        return {"rc": proc.returncode, "error": proc.stderr[-400:]}
    doc = json.loads(proc.stdout)
    out = staging / "pcb" / "layout_check.json"
    _write_json(out, doc)
    return {"rc": 0, "counts": doc.get("counts")}


def _step_extra_checks(staging: Path) -> dict:
    pcb_gz = staging / "pcb" / "commit" / "after.epcb2.gz"
    out = staging / "pcb" / "extra_checks.json"
    proc = _run([
        NODE, str(ROOT / "scripts" / "pcb_extra_checks.js"),
        "--pcb", str(pcb_gz), "--profile", str(PROFILE), "--out", str(out),
    ], label="extra_checks", timeout=300)
    doc = _j(out) if out.is_file() else {}
    if doc and proc.returncode == 0:
        # pcb 字段规范为 canonical 相对路径（提升后口径稳定；sha 基于文件内容与路径无关）
        doc["pcb"] = "evidence/hs_bga/pcb/commit/after.epcb2.gz"
        _write_json(out, doc)
    return {"rc": proc.returncode, "counts": doc.get("counts"),
            "warnOnly": doc.get("warnOnly"), "participationInP6Gate": doc.get("participationInP6Gate")}


def _step_highspeed(staging: Path) -> dict:
    out = staging / "s2"
    proc = _run([
        NODE, str(ROOT / "scripts" / "highspeed_report.js"),
        "--pcb", str(HS_DIR / "pcb" / "PCB1.epcb2"),
        "--design", str(EVID / "s1" / "hs_bga_design.json"),
        "--out", str(out),
    ], label="highspeed_report", timeout=300)
    # highspeed_report.js 会把传入的 --pcb 绝对路径写进各报告的 pcb 字段；统一脱敏后落盘
    if proc.returncode == 0:
        for p in sorted(out.glob("*.json")):
            _write_json(p, _j(p))
    summ = out / "summary.json"
    d = _j(summ) if summ.is_file() else {}
    return {"rc": proc.returncode, "counts": d.get("counts")}


def _gate_hs(steps: dict) -> list[str]:
    problems: list[str] = []
    if steps["schematic"]["verdict"] != "PASS" or not steps["schematic"]["hashEqual"]:
        problems.append("schematic loop 未过：%s" % steps["schematic"])
    if (steps["client_drc"]["rc"] != 0 or steps["client_drc"]["ercPassed"] is not True
            or steps["client_drc"]["pcbOk"] is not True):
        problems.append("client DRC 未过：%s" % steps["client_drc"])
    c = steps["commit"]
    if c["verdict"] != "COMMIT" or not all(c["evals"][k] for k in ("P5", "P6", "P10")):
        problems.append("PCB COMMIT 未过：%s" % c)
    r = steps["rollback"]
    if r["verdict"] != "ROLLBACK" or r["evals"].get("P7") is not True:
        problems.append("PCB ROLLBACK 未过：%s" % r)
    m = steps["m5"]
    if m["verdict"] != "PASS" or m["layerCount"] != 6 or m["negativeControlCases"] != 17:
        problems.append("M5 未过：%s" % m)
    if steps["layout_check"].get("rc") != 0:
        problems.append("layout_check 未过：%s" % steps["layout_check"])
    if steps["extra_checks"].get("rc") != 0:
        problems.append("extra_checks 未过：%s" % steps["extra_checks"])
    if steps["highspeed"].get("rc") != 0:
        problems.append("highspeed 未过：%s" % steps["highspeed"])
    return problems


# 白名单：只提升真实重跑产生的证据，不把 logs/ 带进 canonical
_HS_SCHEMATIC_FILES = ("loop_report.json", "netlist_before.json", "netlist_readback.json",
                       "save_probe.json", "erc_report.json")
_HS_PCB_FILES = ("client_drc.json", "layout_check.json", "extra_checks.json")


def _promote_hs(staging: Path) -> list[str]:
    copied: list[str] = []
    for name in _HS_SCHEMATIC_FILES:
        src = staging / "schematic" / name
        if src.is_file():
            dst = EVID / "schematic" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            copied.append("schematic/" + name)
    for name in _HS_PCB_FILES:
        src = staging / "pcb" / name
        if src.is_file():
            dst = EVID / "pcb" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            copied.append("pcb/" + name)
    for sub in ("commit", "rollback", "m5"):
        src = staging / "pcb" / sub
        if src.is_dir():
            dst = EVID / "pcb" / sub
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst, dirs_exist_ok=True)
            copied.append("pcb/" + sub + "/")
    # s2 高速报告（计数与 scope 与母本一致；按需提升，不含时间戳漂移顾虑）
    s2 = staging / "s2"
    if s2.is_dir():
        for p in sorted(s2.glob("*.json")):
            dst = EVID / "s2" / p.name
            shutil.copyfile(p, dst)
            copied.append("s2/" + p.name)
    return copied


def _cached_steps(st: Path) -> dict[str, Any]:
    """从 staging 已有门禁产物重建步骤结果（供 --resume 复用已通过步骤）。"""
    cache: dict[str, Any] = {}
    lp = st / "schematic" / "loop_report.json"
    if lp.is_file():
        r = _j(lp)
        if r.get("verdict") == "PASS":
            cache["schematic"] = {"verdict": "PASS", "stats": r.get("stats"),
                                  "hashEqual": r.get("netlistHashBefore") == r.get("netlistHashReadback")}
    es, cp = st / "schematic" / "erc_report.json", st / "pcb" / "client_drc.json"
    if es.is_file() and cp.is_file():
        erc, pcb = _j(es)["result"], _j(cp)["result"]
        cache["client_drc"] = {"rc": 0, "ercPassed": erc.get("passed"),
                               "ercTotals": erc.get("totals"), "pcbOk": pcb.get("ok"),
                               "pcbFailedItems": pcb.get("failedItems")}
    for tag in ("commit", "rollback"):
        rp = st / "pcb" / tag / "pcb_run_report.json"
        if rp.is_file():
            r = _j(rp)
            ev = {k: bool((r.get(k) or {}).get("passed")) for k in ("P5", "P6", "P7", "P10")}
            want = "COMMIT" if tag == "commit" else "ROLLBACK"
            need = ("P5", "P6", "P10") if tag == "commit" else ("P7",)
            if r.get("verdict") == want and all(ev[k] for k in need):
                cache[tag] = {"verdict": r.get("verdict"), "evals": ev,
                              "layoutDiff": (r.get("layoutDiff") or {}).get("equivalent"),
                              "p5": (r.get("P5") or {}).get("detail", {}).get("rate")}
    mp = st / "pcb" / "m5" / "pcb_mfg_report.json"
    nc = st / "pcb" / "m5" / "negative_control.json"
    mc = st / "pcb" / "m5" / "manufacture_consistency.json"
    if mp.is_file() and nc.is_file() and mc.is_file():
        cache["m5"] = {"verdict": _j(mp).get("verdict"),
                       "layerCount": (_j(mc).get("config") or {}).get("layerCount"),
                       "negativeControlCases": len(_j(nc).get("cases") or []), "attempt": 0}
    for key, rel in (("layout_check", "pcb/layout_check.json"),
                     ("extra_checks", "pcb/extra_checks.json"),
                     ("highspeed", "s2/summary.json")):
        p = st / rel
        if p.is_file():
            d = _j(p)
            cache[key] = {"rc": 0, "counts": d.get("counts"),
                          "warnOnly": d.get("warnOnly"),
                          "participationInP6Gate": d.get("participationInP6Gate")}
    return cache


def run_hs(staging: Path | None = None, *, promote: bool = True, resume: bool = False) -> int:
    cli = str(project_paths.cli_exe())
    stamp = time.strftime("%Y%m%d-%H%M%S")
    st = staging or (ROOT / ".work" / "s4_staging" / stamp)
    st.mkdir(parents=True, exist_ok=True)
    logs = st.parent / ("_logs_" + st.name)
    logs.mkdir(parents=True, exist_ok=True)
    print("[hs] staging=%s resume=%s" % (st, resume), flush=True)

    steps: dict[str, Any] = _cached_steps(st) if resume else {}
    jobs = [
        ("schematic", lambda: _step_schematic(st, cli, logs / "schematic")),
        ("client_drc", lambda: _step_client_drc(st, cli)),
        ("commit", lambda: _step_pcb("commit", st, cli, logs, False)),
        ("rollback", lambda: _step_pcb("rollback", st, cli, logs, True)),
        ("m5", lambda: _step_m5(st, cli, logs)),
        ("layout_check", lambda: _step_layout_check(st)),
        ("extra_checks", lambda: _step_extra_checks(st)),
        ("highspeed", lambda: _step_highspeed(st)),
    ]
    for key, fn in jobs:
        if key in steps:
            print("[skip] %s (cached PASS)" % key, flush=True)
            continue
        steps[key] = fn()
    _write_json(st / "s4_rerun_steps.json", steps)

    problems = _gate_hs(steps)
    if problems:
        print("[hs] GATE FAILED (%d):" % len(problems), flush=True)
        for p in problems:
            print("  -", p, flush=True)
        return 2
    print("[hs] GATE PASS", flush=True)
    if not promote:
        return 0
    copied = _promote_hs(st)
    print("[hs] promoted %d entries -> evidence/hs_bga/" % len(copied), flush=True)
    for cmd, label in (
        ([PY, str(ROOT / "scripts" / "rebuild_facts.py")], "rebuild_facts"),
        ([PY, str(ROOT / "scripts" / "hs_bga_evidence_manifest.py")], "manifest"),
        ([PY, str(ROOT / "scripts" / "hs_bga_evidence_manifest.py"), "--verify"], "manifest --verify"),
    ):
        proc = _run(cmd, label=label, timeout=300)
        if proc.returncode != 0:
            print("[hs] %s FAILED" % label, flush=True)
            return 3
    return 0


# --------------------------------------------------------------------------- pen_mb (S4.2)


def _penmb_mode(mode: str, cli: str, logs: Path) -> dict:
    from agent import run_real_revision
    import load_models_env as loader

    out = EVID.parent / "mode_a_stage4" / mode
    out.mkdir(parents=True, exist_ok=True)
    stamp = "s4-penmb-%s-%d" % (mode, int(time.time() * 1000) % 1000000)
    work = project_paths.run_workspace(stamp=stamp)
    project = project_paths.project_index(work)
    br = _fresh_bridge(cli, logs / ("mode_a_" + mode))
    kwargs: dict[str, Any] = dict(
        require_page_count=1,
        pristine_dir=project_paths.pristine_dir(),
        evidence_dir=out,
        llm_evidence_path=out / "llm_call.json",
    )
    if mode == "move+reattach":
        kwargs["layout_mode"] = "move+reattach"
    rep = run_real_revision(br, project, "把 I2C 相关器件聚拢，其它别动", **kwargs)
    return {"mode": mode, "status": rep.get("status"), "verdict": rep.get("verdict"),
            "intentSource": rep.get("intentSource"),
            "equivalent": (rep.get("layoutDiff") or {}).get("equivalent"),
            "pinLandingOrphan": len((rep.get("pinLanding") or {}).get("orphan") or []),
            "persisted": (rep.get("diskEvidence") or {}).get("persisted"),
            "evidenceDir": "evidence/mode_a_stage4/" + mode}


def _eco_stage4(cli: str, logs: Path) -> dict:
    """Mode B ECO 真实闭环（写 evidence/eco_stage4/，不碰冻结的 evidence/eco/）。"""
    import shutil
    import time
    from cli_bridge import CLIBridge
    from eco_chain import run_eco
    from gen_compiler import load_pool, node_resolver

    pristine = project_paths.pristine_dir()
    stamp = "eco-s4-%d" % (int(time.time() * 1000) % 10_000_000)
    work = ROOT / ".work" / "runs" / stamp / "pen_mb"
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(pristine, work)
    project = next(work.glob("*.eprj3"))
    out = EVID.parent / "eco_stage4" / stamp
    out.mkdir(parents=True, exist_ok=True)
    br = _fresh_bridge(cli, logs / "eco")
    intent = ("C3（当前器件 part=CAP_PM，0603 封装，100nF，无立创料号）换成 "
              "CL10A105KB8NNNC（料号 C15849，1uF 0603）：同封装 0603 替料，"
              "提升去耦余量，不改网络拓扑")
    rep = run_eco(br, project, intent_text=intent,
                  resolver=node_resolver(cli=cli, timeout=300),
                  pool=load_pool(), evidence_dir=out)
    guards = rep.get("guards") or {}
    diff = rep.get("diff") or {}
    ok = (rep.get("verdict") == "COMMIT" and all(guards.get(k) for k in ("G10", "G11", "G12"))
          and diff.get("equivalent") is True and rep.get("identityPreserved") is True)
    return {"verdict": rep.get("verdict"), "ok": ok,
            "guards": {k: guards.get(k) for k in ("G10", "G11", "G12")},
            "equivalent": diff.get("equivalent"),
            "identityPreserved": rep.get("identityPreserved"),
            "evidenceDir": "evidence/eco_stage4/" + stamp}


def run_penmb() -> int:
    cli = str(project_paths.cli_exe())
    logs = ROOT / ".work" / "s4_staging" / "_logs_penmb"
    results = [_penmb_mode(m, cli, logs) for m in ("safe-carrier", "move+reattach")]
    eco = _eco_stage4(cli, logs)
    _write_json(EVID.parent / "mode_a_stage4" / "s4_penmb_summary.json",
                {"results": results, "eco": eco})
    for r in results:
        ok = (r["status"] == "PASS" and r["verdict"] == "COMMIT"
              and r["intentSource"] == "llm" and r["equivalent"] is True
              and r["pinLandingOrphan"] == 0 and r["persisted"] is True)
        print("[penmb] %s -> %s" % (r["mode"], "PASS" if ok else "FAIL"), flush=True)
        if not ok:
            return 4
    print("[penmb] ECO -> %s" % ("PASS" if eco["ok"] else "FAIL"), flush=True)
    return 0 if eco["ok"] else 5


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("which", nargs="?", default="hs", choices=["hs", "penmb", "all"])
    ap.add_argument("--staging", default="", help="复用已有 staging 目录")
    ap.add_argument("--no-promote", action="store_true", help="只跑门禁，不提升 canonical")
    ap.add_argument("--resume", action="store_true", help="复用 staging 中已通过的步骤，只重跑失败/缺失步骤")
    args = ap.parse_args()
    st = (ROOT / args.staging) if args.staging else None
    rc = 0
    if args.which in ("hs", "all"):
        rc = run_hs(st, promote=not args.no_promote, resume=args.resume)
        if rc != 0:
            return rc
    if args.which in ("penmb", "all"):
        rc = run_penmb()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
