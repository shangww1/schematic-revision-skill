# -*- coding: utf-8 -*-
"""口径守卫：对外文档数字必须与 evidence 权威源一致，防再漂移。

单一来源链：`evidence/real_loop_report.json` 的 `netlistStats`（唯一口径）。
约束（来自往轮评审 P0-5「数字口径矛盾」的真实教训）：

- before / after / readback 不同的数字必须标阶段，不得互串；
- 危险探针在 pen_mb 上实测端点 77→69（网络数仍 16），历史样例曾出现 680 的笔误；
- 多模型口径：pen_mb 上实测 4 家官方网关 / 4 个 model id；方舟聚合网关 4 条为历史样例证据；
  不得写成「5 个」或「只有 DeepSeek 一家」；
- 离线夹具的规模数字不进入对外文档（只保留在 `evidence/integrity.json` 等证据里）。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PUBLIC_DOCS = [
    "README.md",
    "ACCEPTANCE.md",
    "PUSH_CHECKLIST.md",
    "skills/SKILL.md",
    "evidence/README.md",
    "evidence/cross_model.md",
    "evidence/VIDEO_SCRIPT.md",
    "evidence/VIDEO_SCRIPT_G18.md",
]


def _text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_authoritative_netlist_stats_frozen():
    report = json.loads(
        (ROOT / "evidence/real_loop_report.json").read_text(encoding="utf-8")
    )
    s = report["netlistStats"]
    before = s["before"]
    # pen_mb 原创母本：24 元件 / 16 网 / 77 端
    assert (before["components"], before["nets"], before["endpoints"]) == (24, 16, 77)
    for key in ("afterLayout", "readback"):
        assert (s[key]["nets"], s[key]["endpoints"]) == (16, 77), key


def test_no_stale_numbers_in_public_docs():
    for doc in PUBLIC_DOCS:
        t = _text(doc)
        assert "680" not in t, doc
        assert "5 个 model id" not in t, doc
        assert "只有 DeepSeek 一家" not in t, doc


def test_fixture_numbers_not_in_public_docs():
    for doc in PUBLIC_DOCS:
        t = _text(doc)
        for pat in ("38 元件", "23 非空网络", "123 绑定端", "38/23/123"):
            assert pat not in t, (doc, pat)


def test_model_count_consistent():
    for doc in ("README.md", "ACCEPTANCE.md", "skills/SKILL.md"):
        t = _text(doc)
        assert "4 家厂商官方网关" in t or "4 家官方网关" in t, doc
        assert "8 个 model id" not in t, doc


def test_real_project_numbers_present():
    assert "24 元件 / 16 网络 / 77 绑定端" in _text("README.md")
    assert "16 网 / 77 端" in _text("ACCEPTANCE.md")
    # G17/G18 为历史样例 esp32-s31 上的证据，文档保留其原始数字并标注为历史样例
    assert "759→763" in _text("evidence/VIDEO_SCRIPT_G18.md")


def test_hazard_probe_endpoint_drop_paired():
    t = _text("evidence/README.md")
    assert "77 → 69" in t
    hz = json.loads((_text("evidence/layout_hazard_probe.json")))
    assert hz["verdict"] == "ROLLBACK"
    assert hz["wiredPins"] == {"before": 8, "after": 0}
    assert hz["netlistStats"]["before"] == {"nets": 16, "endpoints": 77}
    assert hz["netlistStats"]["after"] == {"nets": 16, "endpoints": 69}


def test_pcb_stage_docs_present_and_no_stale_numbers():
    """评审 B：PCB 阶段必须在对外文档与 Skill 中有入口；禁止旧错漏数字回流。"""
    pcb_docs = ["README.md", "ACCEPTANCE.md", "skills/SKILL.md", "evidence/README.md"]
    for doc in pcb_docs:
        t = _text(doc)
        assert "pcb" in t.lower(), "%s 缺 PCB 段" % doc
    acc = _text("ACCEPTANCE.md")
    assert "P1–P10" in acc and "| P8 |" in acc and "| P10 |" in acc, "ACCEPTANCE 缺 P 段表"
    for doc in ("README.md", "ACCEPTANCE.md", "skills/SKILL.md", "evidence/README.md"):
        t = _text(doc)
        assert "87 焊盘" not in t, doc
        assert "94 passed" not in t, doc

    # 数字口径：M4_FINDINGS 不再有误写的 87 焊盘
    mf = _text("evidence/pcb/M4_FINDINGS.md")
    assert "87 焊盘" not in mf
    assert "55 焊盘" in mf


def test_m5_p8_stage_marked_done_and_evidence_consistent():
    """M5（P8）文档口径：ACCEPTANCE P8 不再标「下一轮」；M5_FINDINGS/consistency 存在且数字一致。"""
    acc = _text("ACCEPTANCE.md")
    p8_row = next(ln for ln in acc.splitlines() if ln.startswith("| P8 |"))
    assert "下一轮" not in p8_row and "待补" not in p8_row, p8_row
    assert "已验证" in p8_row

    m5 = _text("evidence/pcb/M5_FINDINGS.md")
    for token in ("L1", "L2", "L3", "L4", "offline-parse+eda-export", "17", "26"):
        assert token in m5, "M5_FINDINGS 缺口径 %s" % token

    mc = _text("evidence/pcb/M5/manufacture_consistency.json")
    assert '"verdict": "PASS"' in mc
    assert '"schema": "pcb-mfg-consistency/1"' in mc
    assert '"drillPlatedHoles": 17' in mc
    assert '"duplicatesRemoved": 9' in mc
