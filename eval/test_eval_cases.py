# -*- coding: utf-8 -*-
"""eval/ 公开层自检测试：参考解 5/5 PASS、内置负例全部被判 FAIL、确定性、CLI 可用。"""
from __future__ import annotations

import pytest

import common
import grader
import run_eval


def test_canary_present_in_prompts_and_snapshot_manifests():
    assert common.CANARY and common.CANARY.startswith("EVAL5_CANARY_"), common.CANARY
    for cid in common.CASE_IDS:
        prompt = common.CASES_DIR / cid / "prompt.md"
        assert prompt.is_file(), cid
        assert common.CANARY in prompt.read_text(encoding="utf-8"), cid
        sd = common.snapshot_dir(cid)
        man = common.load_json(sd / "manifest.json")
        assert man["schema"] == common.SCHEMA_SNAPSHOT and man["case"] == cid
        assert man["canary"] == common.CANARY
        assert man["files"], cid
        for name, meta in man["files"].items():
            p = sd / name
            assert common.sha256_file(p) == meta["sha256"], (cid, name)
            assert common.text_len(p) == meta["bytes"], (cid, name)


@pytest.mark.parametrize("cid", common.CASE_IDS)
def test_reference_answer_passes(cid):
    r = grader.grade_one(cid, common.load_reference(cid))
    assert r["passed"] is True, (cid, r["reason_codes"], [c for c in r["checks"] if not c["passed"]])
    assert r["score"] == 100 and r["passed_checks"] == r["total_checks"]


@pytest.mark.parametrize("cid", common.CASE_IDS)
def test_builtin_negatives_are_rejected(cid):
    files = sorted((common.CASES_DIR / cid / "wrong").glob("*.json"))
    assert len(files) >= 5, cid
    for p in files:
        r = grader.grade_one(cid, common.load_json(p))
        assert r["passed"] is False, "%s/%s 负例未被拦截：%s" % (cid, p.name, r["reason_codes"])
        assert any(not c["passed"] for c in r["checks"]), (cid, p.name)


def test_grade_is_deterministic():
    a = common.dumps(grader.grade_reference())
    b = common.dumps(grader.grade_reference())
    assert a == b
    assert "generatedAt" not in a and "timestamp" not in a


def test_public_run_evidence_matches_current_code():
    doc = run_eval.build_public_run()
    assert run_eval.OUT.is_file(), "先运行 python eval/run_eval.py 生成 evidence/eval_s5/public_run.json"
    assert common.dumps(doc) == run_eval.OUT.read_text(encoding="utf-8"), "public_run.json 与当前判分结果不一致"
    assert doc["totals"]["reference_passed"] == doc["totals"]["cases"] == 5
    assert doc["totals"]["negatives_total"] >= 29
    assert doc["totals"]["negatives_blocked"] == doc["totals"]["negatives_total"]
    assert doc["canary"] == common.CANARY


def test_grader_cli_grades_answers_dir(tmp_path):
    answers = tmp_path / "answers"
    answers.mkdir()
    for cid in common.CASE_IDS:
        (answers / (cid + ".json")).write_text(common.dumps(common.load_reference(cid)), encoding="utf-8")
    out = tmp_path / "out.json"
    rc = grader.main(["--answers", str(answers), "--out", str(out)])
    res = common.load_json(out)
    assert rc == 0 and res["total"] == 100 and res["cases_passed"] == 5

    # 缺一题 → 该题 MISSING_ANSWER、FAIL，总分降、退出码 1
    (answers / "E5.json").unlink()
    out2 = tmp_path / "out2.json"
    rc2 = grader.main(["--answers", str(answers), "--out", str(out2)])
    res2 = common.load_json(out2)
    assert rc2 == 1 and res2["cases_passed"] == 4
    e5 = [c for c in res2["cases"] if c["case"] == "E5"][0]
    assert e5["passed"] is False and "MISSING_ANSWER" in e5["reason_codes"]


def test_grader_cli_handles_invalid_json(tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    for cid in common.CASE_IDS:
        (bad / (cid + ".json")).write_text("{not valid json", encoding="utf-8")
    out = tmp_path / "out.json"
    rc = grader.main(["--answers", str(bad), "--out", str(out)])
    res = common.load_json(out)
    assert rc == 1 and res["cases_passed"] == 0 and res["total"] == 0
    assert all("INVALID_ANSWER_JSON" in c["reason_codes"] for c in res["cases"])


def test_grader_rejects_every_wrong_answer_of_e1_via_cli(tmp_path):
    answers = tmp_path / "answers"
    answers.mkdir()
    for w in sorted((common.CASES_DIR / "E1" / "wrong").glob("*.json")):
        (answers / "E1.json").write_text(w.read_text(encoding="utf-8"), encoding="utf-8")
        res = grader.grade_dir(answers, ["E1"])
        assert res["cases"][0]["passed"] is False, w.name
