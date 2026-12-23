# -*- coding: utf-8 -*-
"""阶段 2：给既有 hs_bga PCB 证据离线补齐三字段（不重跑 EDA 客户端）。

背景：阶段 2 不重跑真实 hs_bga PCB 闭环（约 40 分钟，留待阶段 4 统一重跑）。
新字段（`rule_set_sha256` / `disabled_categories` / `constraint_gate`）先由本脚本
**离线重算**写进 `evidence/hs_bga/pcb/{commit,rollback}/pcb_run_report.json` 的
P5/P6/P10 `detail`，并标 `computedBy = "offline-recompute..."` 与
`pendingStage4Rerun = true`，待阶段 4 真实重跑覆盖（届时 orchestrator 原生写入）。

做法：
1. 读 `rules/pcb-rules.hs_bga.json`、`evidence/hs_bga/s2/summary.json`、
   每个 run 目录的 `review_after.json` / `drc_before.json` / `drc_after.json`；
2. 用 `src/rule_baseline.build_constraint_gate()` 生成三字段（与 orchestrator 同一实现）；
3. 写入 `pcb_run_report.json` 的 `P5.detail` / `P6.detail` / `P10.detail`（只增不改既有字段）；
4. 重建该 run 目录的 `MANIFEST.sha256.json`（与 `pcb_orchestrator._write_manifest` 同格式）。

用法：
    python scripts/pcb_gate_fields.py            # 回填 + 重建两目录 MANIFEST
    python scripts/pcb_gate_fields.py --check    # 只读检查字段是否已存在
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import rule_baseline as rb  # noqa: E402

EVID = ROOT / "evidence" / "hs_bga"
RUNS = ("pcb/commit", "pcb/rollback")
RULES_HS = ROOT / "rules" / "pcb-rules.hs_bga.json"
S2_SUMMARY = EVID / "s2" / "summary.json"


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json(p: Path, obj: dict) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _rebuild_run_manifest(run_dir: Path) -> Path:
    files: dict[str, dict] = {}
    for p in sorted(run_dir.iterdir()):
        if not p.is_file() or p.name == "MANIFEST.sha256.json":
            continue
        files[p.name] = {"sha256": _sha256(p), "size": p.stat().st_size}
    out = run_dir / "MANIFEST.sha256.json"
    _write_json(out, {"schema": "pcb-manifest/1",
                      "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                      "files": files})
    return out


def _load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def build_fields(run_dir: Path, rules_doc: dict, hs_summary: dict | None,
                 rules_sha: str) -> tuple[str, list[str], dict]:
    review = _load(run_dir / "review_after.json") if (run_dir / "review_after.json").is_file() else None
    drc_docs = []
    for name in ("drc_before.json", "drc_after.json"):
        p = run_dir / name
        if p.is_file():
            drc_docs.append(_load(p))
    disabled = rb.derive_disabled_categories(drc_docs, rules_doc)
    gate = rb.build_constraint_gate(
        rules_doc, review_doc=review, highspeed_summary=hs_summary,
        drc_docs=drc_docs, rule_set_sha256=rules_sha,
        computed_by="offline-recompute (scripts/pcb_gate_fields.py)",
        pending_stage4_rerun=True,
    )
    return rules_sha, disabled, gate


def main() -> int:
    check_only = "--check" in sys.argv
    rules_doc = _load(RULES_HS)
    hs_summary = _load(S2_SUMMARY) if S2_SUMMARY.is_file() else None
    bl = rb.verify_rules_file(RULES_HS)
    rules_sha = bl.get("sha256") or _sha256(RULES_HS)

    if check_only:
        bad = 0
        for rel in RUNS:
            rep = _load(EVID / rel / "pcb_run_report.json")
            for k in ("P5", "P6", "P10"):
                d = ((rep.get(k) or {}).get("detail") or {})
                has = all(f in d for f in ("rule_set_sha256", "disabled_categories", "constraint_gate"))
                print("%s %s: %s" % (rel, k, "fields present" if has else "MISSING"))
                if not has:
                    bad += 1
        return 0 if bad == 0 else 1

    for rel in RUNS:
        run_dir = EVID / rel
        rep_path = run_dir / "pcb_run_report.json"
        if not rep_path.is_file():
            print("skip (no report):", rel)
            continue
        rep = _load(rep_path)
        sha, disabled, gate = build_fields(run_dir, rules_doc, hs_summary, rules_sha)
        touched = []
        for k in ("P5", "P6", "P10"):
            node = rep.get(k)
            if not isinstance(node, dict) or not isinstance(node.get("detail"), dict):
                continue
            node["detail"]["rule_set_sha256"] = sha
            node["detail"]["disabled_categories"] = list(disabled)
            node["detail"]["constraint_gate"] = copy.deepcopy(gate)
            touched.append(k)
        _write_json(rep_path, rep)
        man = _rebuild_run_manifest(run_dir)
        print("%s: fields -> %s | manifest rebuilt: %s" % (rel, touched, man.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
