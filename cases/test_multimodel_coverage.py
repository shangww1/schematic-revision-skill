# -*- coding: utf-8 -*-
"""阶段 3：多模型同题复跑口径表守卫（离线，无真实调用）。

- 口径表 15 行：官方网关 4 + 聚合网关 11（阶段 4 起含 CodingPlan 新开放模型），字段齐全（version_sha / sample_id /
  gateway_type / model_id / 是否同题复跑）；
- 没实测的行不得声称已复跑（same_task_rerun=false、evidence_dir=null）；
- 未提供 key 标 NOT_PROVIDED，不得写成已复跑；
- 回填逻辑（PASS/FAIL）用临时目录 + 合成 run_meta 验证；
- 口径表与脚本目标清单一致；表内不得出现密钥形态文本。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import run_multimodel_loop as mm  # noqa: E402

COV_JSON = ROOT / "evidence" / "multimodel_coverage.json"
COV_MD = ROOT / "evidence" / "MULTIMODEL_COVERAGE.md"
REQUIRED_ROW_KEYS = (
    "gateway_type", "provider", "model_id", "key_env", "key_status",
    "same_task_rerun", "version_sha", "sample_id", "status", "evidence_dir",
)


def test_coverage_table_fields_and_counts():
    cov = json.loads(COV_JSON.read_text(encoding="utf-8"))
    assert cov["schema"] == "multimodel-coverage/1"
    assert cov["sample_id"] == mm.SAMPLE_ID
    rows = cov["rows"]
    assert len(rows) == 15
    for r in rows:
        for k in REQUIRED_ROW_KEYS:
            assert k in r, (r.get("target_id"), k)
        assert r["gateway_type"] in ("official", "aggregator")
        assert r["key_status"] in ("PROVIDED", "NOT_PROVIDED")
        assert r["status"] in ("PASS", "FAIL", "PENDING_STAGE4_RERUN", "NOT_PROVIDED")
        assert isinstance(r["same_task_rerun"], bool)
    official = [r for r in rows if r["gateway_type"] == "official"]
    aggregator = [r for r in rows if r["gateway_type"] == "aggregator"]
    assert len(official) == 4 and len(aggregator) == 11
    assert {r["model_id"] for r in official} == {
        "deepseek-flash", "kimi-k3.1-pro", "glm-5.3", "MiniMax-M3.1-Flash"}
    assert {r["model_id"] for r in aggregator} == {
        "doubao-seed-2.1-pro", "glm-5.4", "glm-5.3", "glm-5.2",
        "kimi-k3.1-pro", "kimi-k3.1", "kimi-k3", "kimi-k2.6", "kimi-k3-pro",
        "minimax-m4", "claude-sonnet-4"}
    # 阶段 3 尚未实测：没有任何行可以声称同题复跑
    for r in rows:
        if r["status"] in ("PENDING_STAGE4_RERUN", "NOT_PROVIDED"):
            assert r["same_task_rerun"] is False, r["target_id"]
            assert r["evidence_dir"] is None, r["target_id"]
            assert r["version_sha"] is None, r["target_id"]


def test_coverage_matches_script_targets_and_markdown():
    cov = json.loads(COV_JSON.read_text(encoding="utf-8"))
    script_ids = [(t["gateway_type"], t["provider"], t["model_id"]) for t in mm.ALL_TARGETS]
    table_ids = [(r["gateway_type"], r["provider"], r["model_id"]) for r in cov["rows"]]
    assert script_ids == table_ids
    md = COV_MD.read_text(encoding="utf-8")
    for r in cov["rows"]:
        assert r["model_id"] in md
    for header in ("网关类型", "model_id", "是否同题复跑", "version_sha", "sample_id", "NOT_PROVIDED"):
        assert header in md, header
    # 不得泄露任何密钥形态
    assert not mm._KEY_LIKE_RE.search(md)
    assert not mm._KEY_LIKE_RE.search(COV_JSON.read_text(encoding="utf-8"))


def test_not_provided_rows_never_claim_rerun(monkeypatch, tmp_path):
    monkeypatch.delenv("ARK_API_KEY", raising=False)
    cov = mm.build_coverage(out_root=tmp_path / "out", entries=[], version_sha="0" * 40)
    rows = cov["rows"]
    assert len(rows) == 15
    for r in rows:
        assert r["key_status"] == "NOT_PROVIDED"
        assert r["status"] == "NOT_PROVIDED"
        assert r["same_task_rerun"] is False
        assert r["evidence_dir"] is None


def test_build_coverage_backfills_pass_and_fail(tmp_path):
    out = tmp_path / "out"
    t_ok, t_bad = mm.OFFICIAL_TARGETS[0], mm.OFFICIAL_TARGETS[1]
    d_ok = out / mm.target_dirname(t_ok)
    d_bad = out / mm.target_dirname(t_bad)
    d_ok.mkdir(parents=True)
    d_bad.mkdir(parents=True)
    (d_ok / "run_meta.json").write_text(json.dumps({
        "schema": mm.SCHEMA_RUN, "version_sha": "a" * 40, "sample_id": mm.SAMPLE_ID,
        "gateway_type": "official", "provider": t_ok["provider"],
        "model_id": t_ok["model_id"], "key_status": "PROVIDED",
        "same_task_rerun": True, "ranAt": "2026-12-24T00:00:00Z",
        "status": "PASS", "verdict": "COMMIT", "intentSource": "llm",
        "layoutDiffEquivalent": True, "persisted": True,
        "negativeControlEquivalent": False,
    }), encoding="utf-8")
    (d_bad / "run_meta.json").write_text(json.dumps({
        "schema": mm.SCHEMA_RUN, "version_sha": "a" * 40, "sample_id": mm.SAMPLE_ID,
        "same_task_rerun": True, "status": "PASS", "verdict": "ROLLBACK",
        "intentSource": "llm", "layoutDiffEquivalent": True, "persisted": True,
        "negativeControlEquivalent": False, "error": "verdict not COMMIT",
    }), encoding="utf-8")
    entries = [{"id": t_ok["id"], "vendor": "DeepSeek", "url": "https://example.invalid/chat",
                "apiKey": "dummy"},
               {"id": t_bad["id"], "vendor": "Kimi", "url": "https://example.invalid/chat",
                "apiKey": "dummy"}]
    cov = mm.build_coverage(out_root=out, entries=entries, version_sha="a" * 40)
    by_id = {r["target_id"]: r for r in cov["rows"]}
    ok = by_id[mm.target_key(t_ok)]
    assert ok["status"] == "PASS" and ok["same_task_rerun"] is True
    assert ok["version_sha"] == "a" * 40 and ok["sample_id"] == mm.SAMPLE_ID
    assert ok["evidence_dir"].endswith(mm.target_dirname(t_ok))
    bad = by_id[mm.target_key(t_bad)]
    assert bad["status"] == "FAIL" and bad["same_task_rerun"] is True
    # 未跑的目标仍为 PENDING；key 未提供的仍为 NOT_PROVIDED
    assert by_id["official:glm-5.3"]["status"] in ("PENDING_STAGE4_RERUN", "NOT_PROVIDED")
    assert by_id["official:MiniMax-M3.1-Flash"]["status"] == "NOT_PROVIDED"
    # 渲染与保存
    md = mm.render_markdown(cov)
    assert "PASS" in md and "FAIL" in md
    mm.write_coverage(cov, tmp_path / "cov.json", tmp_path / "cov.md")
    assert json.loads((tmp_path / "cov.json").read_text(encoding="utf-8"))["rows"]


def test_write_coverage_refuses_key_like_token(tmp_path):
    cov = {"schema": mm.SCHEMA_COVERAGE, "rows": [], "note": "leak sk-" + "A" * 24}
    with pytest.raises(RuntimeError):
        mm.write_coverage(cov, tmp_path / "c.json", tmp_path / "c.md")


def test_unknown_target_rejected():
    with pytest.raises(SystemExit):
        mm.find_target("no-such-model")
    # 同名 model 在官方/聚合各有一个：裸 id 必须报歧义，唯一键才可解析
    with pytest.raises(SystemExit):
        mm.find_target("kimi-k3.1-pro")
    assert mm.find_target("official:kimi-k3.1-pro")["provider"] == "kimi"
    assert mm.find_target("aggregator:kimi-k3.1-pro")["provider"] == "ark"
