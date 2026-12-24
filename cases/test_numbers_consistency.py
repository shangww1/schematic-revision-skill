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


# ---------------------------------------------------------------------------
# S4-3：双口径守卫（口径 A = pen_mb 原理图段；口径 B = hs_bga 高阶板）
# 既有 pen_mb 断言（24 元件 / 16 网 / 77 端）保持不动，仅新增归属约束。
# ---------------------------------------------------------------------------

DUAL_DOCS = ["README.md", "ACCEPTANCE.md", "skills/SKILL.md", "evidence/README.md"]
CALIBER_A_REQUIRED = ["pen_mb", "24 元件", "16 网络", "77 绑定端", "16 网 / 77 端", "B01–B08"]
CALIBER_A_FORBIDDEN = ["hs_bga", "81 元件", "328", "144", "B15"]
# 布通率百分比由 facts.json 动态计算（自动布线无固定 seed，可能漂移），不写死。
CALIBER_B_REQUIRED = ["hs_bga", "81 元件", "45 网", "328 引脚", "6 铜层", "144 球", "B15–B21"]
CALIBER_B_FORBIDDEN = ["pen_mb", "24 元件", "16 网", "77 端", "B01"]


def _caliber_section(text: str, marker: str) -> str:
    idx = text.find(marker)
    assert idx >= 0, "缺少小节 %s" % marker
    nxt = text.find("\n## ", idx + len(marker))
    return text[idx:nxt if nxt >= 0 else len(text)]


def test_hs_bga_facts_frozen_and_evidence_consistent():
    """口径 B 权威数字：来自 facts.json，且与真实证据一致；不沿用草案里的 78 件。"""
    facts = json.loads(_text("evidence/hs_bga/facts.json"))
    assert facts["schema"] == "hs-bga-facts/1" and facts["board"] == "hs_bga"
    d = facts["design"]
    assert (d["components"], d["padCount"], d["pages"], d["copperLayers"], d["bgaBalls"]) == (81, 328, 3, 6, 144)
    assert d["bgaRef"] == "U4" and d["boardMil"] == [2800, 2200]
    assert facts["netlist"]["components"] == 81 and facts["netlist"]["nets"] == 45
    assert facts["netlist"]["pins"] == 328 and facts["netlist"]["tier"] == "real-cli"
    assert facts["pcb"]["copperLayerIds"] == [1, 2, 15, 16, 17, 18]
    assert facts["pcb"]["stackupTotalMil"] == 62.99
    assert facts["highspeed"]["tier"] == "declared only"
    r = facts["pcbRoute"]
    # 布线类数字（布通率/DRC/DFM）随自动布线可能漂移：改为「facts 与证据文件一致 + 门禁布尔」
    # 的语义断言；具体数值以 facts.json 为唯一权威源，不写死旧批次数字。
    assert r["required"] == 14 and 0 < r["routed"] <= r["required"]
    assert abs(r["routeRate"] - r["routed"] / r["required"]) < 1e-3
    assert r["decapWarningCount"] == 0  # 2026-12-20 B 批次：去耦 20 对全部 ≤200 mil（39–196.4）
    commit = json.loads(_text("evidence/hs_bga/pcb/commit/pcb_run_report.json"))
    assert (r["drcBefore"], r["drcAfter"]) == (
        commit["P6"]["detail"]["drcTotalBefore"], commit["P6"]["detail"]["drcTotalAfter"])
    assert (r["dfmErrorBefore"], r["dfmErrorAfter"]) == (
        commit["P10"]["detail"]["before"]["error"], commit["P10"]["detail"]["after"]["error"])
    rr = json.loads(_text("evidence/hs_bga/pcb/commit/route_rate_after.json"))
    assert (r["required"], r["routed"]) == (rr["totals"]["required"], rr["totals"]["routed"])
    assert abs(r["routeRate"] - rr["totals"]["rate"]) < 1e-4
    assert r["verdict"] == "COMMIT" and r["p5"] is True and r["p6"] is True and r["p10"] is True
    assert r["rollbackVerdict"] == "ROLLBACK" and r["rollbackP7"] is True
    assert r["m5Verdict"] == "PASS" and r["m5LayerCount"] == 6 and r["negativeControlCases"] == 17
    cm = json.loads(_text("evidence/hs_bga/cost/cost_model.json"))
    assert cm["caliber"].startswith("AI 直接成本")
    assert cm["measured"]["llm"]["hs_bga_calls"] == 0
    assert cm["scenarios"]["baseline"]["total_cny_hs_bga"] < cm["scenarios"]["high"]["total_cny_hs_bga"]
    assert facts["costModel"]["unitPricesAreAssumptions"] is True
    assert facts["frozenPenMb"] == {"components": 24, "nets": 16, "endpoints": 77}

    loop = json.loads(_text("evidence/hs_bga/schematic/loop_report.json"))
    assert loop["verdict"] == "PASS" and loop["tier"] == "real-cli"
    assert loop["stats"] == {"components": 81, "pins": 328, "nets": 45}
    assert loop["pages"] == 3
    assert loop["netlistHashBefore"] == loop["netlistHashReadback"]
    assert loop["structureAfter"] == {"errors": 0, "warnings": 0}
    assert loop["padCountsAfterSave"]["pads"] == 328
    assert loop["footprintAttrsAfterSave"] == 102 and loop["sessionClosed"] is True

    assert commit["verdict"] == "COMMIT"
    assert commit["factsAfter"] == {"copperLayers": 6, "copperLayerIds": [1, 2, 15, 16, 17, 18],
                                    "pads": 328, "nets": 45, "bga": {"U4": 144}}
    roll = json.loads(_text("evidence/hs_bga/pcb/rollback/pcb_run_report.json"))
    assert roll["verdict"] == "ROLLBACK" and roll["P7"]["passed"] is True
    m5 = json.loads(_text("evidence/hs_bga/pcb/m5/manufacture_consistency.json"))
    assert m5["verdict"] == "PASS" and m5["config"]["layerCount"] == 6
    nc = json.loads(_text("evidence/hs_bga/pcb/m5/negative_control.json"))
    assert len(nc["cases"]) == 17 and nc["allBlocked"] is True
    for doc in DUAL_DOCS:
        assert "78 件" not in _text(doc), "%s 仍含草案旧数 78 件（实际 81 件）" % doc


def test_dual_caliber_sections_present_and_numeric_isolation():
    """四份对外文档必须各有口径 A / 口径 B 两节，数字只在各自小节内出现，不得串用。"""
    for doc in DUAL_DOCS:
        t = _text(doc)
        assert "口径 A" in t and "口径 B" in t, "%s 缺口径 A/B 小节" % doc
        sec_a = _caliber_section(t, "## 口径 A")
        sec_b = _caliber_section(t, "## 口径 B")
        for tok in CALIBER_A_REQUIRED:
            assert tok in sec_a, "%s 口径 A 缺 %r" % (doc, tok)
        for tok in CALIBER_A_FORBIDDEN:
            assert tok not in sec_a, "%s 口径 A 串入口径 B 数字 %r" % (doc, tok)
        for tok in CALIBER_B_REQUIRED:
            assert tok in sec_b, "%s 口径 B 缺 %r" % (doc, tok)
        # 布通率百分比动态由 facts 计算，与四文档口径 B 小节一致（不写死 78.57%）
        rate_pct = "%.2f%%" % (json.loads(_text("evidence/hs_bga/facts.json"))["pcbRoute"]["routeRate"] * 100)
        assert rate_pct in sec_b, "%s 口径 B 缺动态布通率 %r" % (doc, rate_pct)
        for tok in CALIBER_B_FORBIDDEN:
            assert tok not in sec_b, "%s 口径 B 串入口径 A 数字 %r" % (doc, tok)


def test_historical_samples_labeled_and_numbers_preserved():
    """cross_model.md 与 VIDEO_SCRIPT_G18.md 是历史样例（esp32-s31 176 网 / 759 端），必须显式标注且原数保留。"""
    for doc in ("evidence/cross_model.md", "evidence/VIDEO_SCRIPT_G18.md"):
        head = _text(doc)[:900]
        assert "历史样例" in head, "%s 未在开头标注历史样例" % doc
    assert "176" in _text("evidence/cross_model.md")
    assert "759→763" in _text("evidence/VIDEO_SCRIPT_G18.md")


# ---------------------------------------------------------------------------
# 阶段 3：typed actions / 附加几何检查 / 多模型口径表守卫
# ---------------------------------------------------------------------------

def test_stage3_action_registry_and_extra_checks_guard():
    reg = json.loads(_text("rules/action-registry.json"))
    assert reg["schema"] == "action-registry/1"
    actions = reg["actions"]
    for k in ("open_project", "reset_workspace", "export_netlist", "mutate_layout",
              "export_gerber", "run_drc", "save", "close_session", "abort"):
        assert k in actions, "首批动作缺失: %s" % k
    for n, e in actions.items():
        for f in ("name", "script", "params_schema", "preconditions", "postconditions",
                  "failure_semantics", "retryable", "access"):
            assert f in e, (n, f)
        if e.get("transport") == "script":
            assert (ROOT / "scripts" / e["script"]).is_file(), (n, e["script"])
    # 阶段 2 的 revision_spec.KNOWN_ACTIONS 必须全部登记（allowed_actions 对齐）
    import revision_spec as rs  # noqa: PLC0415 - 测试内延迟导入避免依赖顺序

    assert set(rs.KNOWN_ACTIONS) <= set(actions)

    ec = json.loads(_text("evidence/hs_bga/pcb/extra_checks.json"))
    assert ec["schema"] == "pcb-extra-checks/1"
    assert ec["warnOnly"] is True and ec["participationInP6Gate"] is False
    # 干净类别清单须与 counts 中实际为 0 的类别一致（新布线若引入告警如实呈现，不写死 ==0）
    assert sorted(ec["knownCleanCategories"]) == sorted(k for k, v in ec["counts"].items() if v == 0)
    facts = json.loads(_text("evidence/hs_bga/facts.json"))
    assert facts["extraChecks"]["counts"] == ec["counts"]
    assert facts["extraChecks"]["warnOnly"] is True
    assert facts["extraChecks"]["participationInP6Gate"] is False
    assert "G21" in _text("ACCEPTANCE.md")


def test_stage3_multimodel_coverage_guard():
    cov = json.loads(_text("evidence/multimodel_coverage.json"))
    assert cov["schema"] == "multimodel-coverage/1"
    rows = cov["rows"]
    assert len(rows) == 8
    official = [r for r in rows if r["gateway_type"] == "official"]
    aggregator = [r for r in rows if r["gateway_type"] == "aggregator"]
    assert (len(official), len(aggregator)) == (4, 4)
    for r in rows:
        for k in ("version_sha", "sample_id", "gateway_type", "model_id", "same_task_rerun"):
            assert k in r, (r.get("target_id"), k)
        assert r["status"] in ("PASS", "FAIL", "PENDING_STAGE4_RERUN", "NOT_PROVIDED")
        if r["status"] in ("PENDING_STAGE4_RERUN", "NOT_PROVIDED"):
            # 未实测的行绝不能声称同题复跑或挂证据目录
            assert r["same_task_rerun"] is False and r["evidence_dir"] is None
        if r["status"] == "PASS":
            assert r["same_task_rerun"] is True and r["evidence_dir"]
            meta = json.loads(
                (ROOT / r["evidence_dir"] / "run_meta.json").read_text(encoding="utf-8"))
            assert meta["version_sha"] == r["version_sha"] == cov["version_sha_base"]
    md = _text("evidence/MULTIMODEL_COVERAGE.md")
    for r in rows:
        assert r["model_id"] in md
