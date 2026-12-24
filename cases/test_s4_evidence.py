# -*- coding: utf-8 -*-
"""阶段 4：代码冻结版本守卫 + S4 证据守卫（在冻结提交 F 内一次写好）。

- 多模型口径表所有 PASS 行 `version_sha == version_sha_base == F`，且 F 之后
  `src/ scripts/ rules/ cases/ pcb_cases/` 零差异（证明「同一作品版本」）；
- S4 多模型 PASS 行证据齐全（real_loop_report / negative_control / llm_call）且 intentSource=llm；
- `mode_a_stage4` 两模式 COMMIT + diff=0（若已生成则断言，未生成 skip）；
- `s5/facts_field_map.json` 每个数字 token 在 facts.json 对应路径值一致（S5 生成后启用）；
- `storyboard.md` 含话题标签与 7 段标题；`s5_build_pages.py --check` 确定性通过。
"""
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "evidence"
HS = EVID / "hs_bga"
S5 = HS / "s5"
CODE_DIRS = ("src/", "scripts/", "rules/", "cases/", "pcb_cases/")


def _j(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _frozen_commit() -> str:
    """从口径表 version_sha_base 取代码冻结提交 F（证据 commit 后该值不变）。"""
    cov = _j(EVID / "multimodel_coverage.json")
    return str(cov.get("version_sha_base") or "")


def test_code_tree_unchanged_since_frozen_commit():
    """口径表出现 PASS 行后，记录的代码冻结提交 F 之后代码目录零 diff（仅证据/文档提交）。"""
    cov = _j(EVID / "multimodel_coverage.json")
    if not any(r["status"] == "PASS" for r in cov["rows"]):
        pytest.skip("S4.3 多模型尚未产出 PASS 行（代码冻结 F 尚未确立）")
    f = _frozen_commit()
    assert len(f) == 40 and all(c in "0123456789abcdef" for c in f.lower()), f
    p = subprocess.run(["git", "diff", "--name-only", f, "--", *CODE_DIRS],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=30)
    changed = [ln for ln in (p.stdout or "").splitlines() if ln.strip()]
    assert not changed, "F 之后代码目录有改动：%s" % changed


def test_multimodel_pass_rows_version_and_evidence():
    cov = _j(EVID / "multimodel_coverage.json")
    f = _frozen_commit()
    rows = cov["rows"]
    official = [r for r in rows if r["gateway_type"] == "official"]
    aggregator = [r for r in rows if r["gateway_type"] == "aggregator"]
    assert len(official) == 4 and len(aggregator) >= 11 and len(rows) == len(official) + len(aggregator)
    for r in rows:
        if r["status"] != "PASS":
            continue
        assert r["version_sha"] == f == cov["version_sha_base"], r["target_id"]
        assert r["same_task_rerun"] is True and r["evidence_dir"], r["target_id"]
        ev = ROOT / r["evidence_dir"]
        for name in ("real_loop_report.json", "negative_control.json", "llm_call.json", "run_meta.json"):
            assert (ev / name).is_file(), (r["target_id"], name)
        meta = _j(ev / "run_meta.json")
        assert meta["version_sha"] == f and meta["intentSource"] == "llm"
        assert meta["verdict"] == "COMMIT"


def test_mode_a_stage4_two_modes():
    base = EVID / "mode_a_stage4"
    if not (base / "s4_penmb_summary.json").is_file():
        pytest.skip("S4.2 pen_mb 验证尚未生成")
    summary = _j(base / "s4_penmb_summary.json")
    rows = summary["results"]
    assert {r["mode"] for r in rows} == {"safe-carrier", "move+reattach"}
    for r in rows:
        assert r["status"] == "PASS" and r["verdict"] == "COMMIT"
        assert r["intentSource"] == "llm" and r["equivalent"] is True
        assert r["pinLandingOrphan"] == 0 and r["persisted"] is True
        assert (EVID.parent / r["evidenceDir"] / "real_loop_report.json").is_file()
    eco = summary.get("eco")
    assert eco and eco["ok"] is True and eco["verdict"] == "COMMIT"
    assert eco["equivalent"] is True and eco["identityPreserved"] is True
    assert (EVID.parent / eco["evidenceDir"]).is_dir()


def test_s5_facts_field_map_and_storyboard():
    if not (S5 / "facts_field_map.json").is_file():
        pytest.skip("S5 分镜尚未生成")
    facts = _j(HS / "facts.json")
    fm = _j(S5 / "facts_field_map.json")
    assert fm["schema"] == "hs-bga-s5-facts-map/1"
    assert fm["segments"] == ["B%d" % i for i in range(15, 22)]
    assert fm["tag"] == "#嘉立创EDA AI生态热身赛"
    for row in fm["rows"]:
        cur = facts
        for part in row["facts_path"].split("."):
            cur = cur[part]
        tok = ("%.2f%%" % (cur * 100)) if row["facts_path"] == "pcbRoute.routeRate" else str(cur)
        assert tok == row["token"], row
    sb = (S5 / "storyboard.md").read_text(encoding="utf-8")
    assert "#嘉立创EDA AI生态热身赛" in sb
    for sid in fm["segments"]:
        assert "## %s ·" % sid in sb


def test_s5_pages_deterministic():
    if not (S5 / "pages" / "B15.html").is_file():
        pytest.skip("S5 页面尚未生成")
    import sys
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "s5_build_pages.py"), "--check"],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, (p.stdout + p.stderr)[-500:]
    for sid in ("B%d" % i for i in range(15, 22)):
        html = (S5 / "pages" / (sid + ".html")).read_text(encoding="utf-8")
        assert "#嘉立创EDA AI生态热身赛" in html
        assert "data-i=" in html and 'id="subbar"' in html
    b16 = (S5 / "pages" / "B16.html").read_text(encoding="utf-8")
    assert "../../schematic/views/POWER_USB.png" in b16
