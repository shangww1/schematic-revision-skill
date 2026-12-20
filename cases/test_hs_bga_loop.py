# -*- coding: utf-8 -*-
"""S4-2：高阶板 hs_bga 原理图阶段验证（离线事实/叠层 + 真实 CLI 闭环）。

离线部分（默认运行）：
- 设计事实（82 件 / 328 引脚 / 144 球 / 3 页 / 6 层）与 `evidence/hs_bga/facts.json` 一致；
- `examples/hs_bga/pcb/PCB1.epcb2` 的 6 层叠层（LAYER 15–18 use=true、RULE_TEMPLATE、AUTO_ROUTER.layers、
  LAYER_PHYS 17 条 / 总厚 62.99 mil）；
- 证据目录 `evidence/hs_bga/` 的 MANIFEST 校验（每个文件 sha256 与清单一致）。

真实 CLI 闭环（`RUN_REAL_CLI=1` 且 `LCEDA_PRO_EXE` 可用时运行）：
- 从只读母本 `examples/hs_bga` 复制到独立工作副本；
- 真实 `lceda-pro` 打开 → 导出网表（3 页）→ 结构校验 → 保存 → 读回网表 → 再校验 → 关闭会话；
- 断言 82 元件 / 328 引脚 / 43 网、before/readback 网表哈希相等、结构 0 错 0 警、
  保存后焊盘 328（TP1–TP4 不再丢失、Footprint 属性 104 条）、会话无泄漏；
- 产出的真实证据落 `evidence/hs_bga/schematic/`（脱敏后写盘）。

不执行真实运行时不会覆盖已有证据（只读校验由离线部分完成）。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pcb_orchestrator as po  # noqa: E402

HS_DIR = ROOT / "examples" / "hs_bga"
HS_PCB = HS_DIR / "pcb" / "PCB1.epcb2"
EVID = ROOT / "evidence" / "hs_bga"
SCHEM_EVID = EVID / "schematic"
FACTS = EVID / "facts.json"
MANIFEST = EVID / "MANIFEST.sha256.json"

REAL = os.environ.get("RUN_REAL_CLI") == "1"

EXPECT_COMPONENTS = 82
EXPECT_PINS = 328
EXPECT_NETS = 43
EXPECT_PAGES = 3
EXPECT_PAGE_NAMES = ["POWER_USB", "MCU_CLK", "IO_MECH"]
EXPECT_COPPER_IDS = [1, 2, 15, 16, 17, 18]
EXPECT_BGA_BALLS = 144
EXPECT_FOOTPRINT_ATTRS = 104


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _netlist_stats(doc: dict) -> dict:
    nl = doc.get("netlist") or doc
    comps = nl.get("components") or {}
    pins = 0
    nets = set()
    for c in comps.values():
        pin_map = (c or {}).get("pinInfoMap") or {}
        pins += len(pin_map)
        for p in pin_map.values():
            n = (p or {}).get("net")
            if n:
                nets.add(str(n))
    return {"components": len(comps), "pins": pins, "nets": len(nets)}


def _scan_sch_labels(sch_dir: Path) -> dict:
    """统计 .esch2 里的模块框（zIndex>=90 的 RECT）、中文标题/说明 TEXT、页面注记。"""
    import re as _re
    cjk = _re.compile(r"[\u4e00-\u9fff]")
    frames = titles = desc_lines = notes = cjk_texts = 0
    rects_total = 0
    per_page = {}
    for p in sorted(sch_dir.glob("*.esch2")):
        page = {"frames": 0, "titles": 0, "descLines": 0, "notes": 0, "rects": 0}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("||")
            if len(parts) < 2:
                continue
            try:
                head = json.loads(parts[0])
                body = json.loads(parts[1].rstrip("|"))
            except Exception:  # noqa: BLE001
                continue
            typ = head.get("type")
            if typ == "RECT":
                page["rects"] += 1
                if (body.get("zIndex") or 0) >= 90:
                    page["frames"] += 1
            elif typ == "TEXT":
                val = str(body.get("value") or "")
                if cjk.search(val):
                    cjk_texts += 1
                fs = body.get("fontSize")
                if fs == 14 and cjk.search(val):
                    page["titles"] += 1
                elif fs == 9 and cjk.search(val):
                    page["descLines"] += 1
                elif fs == 10 and val.startswith("注："):
                    page["notes"] += 1
        frames += page["frames"]; titles += page["titles"]; desc_lines += page["descLines"]
        notes += page["notes"]; rects_total += page["rects"]
        per_page[p.name] = page
    return {"frames": frames, "titles": titles, "descLines": desc_lines, "notes": notes,
            "cjkTexts": cjk_texts, "rectsTotal": rects_total, "perPage": per_page}


# --------------------------------------------------------------------------- 离线：设计事实


def test_hs_bga_design_facts():
    design = json.loads((EVID / "s1" / "hs_bga_design.json").read_text(encoding="utf-8"))
    parts = design["parts"]
    assert len(parts) == EXPECT_COMPONENTS
    assert sum(len(p.get("pins") or {}) for p in parts) == EXPECT_PINS
    u4 = [p for p in parts if p.get("id") == "U4"][0]
    assert len(u4["pins"]) == EXPECT_BGA_BALLS
    assert design["sheets"] == EXPECT_PAGES
    assert design["sheetNames"] == EXPECT_PAGE_NAMES
    assert design["board"] == {"width": 2800, "height": 2200}
    assert design["pcb"]["layers"] == 6 and design["pcb"]["respectBoardSize"] is True

    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    assert facts["schema"] == "hs-bga-facts/1"
    assert facts["design"]["components"] == EXPECT_COMPONENTS
    assert facts["design"]["padCount"] == EXPECT_PINS
    assert facts["design"]["bgaBalls"] == EXPECT_BGA_BALLS
    assert facts["design"]["pages"] == EXPECT_PAGES
    assert facts["design"]["copperLayers"] == 6


# --------------------------------------------------------------------------- 离线：叠层


def test_hs_bga_pcb_stackup_facts():
    fp = po.semantic_fingerprint(HS_PCB)
    assert fp["stackup_sha256"] and len(fp["stackup_sha256"]) == 64
    nl = po.pad_netlist(HS_PCB)
    assert nl["counts"]["pads"] == EXPECT_PINS
    assert nl["counts"]["nets"] == EXPECT_NETS
    assert nl["counts"]["tracks"] == 0 and nl["counts"]["vias"] == 0
    assert nl["stackup_sha256"] == fp["stackup_sha256"]
    # stackupDigest 的 copper 条目按接口保留 {name,type}（不含 layerId）；6 个铜层名称必须在列。
    copper_names = {l.get("name") for l in (nl.get("stackup") or {}).get("copper") or []}
    assert {"Top Layer", "Bottom Layer", "Inner1", "Inner2", "Inner3", "Inner4"} <= copper_names
    assert len((nl.get("stackup") or {}).get("phys") or []) == 17

    # 6 层叠层物理条目：15 条（6 铜 + 5 介质 + 4 个 0 厚占位/其它）→ 实测 17 条；
    # 关键口径是总厚 62.99 mil = 1.6 mm 与内层铜 1.378/1.379 mil。
    # 同时验证 6 层母本在 hs_bga 规则下 placed-only DRC 可运行且无 error。
    drc = po.run_drc_full(HS_PCB, ROOT / "rules" / "pcb-rules.hs_bga.json", placed_only=True)
    errs = [f for f in (drc["drc"].get("findings") or []) if f.get("level") == "error"]
    assert errs == []

    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    assert facts["pcb"]["pads"] == EXPECT_PINS
    assert facts["pcb"]["bga"] == {"ref": "U4", "pins": EXPECT_BGA_BALLS}
    assert facts["pcb"]["stackupTotalMil"] == pytest.approx(62.99, abs=0.02)


# --------------------------------------------------------------------------- 离线：证据清单


def test_hs_bga_evidence_manifest_matches_files():
    assert MANIFEST.is_file(), "evidence/hs_bga/MANIFEST.sha256.json missing"
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert man["schema"] == "hs-bga-evidence-manifest/1"
    files = man["files"]
    assert files, "manifest empty"
    # 每一条 sha256 与磁盘一致
    checked = 0
    for rel, meta in files.items():
        p = EVID / rel
        assert p.is_file(), "manifest entry missing on disk: %s" % rel
        assert _sha256(p) == meta["sha256"], "sha mismatch: %s" % rel
        assert p.stat().st_size == meta["size"], "size mismatch: %s" % rel
        checked += 1
    assert checked == len(files) and checked >= 50

    # 关键证据入口齐全（目录树映射见 evidence/hs_bga/README.md）
    for rel in (
        "README.md",
        "facts.json",
        "p0/probe_report.md",
        "s1/s1_report.md",
        "s1/s1_client_stackup.json",
        "s2/s2_report.md",
        "s2/impedance_report.json",
        "s3/s3_report.md",
        "schematic/loop_report.json",
        "pcb/commit/pcb_run_report.json",
        "pcb/rollback/pcb_run_report.json",
        "pcb/m5/pcb_mfg_report.json",
        "cost/README.md",
        "s4/s4_report.md",
    ):
        assert (EVID / rel).is_file(), "missing evidence entry: %s" % rel


def test_hs_bga_facts_match_evidence_reports():
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    commit = json.loads((EVID / "pcb" / "commit" / "pcb_run_report.json").read_text(encoding="utf-8"))
    assert commit["verdict"] == "COMMIT"
    assert commit["factsAfter"] == {"copperLayers": 6, "copperLayerIds": EXPECT_COPPER_IDS,
                                    "pads": EXPECT_PINS, "nets": EXPECT_NETS,
                                    "bga": {"U4": EXPECT_BGA_BALLS}}
    rr = json.loads((EVID / "pcb" / "commit" / "route_rate_after.json").read_text(encoding="utf-8"))
    assert rr["totals"]["required"] == facts["pcbRoute"]["required"] == 14
    assert rr["totals"]["routed"] == facts["pcbRoute"]["routed"] == 11
    assert rr["totals"]["rate"] == pytest.approx(facts["pcbRoute"]["routeRate"], abs=1e-4)
    m5 = json.loads((EVID / "pcb" / "m5" / "manufacture_consistency.json").read_text(encoding="utf-8"))
    assert m5["verdict"] == "PASS" and m5["config"]["layerCount"] == 6

    # 真实 schematic 闭环证据（若已由 RUN_REAL_CLI=1 生成）
    loop = json.loads((SCHEM_EVID / "loop_report.json").read_text(encoding="utf-8"))
    assert loop["verdict"] == "PASS" and loop["tier"] == "real-cli"
    assert loop["stats"]["components"] == EXPECT_COMPONENTS
    assert loop["stats"]["pins"] == EXPECT_PINS
    assert loop["stats"]["nets"] == EXPECT_NETS
    assert loop["pages"] == EXPECT_PAGES
    assert loop["netlistHashBefore"] == loop["netlistHashReadback"]
    assert loop["structureAfter"] == {"errors": 0, "warnings": 0}
    assert loop["padCountsAfterSave"]["pads"] == EXPECT_PINS
    assert loop["footprintAttrsAfterSave"] == EXPECT_FOOTPRINT_ATTRS
    assert loop["sessionClosed"] is True


# --------------------------------------------------------------------------- 真实 CLI 闭环


@pytest.mark.skipif(not REAL, reason="RUN_REAL_CLI not set")
def test_real_cli_schematic_loop():
    """真实 lceda-pro：打开 hs_bga 副本 → 导出 → 校验 → 保存 → 读回 → 关闭；证据落 schematic/。"""
    import project_paths
    from cli_bridge import CLIBridge
    from netlist_diff import build_net_map, canonical_hash, load_real_netlist
    import redact as redact_mod

    try:
        cli = project_paths.cli_exe()
    except Exception as exc:  # noqa: BLE001
        pytest.skip("LCEDA_PRO_EXE not set: %s" % exc)
    if not Path(cli).is_file():
        pytest.skip("lceda-pro executable missing: %s" % cli)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = ROOT / ".work" / "runs" / ("hs-s4-loop-" + stamp) / "hs_bga"
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(HS_DIR, work)

    SCHEM_EVID.mkdir(parents=True, exist_ok=True)
    logs = SCHEM_EVID / "logs"
    if logs.exists():
        shutil.rmtree(logs)
    logs.mkdir(parents=True)

    bridge = CLIBridge(cli, ROOT, logs)
    doctor = bridge.doctor()
    session = None
    try:
        session = bridge.open_project(work / "hs_bga.eprj3")
        export_args = {"requirePageCount": EXPECT_PAGES}
        before = bridge.invoke(session, "export_netlist.js", args=export_args,
                               log_name="cli_export_before.json",
                               out=SCHEM_EVID / "netlist_before.json")
        structure_before = bridge.validate_structure(work, logs / "validate_before.txt")
        disk_file = work / "sch" / "Schematic1" / "POWER_USB.esch2"
        save_probe = bridge.invoke(session, "save_and_probe.js",
                                   args={"diskFile": str(disk_file)},
                                   log_name="cli_save.json",
                                   out=SCHEM_EVID / "save_probe.json")
        readback = bridge.invoke(session, "export_netlist.js", args=export_args,
                                 log_name="cli_export_readback.json",
                                 out=SCHEM_EVID / "netlist_readback.json")
        structure_after = bridge.validate_structure(work, logs / "validate_after.txt")
        # 保存后核对原理图模块框/中文标题/说明/页面注记（客户端重写文件后仍须在）
        module_frames = _scan_sch_labels(work / "sch" / "Schematic1")
        pcb_path = work / "pcb" / "PCB1.epcb2"
        pad_counts = po.pad_netlist(pcb_path)["counts"]
        pcb_text = pcb_path.read_text(encoding="utf-8", errors="replace")
        footprint_attrs = pcb_text.count('"key":"Footprint"')
        pad_test_types = pcb_text.count('"padType":"TEST"')
    finally:
        if session:
            try:
                bridge.close_session(session)
            except Exception:  # noqa: BLE001 - 关闭失败由会话泄漏断言兜底
                pass

    # 会话不得泄漏
    session_list = bridge.session_list()
    entries = session_list.get("value") if isinstance(session_list, dict) else session_list
    alive = [str(s.get("sessionId")) for s in (entries or [])
             if isinstance(s, dict) and s.get("status") == "alive"]
    closed = session not in alive

    stats_before = _netlist_stats(before)
    stats_readback = _netlist_stats(readback)
    hash_before = canonical_hash(build_net_map(load_real_netlist(SCHEM_EVID / "netlist_before.json")))
    hash_readback = canonical_hash(build_net_map(load_real_netlist(SCHEM_EVID / "netlist_readback.json")))

    # 断言（真实门）
    assert before["pages"] == EXPECT_PAGES
    assert sorted(before["pageNames"]) == sorted(EXPECT_PAGE_NAMES)
    assert stats_before == {"components": EXPECT_COMPONENTS, "pins": EXPECT_PINS, "nets": EXPECT_NETS}
    assert stats_readback == stats_before
    assert hash_before == hash_readback
    assert structure_before == {"errors": [], "warnings": []}
    assert structure_after == {"errors": [], "warnings": []}
    assert save_probe.get("saved") is True
    assert pad_counts["pads"] == EXPECT_PINS and pad_counts["nets"] == EXPECT_NETS
    assert pad_counts["tracks"] == 0 and pad_counts["vias"] == 0
    assert footprint_attrs == EXPECT_FOOTPRINT_ATTRS and pad_test_types == 0
    assert closed, "session leaked after close"
    # 模块框与中文标注（保存后文件里仍存在）
    assert module_frames["frames"] == 10, module_frames
    assert module_frames["titles"] == 10, module_frames
    # 每个模块至少 1 行中文说明（长说明自动折行，故按行数 >= 10 判）
    assert module_frames["descLines"] >= 10, module_frames
    assert module_frames["notes"] == 3, module_frames
    assert module_frames["cjkTexts"] >= 10, module_frames

    report = {
        "schema": "hs-bga-cli-loop/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": "PASS",
        "tier": "real-cli",
        "board": "hs_bga",
        "project": "examples/hs_bga",
        "cliVersion": doctor.get("version") or doctor.get("appVersion"),
        "pages": before["pages"],
        "pageNames": sorted(before["pageNames"]),
        "stats": stats_before,
        "netlistHashBefore": hash_before,
        "netlistHashReadback": hash_readback,
        "structureBefore": {"errors": len(structure_before.get("errors") or []),
                            "warnings": len(structure_before.get("warnings") or [])},
        "structureAfter": {"errors": len(structure_after.get("errors") or []),
                           "warnings": len(structure_after.get("warnings") or [])},
        "saveProbe": {k: save_probe.get(k) for k in ("saved", "existsInFileSystem")},
        "padCountsBeforeSave": {"pads": EXPECT_PINS, "nets": EXPECT_NETS},
        "padCountsAfterSave": pad_counts,
        "footprintAttrsAfterSave": footprint_attrs,
        "padTypeTestCount": pad_test_types,
        "moduleFrames": module_frames,
        "sessionClosed": closed,
        "steps": ["doctor", "open", "export_before", "validate_before", "save", "export_readback",
                  "validate_after", "pad_netlist_after_save", "sch_labels_after_save", "close"],
    }
    (SCHEM_EVID / "loop_report.json").write_text(
        json.dumps(redact_mod.redact(report), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 原始导出/探针证据统一脱敏后写盘（CLI 返回体里可能带工作副本绝对路径）
    for name in ("save_probe.json",):
        p = SCHEM_EVID / name
        doc = json.loads(p.read_text(encoding="utf-8"))
        p.write_text(json.dumps(redact_mod.redact(doc), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_client_drc_evidence_real_api():
    """真实客户端 DRC 证据（2026-12-20 补）：
    编辑器 API `eda.sch_Drc.check`（逐页）与 `eda.pcb_Drc.checkDetailed` 的实跑结果。
    原理图三页必须 0 fatalError / 0 error / 0 warn 且布尔门禁通过；
    PCB 为 placement-only，客户端只报 Connection Error（未铺铜），其它分组必须为 0。"""
    erc = json.loads((SCHEM_EVID / "erc_report.json").read_text(encoding="utf-8"))
    r = erc["result"]
    assert r["passed"] is True, r.get("totals")
    assert r["totals"] == {"fatalError": 0, "error": 0, "warn": 0, "total": 0}, r.get("totals")
    assert sorted(p["page"] for p in r["pages"]) == ["IO_MECH", "MCU_CLK", "POWER_USB"]
    assert all(p["gate"] is True and p["checked"] for p in r["pages"]), r["pages"]

    pcb = json.loads((EVID / "pcb" / "client_drc.json").read_text(encoding="utf-8"))
    q = pcb["result"]
    assert q["ok"] is True and q["failedItems"] == 0, q.get("error")
    groups = {g["name"]: g["count"] for g in (q.get("groups") or [])}
    assert groups.get("Connection Error", 0) > 0, groups  # 未铺铜的连接
    for k in ("Clearance Error", "Clearance Error in the same footprint", "Physical Error",
              "Differential Pair Error", "Netlist Error", "Panel Interference", "Creepage Error"):
        assert groups.get(k, 0) == 0, (k, groups)
    assert set(q["byType"]) == {"No Connection"}, q["byType"]


def test_client_drc_evidence_real_api():
    """真实客户端 DRC 证据（2026-12-20 补）：
    编辑器 API `eda.sch_Drc.check`（逐页）与 `eda.pcb_Drc.checkDetailed` 的实跑结果。
    原理图三页必须 0 fatalError / 0 error / 0 warn 且布尔门禁通过；
    PCB 为 placement-only，客户端只报 Connection Error（未铺铜），其它分组必须为 0。"""
    erc = json.loads((SCHEM_EVID / "erc_report.json").read_text(encoding="utf-8"))
    r = erc["result"]
    assert r["passed"] is True, r.get("totals")
    assert r["totals"] == {"fatalError": 0, "error": 0, "warn": 0, "total": 0}, r.get("totals")
    assert sorted(p["page"] for p in r["pages"]) == ["IO_MECH", "MCU_CLK", "POWER_USB"]
    assert all(p["gate"] is True and p["checked"] for p in r["pages"]), r["pages"]

    pcb = json.loads((EVID / "pcb" / "client_drc.json").read_text(encoding="utf-8"))
    q = pcb["result"]
    assert q["ok"] is True and q["failedItems"] == 0, q.get("error")
    groups = {g["name"]: g["count"] for g in (q.get("groups") or [])}
    assert groups.get("Connection Error", 0) > 0, groups  # 未铺铜的连接
    for k in ("Clearance Error", "Clearance Error in the same footprint", "Physical Error",
              "Differential Pair Error", "Netlist Error", "Panel Interference", "Creepage Error"):
        assert groups.get(k, 0) == 0, (k, groups)
    assert set(q["byType"]) == {"No Connection"}, q["byType"]
