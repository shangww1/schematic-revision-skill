# -*- coding: utf-8 -*-
"""Mode A「move+reattach」真实门（G19）：真正移动 U2 并重连 8 脚，网表 diff=0。

两部分：
1. `test_s1_5_evidence_meets_go_gates`（离线，始终运行）：
   校验权威证据 `evidence/mode_a_reattach/s1_5/` 满足全部 Go 条件（硬门 2）；
2. `test_real_cli_mode_a_reattach`（RUN_REAL_CLI=1 时运行，默认 skip）：
   在独立干净副本上用真实 LLM 跑 `run_real_revision(layout_mode="move+reattach")`，
   断言同样的 Go 条件。证据写 `tmp_path`，不覆盖 canonical 证据。

运行：
  LCEDA_PRO_EXE=<lceda-pro.exe> EPRJ3_PRISTINE_DIR=<examples/pen_mb> \
  RUN_REAL_CLI=1 pytest cases/test_mode_a_reattach.py -q
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import project_paths  # noqa: E402

S1_5 = ROOT / "evidence" / "mode_a_reattach" / "s1_5"
ANALYSIS = ROOT / "evidence" / "mode_a_reattach" / "s1_1" / "analysis.json"
INTENT = "把 I2C 相关器件聚拢，其它别动"
REAL = os.environ.get("RUN_REAL_CLI") == "1"


def _load(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _assert_go(report: dict, ev_dir: Path) -> None:
    """硬门 2 的全部 Go 条件（离线证据门与真实门共用）。"""
    assert report["status"] == "PASS", json.dumps(report, ensure_ascii=False)[:1500]
    assert report["verdict"] == "COMMIT"
    assert report["intentSource"] == "llm", "move+reattach 闭环必须由真实 LLM 驱动"
    ns = report["netlistStats"]
    for key in ("before", "afterLayout", "readback"):
        assert ns[key]["nets"] == 16 and ns[key]["endpoints"] == 77, (key, ns[key])
    assert ns["before"]["components"] == 24
    assert report["layoutDiff"]["equivalent"] is True

    ld = report["layoutDecision"]
    assert ld.get("mode") == "move+reattach"
    assert ld.get("moved_ref") == "U2"
    assert ld.get("before") != ld.get("after")
    assert ld["before"] == {"x": 1580, "y": 350} and ld["after"] == {"x": 1500, "y": 350}
    assert ld.get("intent_fulfilled") is True
    assert len(ld.get("reattached_pins") or []) == 8

    pl = report.get("pinLanding") or {}
    assert pl.get("passed") is True and pl.get("orphan") == [] and pl.get("kept") == 77
    assert report["diskEvidence"]["persisted"] is True
    assert report["beforeHash"] == report["readbackHash"] and report["beforeHash"]

    neg = _load(ev_dir / "negative_control.json")
    assert neg["status"] == "PASS" and neg["diff"]["equivalent"] is False
    assert report["drc"]["newErrors"] == [] and report["structure"]["newErrorCount"] == 0

    from orthogonal_check import check_reattach_stubs

    ana = _load(ANALYSIS)
    dx, dy = ld["displacement"]["dx"], ld["displacement"]["dy"]
    tips = {str(p["num"]): (p["tip"][0] + dx, p["tip"][1] + dy) for p in ana["u2"]["pins"]}
    geo = check_reattach_stubs(ld.get("reattach_result") or [], pin_positions=tips)
    assert geo["passed"] is True and geo["checked"] == 8, geo


def test_s1_5_evidence_meets_go_gates():
    """离线证据门：S1.5 权威证据（evidence/mode_a_reattach/s1_5/）满足全部 Go 条件。"""
    report = _load(S1_5 / "real_loop_report.json")
    _assert_go(report, S1_5)
    ana = _load(ANALYSIS)
    assert report["layoutDecision"]["displacement"] == ana["chosen"]["displacement"]
    assert report["layoutDecision"]["reattached_pins"] == [s["pin"] for s in ana["chosen"]["stubs"]]


def _deepseek_key() -> str:
    key = os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return key
    try:
        import load_models_env as loader

        return str(loader.find_entry(loader.load_config(), "deepseek-flash").get("apiKey") or "")
    except Exception:  # noqa: BLE001 - 无配置即视为不可用
        return ""


@pytest.mark.skipif(not REAL, reason="RUN_REAL_CLI not set")
def test_real_cli_mode_a_reattach(monkeypatch, tmp_path):
    """真实门：独立干净副本 + 真实 LLM 跑 move+reattach 完整闭环，证据写 tmp。"""
    key = _deepseek_key()
    if not key:
        pytest.skip("DEEPSEEK_API_KEY unavailable (move+reattach loop needs a real LLM)")
    monkeypatch.setenv("DEEPSEEK_API_KEY", key)
    try:
        pristine = project_paths.pristine_dir()
        cli = project_paths.cli_exe()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    if not pristine.is_dir():
        pytest.skip("pristine .eprj3 source missing")

    from agent import run_real_revision
    from cli_bridge import CLIBridge

    ev = tmp_path / "ev"
    (ev / "logs").mkdir(parents=True, exist_ok=True)

    stamp = "mode-a-reattach-%d" % (int(time.time() * 1000) % 10_000_000)
    work = project_paths.run_workspace(stamp=stamp)
    project = project_paths.project_index(work)

    bridge = CLIBridge(cli, ROOT, ev / "logs")
    try:
        bridge.doctor()
    except Exception as exc:  # noqa: BLE001
        pytest.skip("CLI bridge unavailable: %s" % exc)

    report = run_real_revision(
        bridge,
        project,
        INTENT,
        require_page_count=1,
        layout_mode="move+reattach",
        reattach_analysis=ANALYSIS,
        pristine_dir=pristine,
        evidence_dir=ev,
        llm_evidence_path=ev / "llm_call.json",
    )
    _assert_go(report, ev)
