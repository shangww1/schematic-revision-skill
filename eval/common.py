# -*- coding: utf-8 -*-
"""eval/ 公共工具：路径、canary、确定性 JSON、快照加载与 sha256 校验、评分汇总。

判分全程离线：只读 `eval/cases/<case>/snapshot/` 的静态 JSON 快照与候选答案 JSON，
不访问 EDA / 网络 / 任何 LLM。所有输出字段经 `sort_keys=True` 稳定排序，不写系统时间。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parent
CASES_DIR = EVAL_DIR / "cases"
CASE_IDS = ("E1", "E2", "E3", "E4", "E5")

SCHEMA_RUN = "s5-eval-run/1"
SCHEMA_GRADE = "s5-eval-grade/1"
SCHEMA_SNAPSHOT = "s5-eval-snapshot/1"


def _load_canary() -> str:
    p = EVAL_DIR / "canary.txt"
    return p.read_text(encoding="utf-8").strip() if p.is_file() else ""


CANARY = _load_canary()


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


TEXT_SUFFIXES = {".json", ".md", ".py", ".txt", ".csv", ".js", ".yml", ".yaml",
                 ".sh", ".html", ".gitignore"}


def normalize_eol(data: bytes) -> bytes:
    """把文本字节的 CRLF 归一成 LF。

    为什么必须做：Windows 上 `core.autocrlf=true` 的 `git clone` 会把仓库里的 LF 文本
    检出成 CRLF，字节级 sha256 会随平台/检出方式变化。eval 的哈希一律对「LF 归一化」
    后的文本计算（二进制文件原样），这样主仓、隔离 clone、Linux 复跑结果完全一致。
    """
    return data.replace(b"\r\n", b"\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    p = Path(path)
    raw = p.read_bytes()
    if p.suffix.lower() in TEXT_SUFFIXES:
        raw = normalize_eol(raw)
    return sha256_bytes(raw)


def text_len(path: str | Path) -> int:
    """文本文件按 LF 归一后的字节数（与 sha256_file 同口径）。"""
    p = Path(path)
    raw = p.read_bytes()
    if p.suffix.lower() in TEXT_SUFFIXES:
        raw = normalize_eol(raw)
    return len(raw)


def netlist_of(obj: Any) -> dict:
    """从快照网表文件取内层 netlist（兼容 CLI invoke 完整信封与纯网表对象）。"""
    if isinstance(obj, dict) and isinstance(obj.get("netlist"), dict):
        return obj["netlist"]
    return obj if isinstance(obj, dict) else {}


def dumps(obj: Any) -> str:
    """确定性序列化：键排序 + 固定缩进 + 中文不转义 + 末尾换行。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def snapshot_dir(case_id: str) -> Path:
    return CASES_DIR / case_id / "snapshot"


def load_snapshot(case_id: str) -> dict[str, Any]:
    """读取并校验某题快照：返回 {"files": {文件名: 解析后的 JSON 或 bytes}, "manifest": ...}。

    任一文件的 sha256 与 manifest 不符即抛 RuntimeError（防止快照被悄悄改过）。
    """
    sd = snapshot_dir(case_id)
    man = load_json(sd / "manifest.json")
    files: dict[str, Any] = {}
    for name, meta in (man.get("files") or {}).items():
        p = sd / name
        raw = p.read_bytes()
        got = sha256_file(p)
        if got != meta.get("sha256"):
            raise RuntimeError("snapshot sha256 mismatch: %s/%s" % (case_id, name))
        files[name] = json.loads(raw.decode("utf-8")) if name.endswith(".json") else raw
    return {"files": files, "manifest": man, "dir": sd}


def load_reference(case_id: str) -> Any:
    return load_json(CASES_DIR / case_id / "reference.json")


def summarize(case_id: str, checks: list[dict[str, Any]]) -> dict[str, Any]:
    """把逐条检查汇总成判分结果：全过才 passed；score = 通过条目比例（0–100）。"""
    total = len(checks)
    passed_n = sum(1 for c in checks if c.get("passed"))
    ok = total > 0 and passed_n == total
    if total == 0:
        score = 0
    elif ok:
        score = 100
    else:
        score = int(round(100.0 * passed_n / total))
        if passed_n == 0:
            score = 0
    codes: list[str] = []
    for c in checks:
        for rc in (c.get("reason_codes") or []):
            if rc not in codes:
                codes.append(str(rc))
    return {
        "case": case_id,
        "passed": ok,
        "score": score,
        "total_checks": total,
        "passed_checks": passed_n,
        "checks": checks,
        "reason_codes": sorted(codes),
    }


def check(name: str, passed: bool, detail: Any = None, reason_codes: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "passed": bool(passed)}
    if reason_codes:
        out["reason_codes"] = sorted({str(c) for c in reason_codes})
    if detail is not None:
        out["detail"] = detail
    return out
