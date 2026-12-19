# -*- coding: utf-8 -*-
"""S4-2：M5 六层制造一致性专项测试（离线夹具 + 真实导出证据复核）。

覆盖：
- 6 层合法夹具：L1–L4 PASS、L2 期望层含启用内层 15–18、`config.layerCount=6`；
- 内层 Gerber 扩展名 `.G1..G4` 与 `G04 Layer: InnerLayerN` 头映射（`parse_gerber_zip`）；
- 非铜特殊层（47/53/54/55/57 等）不被误当内层铜（S3-4 修过的真实缺陷回归）；
- 6 层负对照：缺内层 / 内层空 / 内层头错 / 禁用内层却出 Gerber → 必拦；
- 禁用内层（layerStatus=0）→ 期望层随之收缩（层数参数化，不写死 6 层）；
- 真实导出证据 `evidence/hs_bga/pcb/m5/manufacture/gerber.zip` 独立重解析并重算 L2。
"""
from __future__ import annotations

import copy
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pcb_mfg_validate as mv  # noqa: E402

M5_EVID = ROOT / "evidence" / "hs_bga" / "pcb" / "m5"
INNER_IDS = [15, 16, 17, 18]


def _gerber_text(layer_name: str, d01: int = 2, d03: int = 1) -> str:
    body = ("G01X0Y0D01*\n" * d01) + ("G01X0Y0D03*\n" * d03)
    return ("G04 Layer: %s*\n%%FSLAX45Y45*%%\n%%MOMM*%%\nG04 Copper Areas: 0*\n" % layer_name
            + body + "M02*\n")


def _six_layer_fixture() -> dict:
    fx = copy.deepcopy(mv._valid_fixture())
    for k in range(1, 5):
        lid = 14 + k
        fx["layers"]["layers"].append({"id": lid, "name": "Inner%d" % k,
                                       "type": "SIGNAL", "layerStatus": 1})
        fx["gerber"]["gerbers"].append({
            "name": "i.g%d" % k, "layerId": lid, "headerLayer": "InnerLayer%d" % k,
            "headerLayerId": lid, "bytes": 100, "draws": 1, "flashes": 26, "hasContent": True,
        })
    return fx


def _run(fx: dict, **kw) -> dict:
    return mv.evaluate_all(
        gerber=fx["gerber"], layers=fx["layers"], online_netlist=fx["online"],
        offline_pad_netlist=fx["offline"], bom=fx["bom"], pnp=fx["pnp"],
        offline_facts=fx["facts"], **kw)


def test_six_layer_fixture_passes_with_derived_layer_count():
    fx = _six_layer_fixture()
    doc = _run(fx, config={"layerCount": 6})
    assert doc["verdict"] == "PASS", doc["summary"]
    assert doc["config"]["layerCount"] == 6
    l2 = doc["checks"]["L2"]
    assert l2["passed"] is True
    d = l2["detail"]
    assert d["copperLayers"] == [1, 2, 15, 16, 17, 18]
    assert d["copperLayerCount"] == 6
    assert {15, 16, 17, 18} <= set(d["expectedLayers"])
    assert set(d["expectedLayers"]) <= set(d["presentLayers"]) | {56}
    # 缺省 config 仍是 2 层（不传 config 时行为不变）
    assert _run(fx)["config"]["layerCount"] == 2


def test_special_non_copper_layers_not_treated_as_inner():
    fx = _six_layer_fixture()
    specials = [
        {"id": 47, "name": "Hole Layer", "type": "HOLE", "layerStatus": 1},
        {"id": 53, "name": "3D Shell Outline Layer", "type": "OTHER", "layerStatus": 1},
        {"id": 54, "name": "3D Top Layer", "type": "OTHER", "layerStatus": 1},
        {"id": 55, "name": "3D Bottom Layer", "type": "OTHER", "layerStatus": 1},
        {"id": 56, "name": "Drill Drawing Layer", "type": "DRILL_DRAWING", "layerStatus": 1},
        {"id": 57, "name": "Ratline Layer", "type": "OTHER", "layerStatus": 1},
    ]
    fx["layers"]["layers"].extend(specials)
    doc = _run(fx)
    assert doc["verdict"] == "PASS", doc["summary"]
    d = doc["checks"]["L2"]["detail"]
    assert d["copperLayers"] == [1, 2, 15, 16, 17, 18]
    assert d["copperLayerCount"] == 6
    # 47/53/54/55/57 不应被当铜层加进期望层（56 为可选钻孔图，不在 expected）
    for lid in (47, 53, 54, 55, 57):
        assert lid not in d["expectedLayers"], lid
    assert d["extra"] == [] and d["missing"] == []


def test_parse_gerber_zip_maps_inner_ext_and_header():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in range(1, 5):
            zf.writestr("Gerber_Inner%dLayer.G%d" % (k, k),
                        _gerber_text("InnerLayer%d" % k, d01=1, d03=26))
        zf.writestr("Gerber_TopLayer.GTL", _gerber_text("TopLayer"))
        zf.writestr("Gerber_BoardOutlineLayer.GKO", _gerber_text("BoardOutlineLayer", 4, 0))
    parsed = mv.parse_gerber_zip(buf.getvalue())
    by_lid = {g["layerId"]: g for g in parsed["gerbers"]}
    for k in range(1, 5):
        lid = 14 + k
        g = by_lid[lid]
        assert g["ext"] == ".g%d" % k
        assert g["headerLayer"] == "InnerLayer%d" % k
        assert g["headerLayerId"] == lid
        assert g["hasContent"] is True and g["flashes"] == 26 and g["draws"] == 1
    assert by_lid[1]["headerLayerId"] == 1


def test_six_layer_negative_controls():
    # 缺 Inner2(.G2)
    fx = _six_layer_fixture()
    fx["gerber"]["gerbers"] = [g for g in fx["gerber"]["gerbers"] if g["layerId"] != 16]
    d = _run(fx)
    assert d["verdict"] == "FAIL" and not d["checks"]["L2"]["passed"]
    assert 16 in d["checks"]["L2"]["detail"]["missing"]

    # Inner3(.G3) 无铜图元
    fx = _six_layer_fixture()
    for g in fx["gerber"]["gerbers"]:
        if g["layerId"] == 17:
            g["hasContent"] = False
    d = _run(fx)
    assert d["verdict"] == "FAIL" and not d["checks"]["L2"]["passed"]
    assert any("i.g3" in s for s in d["checks"]["L2"]["detail"]["empty"])

    # G1 头写成 InnerLayer2
    fx = _six_layer_fixture()
    for g in fx["gerber"]["gerbers"]:
        if g["layerId"] == 15:
            g["headerLayer"] = "InnerLayer2"
            g["headerLayerId"] = 16
    d = _run(fx)
    assert d["verdict"] == "FAIL" and not d["checks"]["L2"]["passed"]
    assert any(h["layerId"] == 15 and h["headerLayerId"] == 16
               for h in d["checks"]["L2"]["detail"]["headerMismatch"])

    # 内层被禁用(layerStatus=0)却仍出 Gerber → 多出非期望层
    fx = _six_layer_fixture()
    for l in fx["layers"]["layers"]:
        if l["id"] == 18:
            l["layerStatus"] = 0
    d = _run(fx)
    assert d["verdict"] == "FAIL" and not d["checks"]["L2"]["passed"]
    assert d["checks"]["L2"]["detail"]["extra"] == [18]

    # 合法禁用：layerStatus=0 且不出对应 Gerber → 通过，铜层数 5（参数化）
    fx = _six_layer_fixture()
    for l in fx["layers"]["layers"]:
        if l["id"] == 18:
            l["layerStatus"] = 0
    fx["gerber"]["gerbers"] = [g for g in fx["gerber"]["gerbers"] if g["layerId"] != 18]
    d = _run(fx, config={"layerCount": 5})
    assert d["verdict"] == "PASS", d["summary"]
    assert d["checks"]["L2"]["detail"]["copperLayers"] == [1, 2, 15, 16, 17]
    assert d["checks"]["L2"]["detail"]["copperLayerCount"] == 5
    assert d["config"]["layerCount"] == 5


def test_real_six_layer_export_evidence_recheck():
    """独立重解析真实导出的 gerber.zip + layers.json + offline_facts.json，重算 L2。"""
    man = M5_EVID / "manufacture"
    for name in ("gerber.zip", "layers.json", "offline_facts.json"):
        assert (man / name).is_file(), "missing M5 evidence: %s" % name
    gerber = mv.parse_gerber_zip((man / "gerber.zip").read_bytes())
    layers = json.loads((man / "layers.json").read_text(encoding="utf-8"))
    facts = json.loads((man / "offline_facts.json").read_text(encoding="utf-8"))
    by_lid = {g["layerId"]: g for g in gerber["gerbers"]}
    for lid in INNER_IDS:
        assert lid in by_lid, "gerber missing inner layer %d" % lid
        assert by_lid[lid]["headerLayerId"] == lid
        assert by_lid[lid]["hasContent"] is True
    l2 = mv.evaluate_l2(gerber, layers, facts)
    assert l2["L2"]["passed"] is True, l2["L2"]["detail"]["reasons"]
    d = l2["L2"]["detail"]
    assert d["copperLayers"] == [1, 2, 15, 16, 17, 18]
    assert d["copperLayerCount"] == 6
    assert {15, 16, 17, 18} <= set(d["expectedLayers"])

    doc = json.loads((M5_EVID / "manufacture_consistency.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == "PASS" and doc["config"]["layerCount"] == 6
    nc = json.loads((M5_EVID / "negative_control.json").read_text(encoding="utf-8"))
    assert nc["allBlocked"] is True and nc["allAsExpected"] is True
    ids = {c["id"] for c in nc["cases"]}
    for need in ("NC_BASE_multilayer_valid", "NC_L2_missing_inner_layer",
                 "NC_L2_empty_inner_layer", "NC_L2_inner_header_mismatch"):
        assert need in ids, need
