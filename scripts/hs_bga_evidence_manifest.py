# -*- coding: utf-8 -*-
"""S4-1：为 `evidence/hs_bga/` 生成 / 校验全树哈希清单（MANIFEST.sha256.json）。

用法：
    python scripts/hs_bga_evidence_manifest.py            # 重新生成清单
    python scripts/hs_bga_evidence_manifest.py --verify   # 只校验（不写盘；任何不一致退出码 1）

清单覆盖 `evidence/hs_bga/` 下所有证据文件（不含 MANIFEST 自身与两份运行记录
`s4/regression_report.json` / `s4/frozen_check.json`），相对路径用 posix 分隔，
记录 sha256 / size / mtime（UTC ISO）。证据可由脚本或真实 EDA 重跑复现，清单只记录现状，
不参与证据本身的生成。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "evidence" / "hs_bga"
MANIFEST = EVID / "MANIFEST.sha256.json"
SCHEMA = "hs-bga-evidence-manifest/1"
# 运行产物（每次重跑都会带新时间戳/新回归计数）：不纳入清单，避免"报告写入→清单失效"的循环。
# 它们的可复现性由 scripts/check_frozen.py、回归脚本本身与 s4/s4_report.md 说明。
RUNTIME_OUTPUTS = {"s4/regression_report.json", "s4/frozen_check.json"}
# 前缀排除（目录级）：s5/pages/ 下由 s5_build_pages.py 生成的静态 HTML 页面，
# 每次重生成会带细节变化；页面可复现性由生成器 + --check 模式保证，不纳入清单。
RUNTIME_OUTPUT_PREFIXES = ("s5/pages/",)


def _is_excluded(rel: str) -> bool:
    return rel in RUNTIME_OUTPUTS or rel.startswith(RUNTIME_OUTPUT_PREFIXES)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build() -> dict:
    files = {}
    for p in sorted(EVID.rglob("*")):
        if not p.is_file() or p == MANIFEST:
            continue
        rel = p.relative_to(EVID).as_posix()
        if _is_excluded(rel):
            continue
        st = p.stat()
        files[rel] = {
            "sha256": _sha256(p),
            "size": st.st_size,
            "mtime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime)),
        }
    return {
        "schema": SCHEMA,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "root": "evidence/hs_bga",
        "fileCount": len(files),
        "excludedRuntimeOutputs": sorted(RUNTIME_OUTPUTS),
        "excludedRuntimeOutputPrefixes": list(RUNTIME_OUTPUT_PREFIXES),
        "files": files,
    }


def verify() -> list[str]:
    problems: list[str] = []
    if not MANIFEST.is_file():
        return ["missing MANIFEST: %s" % MANIFEST]
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if man.get("schema") != SCHEMA:
        problems.append("unexpected schema: %r" % man.get("schema"))
    files = man.get("files") or {}
    on_disk = {p.relative_to(EVID).as_posix() for p in EVID.rglob("*")
               if p.is_file() and p != MANIFEST and not _is_excluded(p.relative_to(EVID).as_posix())}
    for rel in sorted(on_disk - set(files)):
        problems.append("unlisted file: %s" % rel)
    for rel in sorted(set(files) - on_disk):
        problems.append("missing file: %s" % rel)
    for rel, meta in sorted(files.items()):
        p = EVID / rel
        if not p.is_file():
            continue
        if p.stat().st_size != meta.get("size"):
            problems.append("size mismatch: %s" % rel)
        elif _sha256(p) != meta.get("sha256"):
            problems.append("sha256 mismatch: %s" % rel)
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="只校验不写盘")
    args = ap.parse_args()
    if args.verify:
        problems = verify()
        for msg in problems:
            print("FAIL:", msg)
        if problems:
            print("FAILED: %d problem(s)" % len(problems))
            return 1
        n = len(json.loads(MANIFEST.read_text(encoding="utf-8")).get("files") or {})
        print("OK: %d files match" % n)
        return 0
    doc = build()
    MANIFEST.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote %s (%d files)" % (MANIFEST.relative_to(ROOT).as_posix(), doc["fileCount"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
