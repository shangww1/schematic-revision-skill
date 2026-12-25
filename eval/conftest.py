# -*- coding: utf-8 -*-
"""eval/ 离线隔离夹具（不继承 cases/conftest.py）。

- 强制关闭 LLM / 真实 CLI / 真实 LLM 开关，删除 LCEDA_PRO_EXE；
- 把 intent_compiler 的证据路径重定向到 pytest 的 tmp_path，绝不写 canonical 证据；
- 阻断 socket 外连：判分与快照只读本地文件，任何联网即视为测试失败。
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parent
for _p in (str(EVAL_DIR), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


@pytest.fixture(autouse=True)
def eval_offline_guard(monkeypatch, tmp_path):
    for k in ("LLM_ENABLED", "RUN_REAL_CLI", "RUN_REAL_LLM", "RUN_REAL_CLI_ECO",
              "CODEBUDDY_SAFE_DELETE_ENABLED"):
        monkeypatch.setenv(k, "0")
    monkeypatch.delenv("LCEDA_PRO_EXE", raising=False)
    try:
        import intent_compiler

        monkeypatch.setattr(intent_compiler, "EVIDENCE_PATH", tmp_path / "llm_call.json")
        monkeypatch.setattr(intent_compiler, "FALLBACK_EVIDENCE_PATH",
                            tmp_path / "llm_call_fallback.json")
    except Exception:  # noqa: BLE001 - 仅测试隔离，不因导入失败让整个套件挂掉
        pass

    def _deny(*_a, **_kw):
        raise RuntimeError("eval/ forbids network access")

    monkeypatch.setattr(socket.socket, "connect", _deny)
    yield
