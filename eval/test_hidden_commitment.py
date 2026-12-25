# -*- coding: utf-8 -*-
"""隐藏层哈希承诺校验（公开、可在外部 clone 中运行；没有 .work 私有目录也能 PASS）。

校验三件事：
1. `evidence/eval_s5/hidden_commitment.json` 结构合法、canary 一致、哈希字段均为 64 位 hex；
2. **公开判分器文件哈希**与承诺时一致（证明隐藏层成绩基于当前公开判分代码，没被偷换）；
3. `evidence/eval_s5/public_run.json` 记录的 `hidden_commitment_sha256` == 该文件当前 sha256
   （证明承诺清单未被事后篡改）。

注意：外部 clone 没有隐藏变体本体，**无法重跑隐藏层**；只能做上述一致性校验。
"""
from __future__ import annotations

import re

import pytest

import common

HEX64 = re.compile(r"^[0-9a-f]{64}$")
COMMITMENT = common.ROOT / "evidence" / "eval_s5" / "hidden_commitment.json"
PUBLIC_RUN = common.ROOT / "evidence" / "eval_s5" / "public_run.json"


def _commitment() -> dict:
    assert COMMITMENT.is_file(), "缺少 evidence/eval_s5/hidden_commitment.json"
    return common.load_json(COMMITMENT)


def test_commitment_structure_and_hashes():
    c = _commitment()
    assert c["schema"] == "s5-hidden-commitment/1"
    assert c["canary"] == common.CANARY
    assert c["state"] == "local_private_only"
    assert HEX64.match(c["private_index_sha256"])
    assert HEX64.match(c["hidden_checks_sha256"])
    variants = c["variants"]
    assert len(variants) >= 10, "隐藏变体数量太少"
    for v in variants:
        assert v["case"] in common.CASE_IDS
        assert v["expect"] in ("accept", "reject")
        assert HEX64.match(v["sha256"]), v["id"]
    res = c["results"]
    assert res["total"] == len(variants)
    assert res["ok"] == res["total"], "隐藏层本地运行未全过：%s" % res
    assert HEX64.match(res["digest"])


def test_public_grader_files_match_commitment():
    c = _commitment()
    hashes = c["public_grader_sha256"]
    assert "eval/grader.py" in hashes and "eval/common.py" in hashes
    for cid in common.CASE_IDS:
        assert "eval/cases/%s/check.py" % cid in hashes
    for rel, want in hashes.items():
        p = common.ROOT / rel
        assert p.is_file(), rel
        assert common.sha256_file(p) == want, "公开判分文件已变（承诺过期）：%s" % rel


def test_public_run_links_hidden_commitment():
    c = _commitment()
    assert PUBLIC_RUN.is_file(), "缺少 evidence/eval_s5/public_run.json"
    run = common.load_json(PUBLIC_RUN)
    assert run.get("hidden_commitment_sha256") == common.sha256_file(COMMITMENT), (
        "public_run.json 记录的 hidden_commitment 哈希与当前文件不一致（需重跑 eval/run_eval.py）")
    assert run["canary"] == c["canary"] == common.CANARY
