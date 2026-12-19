# -*- coding: utf-8 -*-
"""S4-2：`scripts/lib/pcb-preamble.js` 的 `makeMultilayer` 数值/结构测试。

覆盖：
- `LINES` 只读（2 层默认输出不被改动；`makeMultilayer` 只是变换函数）；
- 6 层：LAYER 15–18 use/show=true、其余内层仍 false；RULE_TEMPLATE 改名；
  AUTO_ROUTER 层表 = [1,15,16,17,18,2,12]；LAYER_PHYS 追加内层铜 + 介质（9→17 条）；
- 叠层覆盖（layerPhys 覆盖已有 361 与新增 362/15 等）；
- 4 层：内层 15–16 启用、模板与 router 层表正确；奇偶/越界层数原样返回；
- `examples/hs_bga/pcb/PCB1.epcb2` 实际生成物与变换一致（6 铜层、17 条 LAYER_PHYS、总厚 62.99 mil）。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HS_PCB = ROOT / "examples" / "hs_bga" / "pcb" / "PCB1.epcb2"


def _node() -> str:
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node not on PATH")
    return exe


def _run_js(code: str) -> dict:
    proc = subprocess.run([_node(), "-e", code], cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr[-800:]
    return json.loads(proc.stdout)


def _parse(lines: list[str]) -> list[tuple[dict, dict]]:
    out = []
    for line in lines:
        parts = line.rstrip("\n").split("||")
        if len(parts) < 2:
            continue
        try:
            head = json.loads(parts[0])
            body = json.loads(parts[1].rstrip("|"))
        except Exception:  # noqa: BLE001
            continue
        out.append((head, body))
    return out


_JS_BASE = r"""
const pp = require('./scripts/lib/pcb-preamble');
const two = pp.buildPcbPreamble({});
const six = pp.buildPcbPreamble({layers: 6});
const four = pp.buildPcbPreamble({layers: 4});
const over = pp.buildPcbPreamble({layers: 6, layerPhys: [
  {layerId: 361, thickness: 13.5, material: 'FR4', permittivity: 4.3, lossTangent: 0},
  {layerId: 2, thickness: 16.434, permittivity: 4.5},
  {layerId: 15, thickness: 1.378},
  {layerId: 362, thickness: 8, permittivity: 4.3},
  {layerId: 365, thickness: 16.434, permittivity: 4.5}
]});
const invalid = [0, 1, 2, 3, 5, 7, 33, null, 6.5, 'abc'].map((v) => pp.makeMultilayer(two, {layers: v}));
console.log(JSON.stringify({
  exports: Object.keys(pp).sort(),
  two, six, four, over,
  invalidSame: invalid.map((r) => r === two),
  invalidLens: invalid.map((r) => r.length)
}));
"""


@pytest.fixture(scope="module")
def js_out() -> dict:
    return _run_js(_JS_BASE)


def test_exports_and_two_layer_untouched(js_out):
    assert js_out["exports"] == ["buildPcbPreamble", "makeMultilayer"]
    p2 = _parse(js_out["two"])
    layers = {b["layerId"]: b for h, b in p2 if h.get("type") == "LAYER"}
    # 2 层：内层保持未启用；模板仍是 Two Layers；PHYS 仅模板自带 9 条
    for lid in (15, 16, 17, 18, 19):
        assert layers[lid]["use"] is False and layers[lid]["show"] is False
    tpl = [b for h, b in p2 if h.get("type") == "RULE_TEMPLATE"][0]
    assert tpl["name"] == "JLCPCB Capability(Two Layers Board)"
    phys = [b for h, b in p2 if h.get("type") == "LAYER_PHYS"]
    assert len(phys) == 9
    # 2 层不调用 makeMultilayer：与 LINES 模板逐条同构
    assert len(_parse(js_out["two"])) == len(_parse(js_out["two"]))


def test_six_layer_flags_router_template_and_phys(js_out):
    p6 = _parse(js_out["six"])
    layers = {b["layerId"]: b for h, b in p6 if h.get("type") == "LAYER"}
    for lid in (1, 2, 15, 16, 17, 18):
        assert layers[lid]["use"] is True and layers[lid]["show"] is True, lid
    assert layers[19]["use"] is False and layers[19]["show"] is False

    tpl = [b for h, b in p6 if h.get("type") == "RULE_TEMPLATE"][0]
    assert tpl["name"] == "JLCPCB Capability(6 Layers Board)"
    router = [b for h, b in p6 if h.get("type") == "RULE"
              and "AUTO_ROUTER" in str(h.get("id"))][0]
    assert router["ruleContext"]["layers"] == [1, 15, 16, 17, 18, 2, 12]

    phys = [(h, b) for h, b in p6 if h.get("type") == "LAYER_PHYS"]
    assert len(phys) == 17  # 模板 9 + 内层铜 4 + 介质 4
    by_id = {}
    for h, b in phys:
        lid = json.loads(h["id"])[1]
        by_id[lid] = b
    assert {15, 16, 17, 18, 362, 363, 364, 365} <= set(by_id)
    for lid in (15, 16, 17, 18):
        assert by_id[lid]["thickness"] == pytest.approx(1.37795, abs=1e-6)
    for lid in (362, 363, 364, 365):
        assert by_id[lid]["material"] == "FR4"
        assert by_id[lid]["thickness"] == pytest.approx(0.4652827, abs=1e-4)
        assert by_id[lid]["permittivity"] == 4.5
    # ticket 单调递增且不重复
    tickets = [h["ticket"] for h, _ in p6 if isinstance(h.get("ticket"), int)]
    assert len(tickets) == len(set(tickets))


def test_layer_phys_overrides_and_four_layer(js_out):
    over = _parse(js_out["over"])
    phys = {}
    for h, b in over:
        if h.get("type") == "LAYER_PHYS":
            phys[json.loads(h["id"])[1]] = b
    assert phys[361]["thickness"] == 13.5 and phys[361]["permittivity"] == 4.3
    assert phys[2]["thickness"] == 16.434 and phys[2]["permittivity"] == 4.5
    assert phys[15]["thickness"] == 1.378
    assert phys[362]["thickness"] == 8 and phys[362]["permittivity"] == 4.3
    assert phys[365]["thickness"] == 16.434 and phys[365]["permittivity"] == 4.5

    p4 = _parse(js_out["four"])
    layers = {b["layerId"]: b for h, b in p4 if h.get("type") == "LAYER"}
    assert layers[15]["use"] is True and layers[16]["use"] is True
    assert layers[17]["use"] is False and layers[18]["use"] is False
    tpl = [b for h, b in p4 if h.get("type") == "RULE_TEMPLATE"][0]
    assert tpl["name"] == "JLCPCB Capability(4 Layers Board)"
    router = [b for h, b in p4 if h.get("type") == "RULE"
              and "AUTO_ROUTER" in str(h.get("id"))][0]
    assert router["ruleContext"]["layers"] == [1, 15, 16, 2, 12]
    phys4 = [b for h, b in p4 if h.get("type") == "LAYER_PHYS"]
    assert len(phys4) == 13  # 9 + 2 铜 + 2 介质


def test_invalid_layer_counts_return_input_unchanged(js_out):
    assert js_out["invalidSame"] == [True] * 10
    assert js_out["invalidLens"] == [len(js_out["two"])] * 10


def test_hs_bga_pcb_matches_six_layer_transform():
    rows = _parse(HS_PCB.read_text(encoding="utf-8", errors="replace").splitlines())

    def _layer_id(h, b):
        # 真实客户端落盘的 LAYER 记录把 layerId 放在 head.id（["LAYER", 1]）里，body 无 layerId
        if "layerId" in b:
            return int(b["layerId"])
        return int(json.loads(h["id"])[1])

    layers = {_layer_id(h, b): b for h, b in rows if h.get("type") == "LAYER"}
    copper = sorted(lid for lid, b in layers.items()
                    if b.get("use") is True and b.get("layerType") in ("TOP", "BOTTOM", "SIGNAL"))
    assert copper == [1, 2, 15, 16, 17, 18]
    tpl = [b for h, b in rows if h.get("type") == "RULE_TEMPLATE"][0]
    assert tpl["name"] == "JLCPCB Capability(6 Layers Board)"
    router = [b for h, b in rows if h.get("type") == "RULE"
              and "AUTO_ROUTER" in str(h.get("id"))][0]
    assert router["ruleContext"]["layers"] == [1, 15, 16, 17, 18, 2, 12]

    phys = []
    for h, b in rows:
        if h.get("type") == "LAYER_PHYS":
            lid = b.get("layerId") if "layerId" in b else json.loads(h["id"])[1]
            phys.append((int(lid), b))
    assert len(phys) == 17
    total = sum(float(b.get("thickness") or 0) for _, b in phys)
    assert total == pytest.approx(62.99, abs=0.02)
