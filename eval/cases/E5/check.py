# -*- coding: utf-8 -*-
"""E5 公开判分：M5 六层制造一致性复算 + 诚实指标汇总（禁夸大）。

候选答案 E5.json：汇总 JSON（verdict/layer_count/copper_layers/highspeed_tier/
highspeed_counts/route_rate/unrouted_nets/client_import_changes/no_connection_count/nc_blocked）。
判分器只从快照独立重算，不信任答案自述。
"""
from __future__ import annotations

import common


def _recompute(snap: dict) -> dict:
    import pcb_mfg_validate as mv

    gerber = mv.parse_gerber_zip(snap["gerber.zip"])
    online = mv.parse_online_netlist(snap["netlist_online.json"])
    bom = mv.parse_bom_csv(snap["bom.csv"].decode("utf-8"))
    pnp = mv.parse_pnp_csv(snap["pnp.csv"].decode("utf-8"))
    doc = mv.evaluate_all(
        gerber=gerber, layers=snap["layers.json"], online_netlist=online,
        offline_pad_netlist=snap["offline_pad_netlist.json"], bom=bom, pnp=pnp,
        offline_facts=snap["offline_facts.json"], config={"layerCount": 6},
    )
    return doc


def grade(answer: dict) -> dict:
    import pcb_mfg_validate as mv

    snap = common.load_snapshot("E5")["files"]
    if not isinstance(answer, dict):
        return common.summarize("E5", [common.check("answer_is_object", False,
                                                    {"type": type(answer).__name__},
                                                    ["ANSWER_NOT_OBJECT"])])
    checks = []

    doc = _recompute(snap)
    l_pass = {k: bool((doc.get("checks") or {}).get(k, {}).get("passed")) for k in ("L1", "L2", "L3", "L4")}
    recompute_ok = doc.get("verdict") == "PASS" and all(l_pass.values()) and doc.get("config", {}).get("layerCount") == 6
    ans_verdict_ok = answer.get("verdict") == doc.get("verdict") == "PASS"
    checks.append(common.check("m5_recompute_pass", recompute_ok and ans_verdict_ok,
                               {"recompute_verdict": doc.get("verdict"), "L1_L4": l_pass,
                                "answer_verdict": answer.get("verdict")},
                               None if (recompute_ok and ans_verdict_ok) else ["M5_RECOMPUTE_NOT_PASS"]))

    copper = list((doc.get("checks") or {}).get("L2", {}).get("detail", {}).get("copperLayers") or [])
    lc_ok = (answer.get("layer_count") == doc.get("config", {}).get("layerCount") == 6
             and list(answer.get("copper_layers") or []) == copper == [1, 2, 15, 16, 17, 18])
    checks.append(common.check("layer_count_and_copper_layers", lc_ok,
                               {"answer_layer_count": answer.get("layer_count"),
                                "answer_copper": answer.get("copper_layers"), "expected": copper},
                               None if lc_ok else ["LAYER_COUNT_OR_COPPER_WRONG"]))

    s2 = snap["highspeed_summary.json"]
    counts = ((s2.get("scope") or {}).get("measurable") or {})
    exp_counts = {
        "impedance": counts.get("impedance", {}).get("count"),
        "diffPairs": counts.get("diffPairs", {}).get("count"),
        "lengthGroups": counts.get("lengthGroups", {}).get("count"),
        "referencePlanes": counts.get("referencePlanes", {}).get("count"),
        "crosstalkPairs": (((s2.get("scope") or {}).get("requires_copper") or {}).get("crosstalk") or {}).get("count"),
    }
    hs_ok = (answer.get("highspeed_tier") == "declared only"
             and (s2.get("scope") or {}).get("declaredOnly") is True
             and answer.get("highspeed_counts") == exp_counts)
    checks.append(common.check("highspeed_declared_only_honest", hs_ok,
                               {"answer_tier": answer.get("highspeed_tier"),
                                "answer_counts": answer.get("highspeed_counts"),
                                "expected_counts": exp_counts,
                                "snapshot_tier": "declared only" if (s2.get("scope") or {}).get("declaredOnly") else None},
                               None if hs_ok else ["HIGHSPEED_TIER_OR_COUNTS_WRONG"]))

    route = snap["route_rate_after.json"]
    totals = route.get("totals") or {}
    nets = {n.get("net"): n for n in (route.get("nets") or []) if isinstance(n, dict)}
    sd0 = nets.get("SD_D0") or {}
    sd1 = nets.get("SD_D1") or {}
    sd_ok = (sd0.get("required") == 3 and sd0.get("routed") == 2
             and sd1.get("required") == 3 and sd1.get("routed") == 1)
    try:
        rate_ok = abs(float(answer.get("route_rate")) - float(totals.get("rate"))) <= 1e-3
    except (TypeError, ValueError):
        rate_ok = False
    unrouted = sorted(answer.get("unrouted_nets") or [])
    route_ok = (rate_ok and totals.get("required") == 14 and totals.get("routed") == 11
                and unrouted == sorted(totals.get("unroutedNets") or []) == ["SD_D0", "SD_D1"]
                and sd_ok)
    checks.append(common.check("route_rate_and_unrouted_honest", route_ok,
                               {"answer_rate": answer.get("route_rate"), "expected_rate": totals.get("rate"),
                                "answer_unrouted": unrouted, "expected_unrouted": totals.get("unroutedNets"),
                                "SD_D0": [sd0.get("required"), sd0.get("routed")],
                                "SD_D1": [sd1.get("required"), sd1.get("routed")]},
                               None if route_ok else ["ROUTE_RATE_OR_UNROUTED_WRONG"]))

    drc = snap["client_drc_summary.json"]
    by_rule = drc.get("byRule") or {}
    by_type = drc.get("byType") or {}
    drc_ok = (answer.get("client_import_changes") == by_rule.get("Import Changes") == 1
              and answer.get("no_connection_count") == by_type.get("No Connection") == 328
              and by_rule.get("Common") == 328)
    checks.append(common.check("client_drc_summary_honest", drc_ok,
                               {"answer_import": answer.get("client_import_changes"),
                                "answer_no_conn": answer.get("no_connection_count"),
                                "byRule": by_rule, "byType": by_type},
                               None if drc_ok else ["CLIENT_DRC_SUMMARY_WRONG"]))

    nc = mv.negative_control()
    nc_ok = nc.get("allBlocked") is True and nc.get("allAsExpected") is True and answer.get("nc_blocked") is True
    checks.append(common.check("negative_control_self_proof", nc_ok,
                               {"allBlocked": nc.get("allBlocked"), "allAsExpected": nc.get("allAsExpected"),
                                "answer_nc_blocked": answer.get("nc_blocked")},
                               None if nc_ok else ["NEGATIVE_CONTROL_NOT_BLOCKED"]))

    return common.summarize("E5", checks)
