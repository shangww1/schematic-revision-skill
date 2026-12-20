# -*- coding: utf-8 -*-
"""S3 验收：高阶板 hs_bga 的 PCB 阶段（6 层 / 144 球 BGA / 高速关键网）。

覆盖：
- S3-1 编排配置驱动：profile 关键网解析、props 构造（layers 对象形状）、无板级硬编码；
- S3-2 BGA 扇出确定性计划：144 球网格、8 关键球 8/8 可逃逸、注入后网表 digest 不变且 placed-only DRC 干净；
- S3-3 门禁：evaluate_p5/p6/p7/p10 的 expect 与叠层摘要判据（正/负对照）；
- S3-4 M5 六层参数化：内层 Gerber 扩展名/头映射（见 pcb_cases/test_pcb_m5_mfg.py 的 6 层负对照）；
- S3-6 内层 use 标志被破坏 → 叠层摘要变化 → P7 判不过 → 字节级恢复后 sha/叠层摘要相等；
- S3-7 证据一致性：commit / rollback / m5 报告的关键字段。
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pcb_orchestrator as po  # noqa: E402

HS_PCB = ROOT / "examples" / "hs_bga" / "pcb" / "PCB1.epcb2"
PROFILE = ROOT / "rules" / "board-profile.hs_bga.json"
RULES = ROOT / "rules" / "pcb-rules.hs_bga.json"
EVID = ROOT / "evidence" / "hs_bga" / "pcb"
KEY_NETS = ["USB_DP", "USB_DN", "SD_CLK", "SD_CMD", "SD_D0", "SD_D1", "QSPI_CLK", "QSPI_CS"]


def _node() -> str:
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node not on PATH")
    return exe


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


# --------------------------------------------------------------------------- S3-1


def test_profile_and_key_nets_resolution():
    prof = po.load_profile(PROFILE)
    assert prof["key_nets"] == KEY_NETS
    assert prof["rules"] == "rules/pcb-rules.hs_bga.json"
    assert prof["expect"]["copper_layers"] == 6 and prof["expect"]["bga"] == {"ref": "U4", "pins": 144}

    board = {"nets": ["GND", "3V3", "USB_DP", "USB_DN", "SD_CLK", "MISC", "CC1"]}
    # 显式 > profile > constraints > 通用兜底
    assert po.resolve_key_nets(board, key_nets=["USB_DP"]) == ["USB_DP"]
    assert po.resolve_key_nets(board, profile={"key_nets": ["SD_CLK"]}) == ["SD_CLK"]
    cons = {"net_classes": [{"nets": ["USB_DP", "USB_DN"]}], "diff_pairs": []}
    assert po.resolve_key_nets(board, constraints=cons) == ["USB_DP", "USB_DN"]
    fallback = po.resolve_key_nets(board)
    assert fallback and "GND" not in fallback and "3V3" not in fallback, fallback
    with pytest.raises(ValueError):
        po.resolve_key_nets(board, key_nets=["NOT_A_NET"])
    with pytest.raises(ValueError):
        po.resolve_key_nets({"nets": ["GND", "3V3"]})


def test_props_from_key_nets_profile_and_layers_shape():
    board = {"nets": ["GND", "3V3", "USB_DP", "USB_DN"]}
    prof = po.load_profile(PROFILE)
    props = po.props_from_key_nets(board, ["USB_DP", "USB_DN"], width=8, priority=60, name="HS_KEY",
                                   layers=prof.get("layers"))
    ec = props["engineConfig"]
    assert ec["classes"] == [{"name": "HS_KEY", "nets": ["USB_DP", "USB_DN"], "width": 8, "priority": 60}]
    assert set(ec["skipNets"]) == {"GND", "3V3"}
    assert "layers" not in ec or ec["layers"] is None or all(isinstance(x, dict) for x in ec["layers"])
    props2 = po.props_from_key_nets(board, ["USB_DP"], layers=[1, 15, 16, 17, 18, 2])
    # 2026-12-19 客户端实测：layers[].dir 只接受 'H'/'V'/null（"ANY" 会 INVALID_PARAM），这里改断言 null
    assert props2["engineConfig"]["layers"][0] == {"id": 1, "dir": None}
    assert [x["id"] for x in props2["engineConfig"]["layers"]] == [1, 15, 16, 17, 18, 2]
    # 模块里不再有 INA199 关键网的硬编码默认值
    src = (ROOT / "src" / "pcb_orchestrator.py").read_text(encoding="utf-8")
    assert "KEY_NETS_DEFAULT" not in src and "SENSE_IN_N" not in src


def test_board_facts_and_dry_run_profile(tmp_path):
    facts = po.board_facts(HS_PCB, expect=po.load_profile(PROFILE)["expect"])
    assert facts["copperLayers"] == 6 and facts["copperLayerIds"] == [1, 2, 15, 16, 17, 18]
    assert facts["pads"] == 328 and facts["nets"] == 45 and facts["bga"] == {"U4": 144}

    board_dir = tmp_path / "hs_bga"
    shutil.copytree(ROOT / "examples" / "hs_bga", board_dir)
    rep = po.run_pcb_route(None, board_dir, None, evidence_dir=tmp_path / "ev", dry_run=True, profile=PROFILE)
    assert rep["verdict"] == "DRY_RUN" and rep["keyNets"] == KEY_NETS
    assert rep["P5"] is None and rep["P6"] is None and rep["P7"] is None and rep["P10"] is None
    assert rep["fanout"]["escaped"] == 8 and rep["fanout"]["viasNeeded"] == 6
    warned = (tmp_path / "ev" / "translation.json").read_text(encoding="utf-8")
    assert "constraints=None" in warned


# --------------------------------------------------------------------------- S3-2


def _run_fanout(*args: str) -> dict:
    proc = subprocess.run([_node(), str(ROOT / "scripts" / "pcb_bga_fanout_plan.js"), *args],
                          cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert proc.returncode == 0, proc.stderr[-600:]
    return json.loads(proc.stdout)


def test_bga_fanout_plan_deterministic_and_inject(tmp_path):
    plan = _run_fanout("--pcb", str(HS_PCB), "--ref", "U4", "--nets", ",".join(KEY_NETS))
    assert plan["ok"] is True
    assert plan["ballCount"] == 144 and plan["grid"] == {"cols": 12, "rows": 12, "pitchX": 31.5, "pitchY": 31.5}
    assert plan["outerBallCount"] == 44 and plan["innerBallCount"] == 100
    assert plan["keyBallCount"] == 8 and plan["innerKeyBallCount"] == 6
    assert plan["escapedCount"] == 8 and plan["keyNetsUnsupported"] == []
    assert set(plan["keyNetsSupported"]) == set(KEY_NETS)
    # 每个内圈关键球有站点 + 净距 ≥ clearance；外圈球 direct
    for b in plan["balls"]:
        if b["depth"] == 0:
            assert b["escape"] == "direct" and b["site"] is None
        else:
            assert b["escape"] == "via" and len(b["site"]) == 2
            assert b["clearanceMil"] >= 3.94
    # 确定性：两次输出相同（时间戳字段除外）
    plan2 = _run_fanout("--pcb", str(HS_PCB), "--ref", "U4", "--nets", ",".join(KEY_NETS))
    strip = lambda d: {k: v for k, v in d.items() if k != "generatedAt"}
    assert strip(plan) == strip(plan2)

    # 注入到临时副本：6 短桩 + 6 过孔；焊盘级网表 digest 不变；placed-only DRC 无新增错误
    work = tmp_path / "hs"
    shutil.copytree(ROOT / "examples" / "hs_bga", work)
    pcb = work / "pcb" / "PCB1.epcb2"
    before_digest = po.pad_netlist(HS_PCB)["digest"]
    inj = _run_fanout("--pcb", str(pcb), "--ref", "U4", "--nets", ",".join(KEY_NETS), "--inject", str(pcb))
    assert inj["inject"]["stubs"] == 6 and inj["inject"]["vias"] == 6
    nl = po.pad_netlist(pcb)
    assert nl["digest"] == before_digest
    assert nl["counts"]["tracks"] == 6 and nl["counts"]["vias"] == 6 and nl["counts"]["pads"] == 328
    drc = po.run_drc_full(pcb, RULES, placed_only=True)
    errs = [f for f in (drc["drc"].get("findings") or []) if f.get("level") == "error"]
    assert errs == [], errs[:5]
    # examples 母本未被注入
    assert po.pad_netlist(HS_PCB)["counts"]["tracks"] == 0


# --------------------------------------------------------------------------- S3-3


def test_gates_expect_positive_and_negative():
    facts_ok = {"copperLayers": 6, "pads": 328, "bga": {"U4": 144}}
    exp = po.load_profile(PROFILE)["expect"]
    rate = {"totals": {"required": 14, "routed": 11, "rate": 0.7857, "unroutedNets": ["QSPI_CS"]},
            "nets": [{"net": "USB_DP", "present": True, "required": 1, "routed": 1, "rate": 1.0}]}
    job = {"state": "completed", "partial": False}
    assert po.evaluate_p5(rate, job, facts=facts_ok, expect=exp)["P5"]["passed"] is True
    # 铜层数不符 / BGA 焊盘数不符 → 拦
    assert po.evaluate_p5(rate, job, facts={"copperLayers": 2, "bga": {"U4": 144}}, expect=exp)["P5"]["passed"] is False
    assert po.evaluate_p5(rate, job, facts={"copperLayers": 6, "bga": {"U4": 100}}, expect=exp)["P5"]["passed"] is False

    dig = "a" * 64
    drc_b = {"total": 44, "counts": {"D004": 43, "D006": 1}, "levels": {"D004": "error", "D006": "warn"}}
    drc_a = {"total": 36, "counts": {"D004": 35, "D006": 1}, "levels": {"D004": "error", "D006": "warn"}}
    r = po.evaluate_p6(drc_b, drc_a, {"digest": dig}, {"digest": dig},
                       facts_before=facts_ok, facts_after=facts_ok, expect=exp)
    assert r["P6"]["passed"] is True
    bad = {"copperLayers": 6, "pads": 324, "bga": {"U4": 144}}
    r2 = po.evaluate_p6(drc_b, drc_a, {"digest": dig}, {"digest": dig},
                        facts_before=facts_ok, facts_after=bad, expect=exp)
    assert r2["P6"]["passed"] is False and any("焊盘数" in x for x in r2["P6"]["detail"]["reasons"])

    cfg = {"material": "FR4", "thickness_mm": 1.6, "smtStandard": "economy"}
    def dfm(item17):
        return {"config": cfg, "summary": {"total": 25, "success": 24, "warning": 0, "error": 1, "skip": 0},
                "items": [{"number": 17, "result": item17, "actualValue": "x", "violations_count": 0 if item17 == "success" else 1},
                          {"number": 7, "result": "error", "violations_count": 1}]}
    assert po.evaluate_p10(dfm("success"), dfm("success"), expect=exp)["P10"]["passed"] is True
    bad10 = po.evaluate_p10(dfm("success"), dfm("error"), expect=exp)
    assert bad10["P10"]["passed"] is False and bad10["P10"]["detail"]["bgaCheck"]["after"] == "error"


def test_p7_stackup_digest_and_inner_layer_damage(tmp_path):
    """S3-6：内层 use 标志被破坏 → 叠层摘要变化 → P7 不通过；字节级恢复后 sha/叠层摘要相等 → P7 通过。"""
    src_gz = EVID / "commit" / "before.epcb2.gz"
    if not src_gz.is_file():
        pytest.skip("commit evidence missing")
    orig = tmp_path / "before.epcb2"
    orig.write_bytes(gzip.decompress(src_gz.read_bytes()))
    work = tmp_path / "work.epcb2"
    shutil.copyfile(orig, work)

    fp_before = po.semantic_fingerprint(work)
    assert fp_before["stackup_sha256"] and len(fp_before["stackup_sha256"]) == 64

    # 破坏：把 Inner2（layerId=16）的 use 标志翻成 false（模拟改版损坏叠层）
    txt = work.read_text(encoding="utf-8")
    changed = 0
    out = []
    for line in txt.splitlines():
        if '"type":"LAYER"' in line and '"layerId":16' in line and '"use":true' in line:
            line = line.replace('"use":true', '"use":false', 1)
            changed += 1
        out.append(line)
    assert changed == 1, "应恰好破坏一条内层 LAYER 记录"
    work.write_text("\n".join(out) + "\n", encoding="utf-8")

    fp_damaged = po.semantic_fingerprint(work)
    assert fp_damaged["stackup_sha256"] != fp_before["stackup_sha256"]
    rec = {"performed": True, "rollback_ok": False, "method": "byte-level restore"}
    bad = po.evaluate_p7(fp_before, fp_damaged, rec)
    assert bad["P7"]["passed"] is False
    # 即便语义/字节指纹被伪造为相等，叠层摘要不一致也必须拦
    fake = dict(fp_before, stackup_sha256=fp_damaged["stackup_sha256"])
    assert po.evaluate_p7(fp_before, fake, {"performed": True, "rollback_ok": True,
                                            "method": "byte-level restore"})["P7"]["passed"] is False

    # 字节级恢复（before 副本覆盖）→ sha + 叠层摘要都回到 before → P7 通过
    rr = po.restore_from_copy(work, orig)
    assert rr["sha_equal"] is True
    fp_restored = po.semantic_fingerprint(work)
    assert fp_restored["file_sha256"] == fp_before["file_sha256"]
    assert fp_restored["stackup_sha256"] == fp_before["stackup_sha256"]
    ok = po.evaluate_p7(fp_before, fp_restored, {"performed": True, "rollback_ok": True,
                                                 "method": "byte-level restore"})
    assert ok["P7"]["passed"] is True


# --------------------------------------------------------------------------- S3-5 / S3-4


def test_hs_bga_rules_file_and_drc_cleanup():
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    assert rules["board"]["layers"] == 6 and rules["board"]["thickness_mm"] == 1.6
    r1 = rules["rules"]["R1"]
    assert {"USB_DP", "USB_DN", "SD_CLK", "QSPI_CLK"} <= set(r1["high_dit"])
    r5 = rules["rules"]["R5"]
    assert r5["clearance_mil"] == 3.94 and r5["min_track_mil"] == 3.75
    assert rules["rules"]["R4"]["groups"] == []

    # 圆焊盘几何：hs_bga 母本（BGA 球间距 15.7 mil 净空）在 HS 规则下 placed-only DRC 应 0 error
    # （旧方形包围盒会对 BGA 球阵/走线给出系统性误报）
    drc = po.run_drc_full(HS_PCB, RULES, placed_only=True)
    errs = [f for f in (drc["drc"].get("findings") or []) if f.get("level") == "error"]
    assert errs == [], errs[:5]


def test_m5_six_layer_evidence():
    doc = json.loads((EVID / "m5" / "manufacture_consistency.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == "PASS", doc["summary"]
    assert all(doc["checks"][k]["passed"] for k in ("L1", "L2", "L3", "L4"))
    assert doc["config"]["layerCount"] == 6
    l2 = doc["checks"]["L2"]["detail"]
    assert l2["copperLayers"] == [1, 2, 15, 16, 17, 18] and l2["copperLayerCount"] == 6
    assert {15, 16, 17, 18} <= set(l2["expectedLayers"]) <= set(l2["presentLayers"]) | {56}
    files = {f["layerId"]: f for f in l2["files"]}
    for lid in (15, 16, 17, 18):
        assert files[lid]["hasContent"] is True
    nc = json.loads((EVID / "m5" / "negative_control.json").read_text(encoding="utf-8"))
    assert len(nc["cases"]) == 17 and nc["allBlocked"] is True and nc["allAsExpected"] is True


def test_commit_and_rollback_evidence_consistent():
    c = json.loads((EVID / "commit" / "pcb_run_report.json").read_text(encoding="utf-8"))
    assert c["verdict"] == "COMMIT"
    assert c["P5"]["passed"] is True and c["P6"]["passed"] is True and c["P10"]["passed"] is True
    assert c["P7"]["passed"] is None and c["P7"]["detail"]["status"] == "not_exercised"
    assert c["factsBefore"] == c["factsAfter"] == {"copperLayers": 6, "copperLayerIds": [1, 2, 15, 16, 17, 18],
                                                   "pads": 328, "nets": 45, "bga": {"U4": 144}}
    st = [s["state"] for s in c["states"]]
    for need in ("FANOUT", "LOAD", "PROPS", "BEFORE", "OPEN", "GROUP", "START", "POLL",
                 "COMMIT", "SAVE", "VERIFY_DISK", "REVIEW", "POSTCHECK", "EVAL", "EVIDENCE", "CLEANUP"):
        assert need in st, need
    assert c["keyNets"] == KEY_NETS
    assert c["P10"]["detail"]["bgaCheck"]["after"] == "success"
    # 2026-12-20 B 批次：去耦 20 对（C6–C23/C32/C33）全部 ≤200 mil，R3 告警 0
    rv = json.loads((EVID / "commit" / "review_after.json").read_text(encoding="utf-8"))
    assert rv["rules"]["R3"]["status"] == "pass" and rv["rules"]["R3"]["violations_count"] == 0
    rr = json.loads((EVID / "commit" / "route_rate_after.json").read_text(encoding="utf-8"))
    assert rr["totals"]["required"] == 14 and rr["totals"]["routed"] == 11
    assert rr["totals"]["rate"] == pytest.approx(0.7857, abs=1e-4)
    fan = json.loads((EVID / "commit" / "fanout_plan.json").read_text(encoding="utf-8"))
    assert fan["inject"]["stubs"] == 6 and fan["inject"]["vias"] == 6

    r = json.loads((EVID / "rollback" / "pcb_run_report.json").read_text(encoding="utf-8"))
    assert r["verdict"] == "ROLLBACK" and r["forcedRollback"] is True
    assert r["P7"]["passed"] is True and r["P7"]["detail"]["performed"] is True
    roll = json.loads((EVID / "rollback" / "rollback.json").read_text(encoding="utf-8"))
    assert roll["performed"] is True and roll["sha_equal"] is True and roll["semantic_equal"] is True
    assert roll["before_sha256"] == roll["restored_sha256"]
    # 字节级恢复后叠层摘要也相等
    assert r["P7"]["detail"]["stackupShaBefore"] == r["P7"]["detail"]["stackupShaAfter"]


def test_hs_bga_evidence_files_exist():
    for rel in ("commit/pcb_run_report.json", "commit/postcheck.json", "commit/fanout_plan.json",
                "commit/disk_persistence.json", "commit/dfm_before.json", "commit/dfm_after.json",
                "commit/drc_before.json", "commit/drc_after.json", "commit/netlist_before.json",
                "commit/netlist_after.json", "rollback/pcb_run_report.json", "rollback/rollback.json",
                "m5/pcb_mfg_report.json", "m5/manufacture_consistency.json",
                "m5/negative_control.json", "m5/manufacture/gerber.zip"):
        p = EVID / rel
        assert p.is_file() and p.stat().st_size > 0, rel
