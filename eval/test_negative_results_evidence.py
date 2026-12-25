# -*- coding: utf-8 -*-
"""NEGATIVE_RESULTS.md 与机器可读清单的一致性校验（防手抄漂移 / 防伪造证据）。

- 清单 schema / canary / 条目数；
- 文档表格每行四栏非空、ID 与证据路径与清单一致；
- level=raw_json → 逐条断言磁盘 JSON（严格相等，布尔用 is 比较）；
- level=report_section → 只允许 md_contains 断言（不声称有原始 JSON），
  并核对旁证 corroborating 的 JSON 字段；防「报告记录冒充原始日志」。
"""
from __future__ import annotations

import common

MANIFEST = common.EVAL_DIR / "negative_results_manifest.json"
REQUIRED_COLUMNS = ("结论", "证据", "根因", "已试替代")


def _manifest() -> dict:
    return common.load_json(MANIFEST)


def _get_path(doc, path: str):
    cur = doc
    for part in path.split("."):
        cur = cur[part]
    return cur


def _strict_eq(actual, expected) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual is expected
    if isinstance(expected, float) and isinstance(actual, (int, float)):
        return abs(float(actual) - float(expected)) < 1e-9
    return actual == expected


def _check_json_assertion(base_doc, a: dict) -> None:
    got = _get_path(base_doc, a["json_path"])
    if "where" in a:
        assert isinstance(got, list), "where 断言要求 %s 是列表" % a["json_path"]
        matches = [it for it in got if isinstance(it, dict)
                   and all(it.get(k) == v for k, v in a["where"].items())]
        assert matches, "在 %s 找不到 %s" % (a["json_path"], a["where"])
        for field, want in (a["expected"] or {}).items():
            assert _strict_eq(matches[0].get(field), want), (
                a["json_path"], a["where"], field, matches[0].get(field), want)
    elif "contains" in a:
        assert isinstance(got, str) and a["contains"] in got, (a["json_path"], a["contains"])
    else:
        assert _strict_eq(got, a["expected"]), (a["json_path"], got, a["expected"])


def _table_rows(doc_text: str) -> dict:
    rows = {}
    for ln in doc_text.splitlines():
        if ln.startswith("| N") and "|" in ln:
            parts = [x.strip() for x in ln.strip().strip("|").split("|")]
            if len(parts) >= 5:
                rows[parts[0]] = parts
    return rows


def test_manifest_and_doc_table_consistent():
    m = _manifest()
    assert m["schema"] == "s5-negative-results/1"
    assert m["canary"] == common.CANARY
    doc_path = common.ROOT / m["doc"]
    assert doc_path.is_file(), "缺少 %s" % m["doc"]
    text = doc_path.read_text(encoding="utf-8")
    for col in REQUIRED_COLUMNS:
        assert col in text, "文档缺四栏表头：%s" % col
    items = m["items"]
    assert len(items) >= 12, len(items)
    assert len({it["id"] for it in items}) == len(items), "ID 有重复"
    rows = _table_rows(text)
    for it in items:
        assert it["id"] in rows, "文档表格缺 %s 行" % it["id"]
        parts = rows[it["id"]]
        # | ID | 结论 | 证据 | 根因 | 已试替代 | 证据等级 |
        assert len(parts) >= 6, (it["id"], parts)
        for idx, col in ((1, "结论"), (2, "证据"), (3, "根因"), (4, "已试替代")):
            assert parts[idx].strip(), "%s 的 %s 栏为空" % (it["id"], col)
        assert it["evidence_path"] in parts[2], "%s 的证据栏未写到清单路径 %s" % (it["id"], it["evidence_path"])
        assert parts[5].strip() == it["level"], "%s 证据等级列与清单不一致" % it["id"]


def test_each_item_evidence_exists_and_assertions_hold():
    m = _manifest()
    for it in m["items"]:
        p = common.ROOT / it["evidence_path"]
        assert p.is_file(), "%s 证据不存在：%s" % (it["id"], it["evidence_path"])
        level = it["level"]
        assert level in ("raw_json", "report_section"), (it["id"], level)
        if level == "raw_json":
            doc = common.load_json(p)
            for a in it["assertions"]:
                assert "json_path" in a, "%s raw_json 断言缺 json_path" % it["id"]
                _check_json_assertion(doc, a)
        else:
            text = p.read_text(encoding="utf-8")
            for a in it["assertions"]:
                assert "json_path" not in a, (
                    "%s 标 report_section 却声称有原始 JSON 断言（不得把报告记录当原始日志）" % it["id"])
                assert a.get("md_contains"), (it["id"], a)
                assert a["md_contains"] in text, (it["id"], a["md_contains"])
        for c in it.get("corroborating") or []:
            cp = common.ROOT / c["evidence_path"]
            assert cp.is_file(), (it["id"], c["evidence_path"])
            _check_json_assertion(common.load_json(cp), c)
