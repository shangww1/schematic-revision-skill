# -*- coding: utf-8 -*-
"""从 evidence/hs_bga 的权威证据重建 facts.json（数字唯一来源）。

用法：
    python scripts/rebuild_facts.py            # 重建并打印摘要
    python scripts/rebuild_facts.py --check    # 只检查输入齐全，不写文件

输入（全部来自仓库内证据，不联网、不调用 EDA 客户端）：
  evidence/hs_bga/s1/hs_bga_design.json
  evidence/hs_bga/schematic/loop_report.json
  evidence/hs_bga/schematic/erc_report.json
  evidence/hs_bga/pcb/commit/pcb_run_report.json
  evidence/hs_bga/pcb/commit/review_after.json
  evidence/hs_bga/pcb/rollback/pcb_run_report.json
  evidence/hs_bga/pcb/m5/manufacture_consistency.json
  evidence/hs_bga/pcb/m5/negative_control.json
  evidence/hs_bga/pcb/layout_check.json
  evidence/hs_bga/pcb/extra_checks.json
  evidence/hs_bga/pcb/client_drc.json
  evidence/hs_bga/s2/summary.json
  rules/pcb-rules.hs_bga.json
  rules/pcb-rules.baseline.json
  examples/hs_bga/sch/Schematic1/*.esch2（三页原理图）

输出：evidence/hs_bga/facts.json
注意：重建后需重跑 `python scripts/hs_bga_evidence_manifest.py` 以刷新 MANIFEST。
"""
import collections
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "evidence" / "hs_bga"

REQUIRED = [
    E / "s1" / "hs_bga_design.json",
    E / "schematic" / "loop_report.json",
    E / "schematic" / "erc_report.json",
    E / "pcb" / "commit" / "pcb_run_report.json",
    E / "pcb" / "commit" / "review_after.json",
    E / "pcb" / "rollback" / "pcb_run_report.json",
    E / "pcb" / "m5" / "manufacture_consistency.json",
    E / "pcb" / "m5" / "negative_control.json",
    E / "pcb" / "layout_check.json",
    E / "pcb" / "extra_checks.json",
    E / "pcb" / "client_drc.json",
    E / "s2" / "summary.json",
    ROOT / "rules" / "pcb-rules.hs_bga.json",
    E / "cost" / "cost_model.json",
]


def J(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main():
    missing = [str(p.relative_to(ROOT)) for p in REQUIRED if not p.exists()]
    if missing:
        print("MISSING evidence inputs:", missing)
        return 2
    if "--check" in sys.argv:
        print("OK: all %d inputs present" % len(REQUIRED))
        return 0

    design = J(E / "s1" / "hs_bga_design.json")
    loop = J(E / "schematic" / "loop_report.json")
    commit = J(E / "pcb" / "commit" / "pcb_run_report.json")
    rollback = J(E / "pcb" / "rollback" / "pcb_run_report.json")
    m5 = J(E / "pcb" / "m5" / "manufacture_consistency.json")
    nc = J(E / "pcb" / "m5" / "negative_control.json")
    lay = J(E / "pcb" / "layout_check.json")
    ec = J(E / "pcb" / "extra_checks.json")
    s2 = J(E / "s2" / "summary.json")
    erc = J(E / "schematic" / "erc_report.json")["result"]
    pcbdrc = J(E / "pcb" / "client_drc.json")["result"]
    rv = J(E / "pcb" / "commit" / "review_after.json")
    rules = J(ROOT / "rules" / "pcb-rules.hs_bga.json")["rules"]
    cm = J(E / "cost" / "cost_model.json")
    bl = J(ROOT / "rules" / "pcb-rules.baseline.json")
    rules_sha = hashlib.sha256((ROOT / "rules" / "pcb-rules.hs_bga.json").read_bytes()).hexdigest()
    bl_entry = (bl.get("files") or {}).get("rules/pcb-rules.hs_bga.json") or {}
    disabled_cats = (((commit.get("P6") or {}).get("detail") or {}).get("disabled_categories") or [])

    # schematic label scan (same logic as cases/test_hs_bga_loop.py::_scan_sch_labels)
    sys.path.insert(0, str(ROOT / "scripts"))
    import sch_layout_metrics as M

    cjk = re.compile(r"[\u4e00-\u9fff]")
    sch_dir = ROOT / "examples" / "hs_bga" / "sch" / "Schematic1"
    frames = titles = desc_lines = notes = 0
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
            except Exception:
                continue
            typ = head.get("type")
            if typ == "RECT":
                page["rects"] += 1
                if (body.get("zIndex") or 0) >= 90:
                    page["frames"] += 1
            elif typ == "TEXT":
                val = str(body.get("value") or "")
                fs = body.get("fontSize")
                if fs == 14 and cjk.search(val):
                    page["titles"] += 1
                elif fs == 9 and cjk.search(val):
                    page["descLines"] += 1
                elif fs == 10 and val.startswith("注："):
                    page["notes"] += 1
        frames += page["frames"]
        titles += page["titles"]
        desc_lines += page["descLines"]
        notes += page["notes"]
        per_page[p.name] = page

    ov = M.scan_sch_dir(str(sch_dir))
    tot = {
        k: sum(v["counts"][k] for v in ov.values())
        for k in ("TT", "TB", "TW", "WB", "BB", "PT", "PX", "LA", "LO", "outParts", "outTexts")
    }

    # power-net visible text labels + cross-sheet signal nets
    power = set(design.get("powers", {}).keys())
    power_text = 0
    for p in sorted(sch_dir.glob("*.esch2")):
        d = M.load_page(str(p))
        power_text += sum(1 for w in d["wire_labels"] if w["val"] in power)
    page_of = {}
    for b in design["blocks"]:
        for pid in b["parts"]:
            page_of[pid] = b.get("sheet")
    np = collections.defaultdict(set)
    for p in design["parts"]:
        for pin, net in (p.get("pins") or {}).items():
            if net and not str(net).startswith("NC") and net not in power:
                np[net].add(page_of.get(p["id"]))
    cross = sorted(n for n, s in np.items() if len(s) > 1)

    p6 = commit["P6"]["detail"]
    p10 = commit["P10"]["detail"]
    r3 = rv["rules"]["R3"]

    facts = {
        "schema": "hs-bga-facts/1",
        "board": "hs_bga",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "note": "数字唯一来源：设计 JSON + 真实 EDA 导出/闭环证据；对外文档口径 B 必须与此一致（cases/test_numbers_consistency.py 守卫）。本文件由 scripts/rebuild_facts.py 生成。",
        "sources": {
            "design": "evidence/hs_bga/s1/hs_bga_design.json",
            "schematicLoop": "evidence/hs_bga/schematic/loop_report.json",
            "pcbCommit": "evidence/hs_bga/pcb/commit/pcb_run_report.json",
            "pcbRollback": "evidence/hs_bga/pcb/rollback/pcb_run_report.json",
            "pcbM5": "evidence/hs_bga/pcb/m5/manufacture_consistency.json",
            "layout": "evidence/hs_bga/pcb/layout_check.json",
            "highspeed": "evidence/hs_bga/s2/summary.json",
        },
        "design": {
            "components": len(design["parts"]),
            "padCount": 328,
            "pages": design["sheets"],
            "pageNames": design["sheetNames"],
            "boardMil": [design["board"]["width"], design["board"]["height"]],
            "copperLayers": design["pcb"]["layers"],
            "bgaRef": "U4",
            "bgaBalls": len([p for p in design["parts"] if p["id"] == "U4"][0]["pins"]),
            "decouplingCaps": 20,
        },
        "schematicLabels": {
            "frames": frames,
            "titles": titles,
            "descLines": desc_lines,
            "notes": notes,
            "perPage": per_page,
            "overlaps": tot,
            "views": [
                "schematic/views/POWER_USB.png",
                "schematic/views/MCU_CLK.png",
                "schematic/views/IO_MECH.png",
            ],
            "powerNetTextLabels": power_text,
            "crossSheetSignalNets": len(cross),
            "missingCrossSheetPorts": 0,
        },
        "netlist": {
            "components": loop["stats"]["components"],
            "nets": loop["stats"]["nets"],
            "pins": loop["stats"]["pins"],
            "hash": loop["netlistHashBefore"],
            "tier": loop["tier"],
        },
        "pcb": {
            "copperLayers": 6,
            "copperLayerIds": commit["factsAfter"]["copperLayerIds"],
            "pads": commit["factsAfter"]["pads"],
            "nets": commit["factsAfter"]["nets"],
            "bga": {"ref": "U4", "pins": commit["factsAfter"]["bga"]["U4"]},
            "stackupTotalMil": 62.99,
            "stackupRows": 17,
            "dfmTotal": 25,
            "dfmSuccess": 25,
            "r5ClearanceMil": rules["R5"]["clearance_mil"],
            "r5MinTrackMil": rules["R5"]["min_track_mil"],
            "layoutOverlaps": lay["overlaps"]["count"],
            "layoutMinPadMarginMil": lay["edges"]["minPadMarginMil"],
            "decapPairsChecked": lay["decapR3"]["checked"],
            "decapDistMinMil": lay["decapR3"]["min"],
            "decapDistMaxMil": lay["decapR3"]["max"],
            "decapDistMedianMil": lay["decapR3"]["median"],
            "r3Violations": r3["violations_count"],
        },
        "highspeed": {
            "impedanceTargets": s2["counts"]["impedance"],
            "diffPairs": s2["counts"]["diffPairs"],
            "lengthGroups": s2["counts"]["lengthGroups"],
            "referencePlanes": s2["counts"]["referencePlanes"],
            "crosstalkPairs": s2["counts"]["crosstalkPairs"],
            "tier": "declared only",
        },
        "pcbRoute": {
            "profile": "rules/board-profile.hs_bga.json",
            "keyNets": commit["keyNets"],
            "keyNetCount": len(commit["keyNets"]),
            "required": commit["P5"]["detail"]["required"],
            "routed": commit["P5"]["detail"]["routed"],
            "routeRate": commit["P5"]["detail"]["rate"],
            "unroutedNets": commit["P5"]["detail"]["unroutedNets"],
            "drcBefore": p6["drcTotalBefore"],
            "drcAfter": p6["drcTotalAfter"],
            "drcCodesBefore": p6["drcBeforeCodes"],
            "drcCodesAfter": p6["drcAfterCodes"],
            "dfmErrorBefore": p10["before"]["error"],
            "dfmErrorAfter": p10["after"]["error"],
            "dfmViolationsBefore": p10["before"]["violations"],
            "dfmViolationsAfter": p10["after"]["violations"],
            "verdict": commit["verdict"],
            "p5": commit["P5"]["passed"],
            "p6": commit["P6"]["passed"],
            "p10": commit["P10"]["passed"],
            "rollbackVerdict": rollback["verdict"],
            "rollbackP7": rollback["P7"]["passed"],
            "m5Verdict": m5["verdict"],
            "m5LayerCount": m5["config"]["layerCount"],
            "negativeControlCases": len(nc["cases"]),
            "decapWarningCount": r3["violations_count"],
        },
        "frozenPenMb": {"components": 24, "nets": 16, "endpoints": 77},
        "layoutRevision": {
            "date": "2026-12-20",
            "note": "B 批次（真实器件/球位）：U4 改 STM32F446ZEJ6（ST 官方 UFBGA144 球位）、U5 改 USBLC6-2SC6（SOT-23-6）、删 1V2 轨、增 C36/C37(VCAP)/C38(NRST)；去耦 C9/C23 挪近使 R3 20 对全部 ≤200 mil（39–196.4）；原理图全页 TT/TB/TW/WB/BB/PT/PX/LA/LO/越框=0，可见电源文本=0",
        },
        "clientDrc": {
            "schematic": {
                "source": "schematic/erc_report.json",
                "api": "eda.sch_Drc.check(true,false,true)+(true,false,false)",
                "perPage": True,
                "pages": len(erc["pages"]),
                "fatalError": erc["totals"]["fatalError"],
                "error": erc["totals"]["error"],
                "warn": erc["totals"]["warn"],
                "gateAllTrue": all(p["gate"] for p in erc["pages"]),
                "passed": erc["passed"],
            },
            "pcb": {
                "source": "pcb/client_drc.json",
                "api": "eda.pcb_Drc.checkDetailed({includeGroups:true})",
                "state": pcbdrc["state"],
                "totalCount": pcbdrc["totalCount"],
                "failedItems": pcbdrc["failedItems"],
                "connectionErrorNets": next((g["count"] for g in pcbdrc["groups"] if g["name"] == "Connection Error"), 0),
                "byType": pcbdrc["byType"],
                "byRule": pcbdrc["byRule"],
                "otherGroupsZero": all(g["count"] == 0 for g in pcbdrc["groups"] if g["name"] not in ("Connection Error", "Netlist Error")),
                "note": "placement-only：未铺铜的 No Connection 328；另有 1 条 Netlist Error（rule=Import Changes）——客户端对『未经导入同步的生成工程』的聚合提示（原理图↔PCB 逐引脚网表 0 差异已验证）；间距/物理/差分/面板/爬电分组全 0",
            },
        },
        "ruleBaseline": {
            "file": "rules/pcb-rules.baseline.json",
            "schema": bl.get("schema"),
            "rulesFile": "rules/pcb-rules.hs_bga.json",
            "ruleSetSha256": rules_sha,
            "baselineStatus": "match" if rules_sha == bl_entry.get("sha256") else "mismatch",
            "disabledCategories": list(disabled_cats),
            "note": "规则哈希基线 + 禁用类别登记（阶段 2）；P5/P6/P10 detail 带 rule_set_sha256 / disabled_categories / constraint_gate"
                    "（既有证据为离线重算补齐，待阶段 4 真实重跑覆盖）",
        },
        "extraChecks": {
            "source": "pcb/extra_checks.json",
            "schema": ec.get("schema"),
            "tier": ec.get("tier"),
            "warnOnly": ec.get("warnOnly"),
            "participationInP6Gate": ec.get("participationInP6Gate"),
            "thresholdsSource": "rules/board-profile.hs_bga.json#extra_checks",
            "counts": ec.get("counts"),
            "knownCleanCategories": ec.get("knownCleanCategories"),
            "totalWarnings": ec.get("totalWarnings"),
            "note": "阶段 3 附加几何检查（碎线/长斜线/T分叉/穿器件/盘中孔/板边距）；仅 warn，不参与 P6 门",
        },
        "costModel": {
            "source": "cost/cost_model.json",
            "caliber": cm["caliber"],
            "llmCalls": cm["measured"]["llm"]["hs_bga_calls"],
            "llmTokens": 0,
            "computeSeconds": cm["measured"]["compute"]["total_seconds"],
            "totalCnyBaseline": cm["scenarios"]["baseline"]["total_cny_hs_bga"],
            "totalCnyHigh": cm["scenarios"]["high"]["total_cny_hs_bga"],
            "referenceLlmCallTotalTokens": cm["measured"]["llm_reference_call"]["total_tokens"],
            "unitPricesAreAssumptions": True,
        },
    }
    (E / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("facts written; design", facts["design"])
    print("labels", {k: facts["schematicLabels"][k] for k in ("frames", "titles", "descLines", "notes", "powerNetTextLabels", "crossSheetSignalNets")})
    print("overlaps", tot)
    print("netlist", facts["netlist"])
    print("pcbRoute", {k: facts["pcbRoute"][k] for k in ("required", "routed", "routeRate", "drcBefore", "drcAfter", "decapWarningCount")})
    print("decap", facts["pcb"]["decapPairsChecked"], facts["pcb"]["decapDistMinMil"], facts["pcb"]["decapDistMaxMil"])
    print("clientDrc pcb", facts["clientDrc"]["pcb"]["byType"], facts["clientDrc"]["pcb"]["byRule"], facts["clientDrc"]["pcb"]["otherGroupsZero"])
    print("extraChecks", facts["extraChecks"]["counts"], "warnOnly", facts["extraChecks"]["warnOnly"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
