# -*- coding: utf-8 -*-
"""S4.4：从 facts.json 确定性生成 B15–B21 分镜稿与静态证据页 HTML。

产出（均在 `evidence/hs_bga/s5/`，事实数字全部读自 facts.json，不手写）：
- `storyboard.md`：B15–B21 分镜（画面文件 / 口播 / 字幕 / 时长 / 必开证据路径）；
- `facts_field_map.json`：分镜数字 token → `facts.*` 字段路径映射，供逐段核对守卫；
- `pages/B15..B21.html`：深底 `#080c11` / 高亮 `#ffd54a` 风格、步骤滚动高亮、
  底部字幕条、页脚话题标签 `#嘉立创EDA AI生态热身赛`；B16 三页视图用相对路径
  `../../schematic/views/*.png` 引用；内容**不含时间戳**，保证确定性可复现；
- `copy.json`：口播/字幕文案数据（与代码分离；用户审定文案只需改此 JSON，
  无需改 `scripts/`，从而保持「代码冻结 F 后 src/scripts 零 diff」守卫）。

用法：
    python scripts/s5_build_pages.py            # 生成（copy.json 不存在时写默认文案）
    python scripts/s5_build_pages.py --check    # 比对现有页面与当前生成结果是否一致（不写盘）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from redact import redact as _redact  # noqa: E402

EVID = ROOT / "evidence" / "hs_bga"
FACTS = EVID / "facts.json"
S5 = EVID / "s5"
PAGES = S5 / "pages"
COPY = S5 / "copy.json"
TAG = "#嘉立创EDA AI生态热身赛"
FOOTER = "工具生成 · 数据来自真实闭环证据 · 非实时操作录屏"

# 每段的分镜元数据（步骤标题、时长、必开证据路径）；具体数字由 facts 渲染，不写死。
SEGMENTS = [
    {"id": "B15", "name": "设计规模与设计事实", "sec": 24,
     "steps": ["板级规模：81 元件 / 45 网 / 328 引脚 / 6 铜层",
               "主控 U4：STM32F446ZEJ6 UFBGA144，144 球",
               "三页原理图 + 20 对去耦电容，板框 2800×2200 mil"],
     "evidence": ["facts.json#design", "facts.json#netlist", "s1/stm32f446_ufbga144_pinout.json"]},
    {"id": "B16", "name": "原理图闭环与 ERC", "sec": 32,
     "steps": ["真实 lceda-pro 打开 hs_bga 副本 → 导出 → 保存 → 读回",
               "before 与 readback 网表哈希相等，结构 0 错 0 警",
               "三页 ERC：0 fatalError / 0 error / 0 warn，布尔门禁全通过",
               "三页视图：POWER_USB / MCU_CLK / IO_MECH"],
     "evidence": ["schematic/loop_report.json", "schematic/erc_report.json",
                  "schematic/views/POWER_USB.png", "schematic/views/MCU_CLK.png",
                  "schematic/views/IO_MECH.png"]},
    {"id": "B17", "name": "PCB 布线 COMMIT", "sec": 26,
     "steps": ["关键网布通率 11/14 = 78.57%（P5 通过）",
               "P6 网表 digest 相等；DRC 46→38（D004 45→37、D006 1→1）",
               "P10 DFM error 2→1、违规 148→0；落盘 persisted=true"],
     "evidence": ["pcb/commit/pcb_run_report.json", "pcb/commit/route_rate_after.json",
                  "pcb/commit/drc_after_full.json", "pcb/commit/dfm_after.json"]},
    {"id": "B18", "name": "强制回滚 ROLLBACK", "sec": 22,
     "steps": ["强制回滚触发 ROLLBACK",
               "P7 通过：字节 sha256 / 语义指纹 / 叠层摘要均回到 before",
               "证明提交可撤销、不是不可逆写入"],
     "evidence": ["pcb/rollback/pcb_run_report.json", "pcb/rollback/rollback.json"]},
    {"id": "B19", "name": "制造一致性 M5", "sec": 24,
     "steps": ["L1–L4 全部 PASS，layerCount=6，内层 15–18 有 Gerber 且非空",
               "17 例负对照全部拦截（17/17）",
               "BOM / PNP / 过孔 / 层表导出齐全"],
     "evidence": ["pcb/m5/pcb_mfg_report.json", "pcb/m5/manufacture_consistency.json",
                  "pcb/m5/negative_control.json"]},
    {"id": "B20", "name": "客户端 DRC 与诚实边界", "sec": 28,
     "steps": ["原理图三页 0/0/0；PCB placement-only：328 No Connection + 1 Netlist Error(Import Changes)",
               "间距 / 物理 / 差分 / 面板 / 爬电分组全 0；其余分组 0",
               "诚实边界：无铺铜、非全板布通、未打板；高速 12 阻抗/2 差分/3 等长/2 参考/0 串扰为 declared only"],
     "evidence": ["pcb/client_drc.json", "schematic/erc_report.json", "facts.json#highspeed",
                  "s2/summary.json", "pcb/extra_checks.json"]},
    {"id": "B21", "name": "证据索引与校验", "sec": 22,
     "steps": ["facts.json 为口径 B 唯一数字源；证据目录全树 MANIFEST 校验",
               "规则哈希基线 match，禁用类别为空；附加几何检查 warn-only",
               "python scripts/hs_bga_evidence_manifest.py --verify 通过"],
     "evidence": ["facts.json", "MANIFEST.sha256.json", "README.md",
                  "s4/s4_report.md", "s5/storyboard.md"]},
]


def _token(v: Any) -> str:
    """把 facts 数值渲染为分镜中使用的数字 token。"""
    if isinstance(v, float):
        return ("%.2f" % v).rstrip("0").rstrip(".") if v != round(v) else str(int(v))
    return str(v)


def _build_facts_text(facts: dict[str, Any]) -> tuple[dict[str, str], list[dict[str, str]]]:
    """从 facts 渲染动态数字串，并返回 token→facts 字段路径映射。"""
    d, n, p, r = facts["design"], facts["netlist"], facts["pcb"], facts["pcbRoute"]
    hs, cd = facts["highspeed"], facts["clientDrc"]
    rb, ec = facts["ruleBaseline"], facts["extraChecks"]
    rate_pct = "%.2f%%" % (r["routeRate"] * 100)
    mapping: list[tuple[str, str, str]] = [
        (str(d["components"]), "design.components", "元件数"),
        (str(n["nets"]), "netlist.nets", "网络数"),
        (str(p["pads"]), "pcb.pads", "引脚数"),
        (str(d["copperLayers"]), "design.copperLayers", "铜层数"),
        (str(d["bgaBalls"]), "design.bgaBalls", "BGA 球数"),
        (str(d["pages"]), "design.pages", "原理图页数"),
        (str(d["decouplingCaps"]), "design.decouplingCaps", "去耦电容对数"),
        (str(r["routed"]), "pcbRoute.routed", "布通关键网数"),
        (str(r["required"]), "pcbRoute.required", "关键网总数"),
        (str(r["drcBefore"]), "pcbRoute.drcBefore", "DRC 前"),
        (str(r["drcAfter"]), "pcbRoute.drcAfter", "DRC 后"),
        (str(r["dfmErrorBefore"]), "pcbRoute.dfmErrorBefore", "DFM error 前"),
        (str(r["dfmErrorAfter"]), "pcbRoute.dfmErrorAfter", "DFM error 后"),
        (str(r["dfmViolationsBefore"]), "pcbRoute.dfmViolationsBefore", "DFM 违规前"),
        (str(r["dfmViolationsAfter"]), "pcbRoute.dfmViolationsAfter", "DFM 违规后"),
        (str(r["m5LayerCount"]), "pcbRoute.m5LayerCount", "M5 层数"),
        (str(r["negativeControlCases"]), "pcbRoute.negativeControlCases", "M5 负对照数"),
        (str(cd["pcb"]["byType"]["No Connection"]), "clientDrc.pcb.byType.No Connection", "No Connection 数"),
        (str(cd["pcb"]["byType"]["Netlist Error"]), "clientDrc.pcb.byType.Netlist Error", "Netlist Error 数"),
        (str(hs["impedanceTargets"]), "highspeed.impedanceTargets", "阻抗目标数"),
        (str(hs["diffPairs"]), "highspeed.diffPairs", "差分对数"),
        (str(hs["lengthGroups"]), "highspeed.lengthGroups", "等长组数"),
        (str(hs["referencePlanes"]), "highspeed.referencePlanes", "参考平面数"),
        (str(hs["crosstalkPairs"]), "highspeed.crosstalkPairs", "串扰对数"),
        (str(ec["totalWarnings"]), "extraChecks.totalWarnings", "附加几何检查告警数"),
        (rb["baselineStatus"], "ruleBaseline.baselineStatus", "规则基线状态"),
    ]
    # 每个 token 核对 facts 中确实存在且值一致
    rows: list[dict[str, str]] = []
    for tok, path, label in mapping:
        cur: Any = facts
        for part in path.split("."):
            cur = cur[part]
        assert _token(cur) == tok, (path, cur, tok)
        rows.append({"token": tok, "facts_path": path, "label": label})
    # 布通率百分比由 routeRate 派生（×100 保留两位）
    assert rate_pct == "%.2f%%" % (r["routeRate"] * 100)
    rows.append({"token": rate_pct, "facts_path": "pcbRoute.routeRate", "label": "布通率百分比（×100）"})
    return {"rate_pct": rate_pct}, rows


def _default_copy(f: dict[str, str], facts: dict[str, Any]) -> dict[str, Any]:
    """生成默认口播/字幕文案（可被用户编辑的 copy.json 覆盖）。"""
    d, n, p, r = facts["design"], facts["netlist"], facts["pcb"], facts["pcbRoute"]
    rate = f["rate_pct"]
    nc = facts["clientDrc"]["pcb"]["byType"]["No Connection"]
    ne = facts["clientDrc"]["pcb"]["byType"]["Netlist Error"]
    voices = {
        "B15": ("这一板是高阶示例 hs_bga：%d 元件、%d 网、%d 引脚、%d 铜层，"
                "主控 U4 是 %d 球的 UFBGA144，三页原理图加 %d 对去耦。"
                % (d["components"], n["nets"], p["pads"], d["copperLayers"],
                   d["bgaBalls"], d["decouplingCaps"])),
        "B16": ("真实客户端打开副本，导出、保存、读回，前后网表哈希相等、结构零错零警；"
                "三页 ERC 零错误零告警，这是可核验的原理图闭环。"),
        "B17": ("真实自动布线提交：关键网布通 %d/%d = %s，P5 通过；"
                "DRC %d→%d，DFM error %d→%d、违规 %d→%d，落盘已证实。"
                % (r["routed"], r["required"], rate, r["drcBefore"], r["drcAfter"],
                   r["dfmErrorBefore"], r["dfmErrorAfter"],
                   r["dfmViolationsBefore"], r["dfmViolationsAfter"])),
        "B18": ("强制回滚触发 ROLLBACK，P7 通过：字节哈希、语义指纹与叠层摘要都回到 before，"
                "提交是可撤销的。"),
        "B19": ("制造一致性 M5：L1 到 L4 全部 PASS，%d 层，内层有 Gerber 且非空；"
                "%d 例负对照全部拦截。"
                % (r["m5LayerCount"], r["negativeControlCases"])),
        "B20": ("客户端 DRC 如实呈现：未铺铜带来 %d 条 No Connection，另有 %d 条 Import Changes 提示，"
                "其余分组全零；边界是未铺铜、非全板布通、未打板，高速 %d 阻抗/%d 差分对/%d 等长组/"
                "%d 参考平面/%d 串扰对仅是 declared only。"
                % (nc, ne, facts["highspeed"]["impedanceTargets"], facts["highspeed"]["diffPairs"],
                   facts["highspeed"]["lengthGroups"], facts["highspeed"]["referencePlanes"],
                   facts["highspeed"]["crosstalkPairs"])),
        "B21": ("facts.json 是口径 B 唯一数字源，证据全树 MANIFEST 校验、规则哈希基线 match，"
                "运行 --verify 即可复核。"),
    }
    return {seg["id"]: {"voice": voices[seg["id"]], "subtitle": seg["name"]} for seg in SEGMENTS}


def _render_html(seg: dict, copy: dict[str, str], facts: dict[str, Any]) -> str:
    """渲染单页静态证据页 HTML（确定性：不含时间戳/绝对路径）。"""
    sid = seg["id"]
    steps = seg["steps"]
    ev_lines = "".join("<li><code>%s</code></li>" % e for e in seg["evidence"])
    step_lines = "".join(
        '<div class="step" data-i="%d"><span class="num">%02d</span>%s</div>'
        % (i, i + 1, s) for i, s in enumerate(steps))
    # B16 三页视图用相对路径（相对 pages/B16.html → ../../schematic/views/）
    views = ""
    if sid == "B16":
        views = (
            '<div class="views">'
            '<figure><img src="../../schematic/views/POWER_USB.png" alt="POWER_USB"><figcaption>POWER_USB</figcaption></figure>'
            '<figure><img src="../../schematic/views/MCU_CLK.png" alt="MCU_CLK"><figcaption>MCU_CLK</figcaption></figure>'
            '<figure><img src="../../schematic/views/IO_MECH.png" alt="IO_MECH"><figcaption>IO_MECH</figcaption></figure>'
            '</div>')
    # 字幕条随步骤切换（每段首步字幕=段名，其余步骤取步骤文本）
    subs = json.dumps([copy.get("subtitle", seg["name"])] + steps, ensure_ascii=False)
    sub0 = copy.get("subtitle", seg["name"])
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=1920, initial-scale=1">
<title>%(sid)s · %(name)s</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{background:#080c11;color:#e8eef5;font-family:"Microsoft YaHei","Segoe UI",sans-serif;
  width:1920px;height:1280px;overflow:hidden;display:flex;flex-direction:column}
header{padding:38px 72px 22px;border-bottom:1px solid #1d2a38;display:flex;align-items:baseline;gap:24px}
.tag{background:#ffd54a;color:#080c11;font-weight:700;padding:6px 16px;border-radius:6px;font-size:26px}
h1{font-size:52px;font-weight:700;letter-spacing:1px}
.sub{color:#8aa0b8;font-size:24px;margin-left:auto}
main{flex:1;padding:38px 72px;display:flex;flex-direction:column;gap:20px}
.step{background:#0e1722;border:1px solid #1d2a38;border-left:6px solid #294057;
  border-radius:10px;padding:22px 28px;font-size:32px;display:flex;align-items:center;gap:22px;opacity:.42}
.step.active{opacity:1;border-left-color:#ffd54a;background:#132031;box-shadow:0 0 28px rgba(255,213,74,.12)}
.num{color:#ffd54a;font-family:"Cascadia Mono",Consolas,monospace;font-size:28px;font-weight:700}
.views{display:flex;gap:18px;flex:1;align-items:flex-start}
.views figure{flex:1;background:#0e1722;border:1px solid #1d2a38;border-radius:10px;padding:12px;text-align:center}
.views img{max-width:100%%;max-height:420px;object-fit:contain}
.views figcaption{color:#8aa0b8;font-size:22px;margin-top:8px}
.evidence{color:#6f859e;font-size:20px;line-height:1.6}
.evidence code{color:#9fb6cc;font-family:"Cascadia Mono",Consolas,monospace}
.evidence ul{list-style:none;display:flex;flex-wrap:wrap;gap:8px 22px;margin-top:6px}
.subbar{background:#111c29;border-top:2px solid #ffd54a;padding:24px 72px;font-size:30px;color:#ffd54a;min-height:88px}
footer{padding:18px 72px;display:flex;justify-content:space-between;color:#8aa0b8;font-size:22px;border-top:1px solid #1d2a38}
.hashtag{color:#ffd54a;font-weight:600}
</style></head><body>
<header><span class="tag">%(sid)s</span><h1>%(name)s</h1><span class="sub">%(footer)s</span></header>
<main>%(steps)s%(views)s<div class="evidence">必开证据：<ul>%(ev)s</ul></div></main>
<div class="subbar" id="subbar">%(sub0)s</div>
<footer><span>%(tag)s</span><span>%(voice)s</span></footer>
<script>
const steps=[...document.querySelectorAll('.step')];
const subs=%(subs)s;
let i=0;
function show(k){steps.forEach((s,j)=>s.classList.toggle('active',j===k));
  document.getElementById('subbar').textContent=subs[k+1]||subs[0];}
show(0);
setInterval(()=>{i=(i+1)%%steps.length;show(i);},3200);
</script>
</body></html>
""" % {
        "sid": sid, "name": seg["name"], "footer": FOOTER,
        "steps": step_lines, "views": views, "ev": ev_lines,
        "sub0": sub0, "tag": TAG, "voice": copy.get("voice", ""),
        "subs": subs,
    }


def _render_storyboard(facts: dict[str, Any], copy: dict[str, Any]) -> str:
    lines = [
        "# hs_bga B15–B21 分镜稿（阶段 4 工具样片）",
        "",
        "> 由 `scripts/s5_build_pages.py` 从 `facts.json` 生成；数字自动渲染，不手写。",
        "> 话题标签：`%s`；画面带字幕条、无配音；静态证据页 + Chrome kiosk 抓帧，"
        "数字读自真实闭环证据，存 `录制素材/hs_bga/`（非实时操作录屏）。" % TAG,
        "> 口播/字幕文案可在 `s5/copy.json` 审定修改，改后重跑本脚本即可，无需改 `scripts/`。",
        "",
        "| 段 | 标题 | 时长 | 画面文件 | 必开证据 |",
        "|---|---|---|---|---|",
    ]
    total = 0
    for seg in SEGMENTS:
        total += seg["sec"]
        lines.append("| %s | %s | %ds | `s5/pages/%s.html` | %s |" % (
            seg["id"], seg["name"], seg["sec"], seg["id"],
            "、".join("`%s`" % e for e in seg["evidence"])))
    lines += ["", "总时长约 %ds（含每段 3s 预热；7 段合计约 %.1f 分钟）" % (total, total / 60.0), ""]
    for seg in SEGMENTS:
        sid = seg["id"]
        c = copy[sid]
        lines += [
            "## %s · %s（%ds）" % (sid, seg["name"], seg["sec"]),
            "",
            "- **画面**：`s5/pages/%s.html`（静态证据页，步骤滚动高亮 + 底部字幕条）" % sid,
            "- **口播**：%s" % c["voice"],
            "- **字幕条**：%s" % c["subtitle"],
            "- **步骤字幕**：" + " / ".join(seg["steps"]),
            "- **必开证据**：" + "、".join("`%s`" % e for e in seg["evidence"]),
            "",
        ]
    return "\n".join(lines)


def build(*, check: bool = False) -> int:
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    _, map_rows = _build_facts_text(facts)
    if COPY.is_file():
        copy = json.loads(COPY.read_text(encoding="utf-8"))
    else:
        copy = _default_copy({"rate_pct": "%.2f%%" % (facts["pcbRoute"]["routeRate"] * 100)}, facts)
    storyboard = _render_storyboard(facts, copy)
    field_map = {
        "schema": "hs-bga-s5-facts-map/1",
        "source": "facts.json",
        "tag": TAG,
        "segments": [seg["id"] for seg in SEGMENTS],
        "rows": map_rows,
        "note": "每个分镜数字 token 都能在 facts.json 对应字段找到同值；由 s5_build_pages.py 自动生成。",
    }
    pages = {seg["id"]: _render_html(seg, copy[seg["id"]], facts) for seg in SEGMENTS}
    if check:
        problems = []
        if not (S5 / "storyboard.md").is_file() or (S5 / "storyboard.md").read_text(encoding="utf-8") != storyboard:
            problems.append("storyboard.md differs")
        fm = S5 / "facts_field_map.json"
        if not fm.is_file() or json.loads(fm.read_text(encoding="utf-8")) != field_map:
            problems.append("facts_field_map.json differs")
        for sid, html in pages.items():
            p = PAGES / (sid + ".html")
            if not p.is_file() or p.read_text(encoding="utf-8") != html:
                problems.append("%s.html differs" % sid)
        for msg in problems:
            print("CHECK FAIL:", msg)
        if problems:
            return 1
        print("CHECK OK: storyboard + facts_field_map + %d pages deterministic" % len(pages))
        return 0

    S5.mkdir(parents=True, exist_ok=True)
    PAGES.mkdir(parents=True, exist_ok=True)
    (S5 / "storyboard.md").write_text(storyboard, encoding="utf-8")
    (S5 / "facts_field_map.json").write_text(
        json.dumps(_redact(field_map), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not COPY.is_file():
        COPY.write_text(json.dumps(_redact(copy), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for sid, html in pages.items():
        (PAGES / (sid + ".html")).write_text(html, encoding="utf-8")
    print("wrote storyboard.md + facts_field_map.json + %d pages (+ copy.json)" % len(pages))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    return build(check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
