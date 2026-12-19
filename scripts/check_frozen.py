# -*- coding: utf-8 -*-
"""S4-4：冻结项校验（pen_mb 母本 / 证据 / B01–B14 视频零改动）。

基线：commit `22b3da4`（S0–S2 完成、S3/S4 开工前；pen_mb 口径收尾已在该提交内完成）。
校验内容：
  1. `examples/pen_mb/` 与基线 commit 逐文件无差异（git diff --quiet）+ 树 sha256 摘要；
  2. pen_mb 关键证据（真实闭环/负对照/危险探针/落盘/多模型/ECO/VIDEO_SCRIPT.md）与基线无差异；
     并核对 `evidence/real_loop_report.json` 的 netlistStats 仍为 24 / 16 / 77；
  3. 仓库外视频素材 `../录制素材/人工/raw/B01..B14*.mp4`：14 段齐全、sha256 记录、mtime 全部早于
     冻结截止时间（2026-12-19T15:47:02+08:00，即 S3 开工前最后提交时刻）。
  4. 原始仓库 `../schematic-revision-skill/` 只读（可选：若它自身是 git 仓库，记录其当前 HEAD/状态快照，
     不修改；本仓库红线 1 要求"严禁触碰"）。

用法：
    python scripts/check_frozen.py [--out evidence/hs_bga/s4/frozen_check.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "22b3da4"
CUTOFF = "2026-12-19T15:47:02+08:00"
CUTOFF_EPOCH = time.mktime(time.strptime("2026-12-19 15:47:02", "%Y-%m-%d %H:%M:%S"))
VIDEOS_DIR = ROOT.parent / "录制素材" / "人工" / "raw"

FROZEN_EVIDENCE_PATHS = [
    "evidence/real_loop_report.json",
    "evidence/netlist_before.json",
    "evidence/netlist_after_layout.json",
    "evidence/netlist_readback.json",
    "evidence/negative_control.json",
    "evidence/layout_hazard_probe.json",
    "evidence/guard_real_path.json",
    "evidence/disk_persistence.json",
    "evidence/VIDEO_SCRIPT.md",
    "evidence/multimodel",
    "evidence/eco",
]


def _git(*args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)
    return proc.returncode, proc.stdout.strip()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_digest(base: Path) -> tuple[int, str, dict]:
    files = {}
    for p in sorted(base.rglob("*")):
        if p.is_file():
            files[p.relative_to(base).as_posix()] = _sha256(p)
    canonical = "\n".join("%s %s" % (v, k) for k, v in sorted(files.items()))
    return len(files), hashlib.sha256(canonical.encode("utf-8")).hexdigest(), files


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evidence/hs_bga/s4/frozen_check.json")
    ap.add_argument("--videos-dir", default=str(VIDEOS_DIR))
    args = ap.parse_args()

    base_full = _git("rev-parse", BASELINE)[1] or BASELINE
    # 1) git diff：examples/pen_mb + 冻结证据（相对基线 commit）
    paths = ["examples/pen_mb"] + FROZEN_EVIDENCE_PATHS
    rc, changed = _git("diff", "--name-only", BASELINE, "--", *paths)
    git_diff_empty = rc == 0 and changed == ""
    changed_files = [x for x in changed.splitlines() if x]

    n_files, tree_digest, _ = _tree_digest(ROOT / "examples" / "pen_mb")
    report = json.loads((ROOT / "evidence" / "real_loop_report.json").read_text(encoding="utf-8"))
    stats = report["netlistStats"]
    pen_stats_ok = (
        (stats["before"]["components"], stats["before"]["nets"], stats["before"]["endpoints"]) == (24, 16, 77)
        and (stats["afterLayout"]["nets"], stats["afterLayout"]["endpoints"]) == (16, 77)
        and (stats["readback"]["nets"], stats["readback"]["endpoints"]) == (16, 77)
    )

    # 3) 视频素材（仓库外，只读记录 + mtime 判据）
    vdir = Path(args.videos_dir)
    videos = []
    if vdir.is_dir():
        for p in sorted(vdir.glob("B*.mp4")):
            st = p.stat()
            videos.append({
                "name": p.name,
                "size": st.st_size,
                "sha256": _sha256(p),
                "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime)),
                "beforeCutoff": st.st_mtime < CUTOFF_EPOCH,
            })
    names = sorted(v["name"][:3] for v in videos)
    expect_names = ["B%02d" % i for i in range(1, 15)]
    videos_ok = (names == expect_names) and all(v["beforeCutoff"] for v in videos)

    # 4) 原仓库只读快照（如可访问）
    orig = ROOT.parent / "schematic-revision-skill"
    orig_info = {"present": orig.is_dir()}
    if orig.is_dir():
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(orig),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
        if proc.returncode == 0:
            orig_info["head"] = proc.stdout.strip()
            st = subprocess.run(["git", "status", "--porcelain"], cwd=str(orig),
                                capture_output=True, text=True, encoding="utf-8", timeout=60)
            orig_info["dirtyFileCount"] = len([x for x in st.stdout.splitlines() if x.strip()])
        else:
            orig_info["git"] = False

    checks = {
        "gitDiffEmpty": git_diff_empty,
        "penMbStats247716": pen_stats_ok,
        "videos14Frozen": videos_ok,
    }
    verdict = "PASS" if all(checks.values()) else "FAIL"
    doc = {
        "schema": "hs-bga-frozen-check/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": verdict,
        "baselineCommit": base_full,
        "baselineRef": BASELINE,
        "cutoff": CUTOFF,
        "checks": checks,
        "changedFiles": changed_files,
        "frozenScopes": paths,
        "examplesPenMb": {"files": n_files, "treeDigestSha256": tree_digest},
        "penMbNetlistStats": {"before": stats["before"], "afterLayout": stats["afterLayout"],
                              "readback": stats["readback"]},
        "videos": {"dir": "<WORKSPACE>/录制素材/人工/raw", "count": len(videos), "files": videos},
        "originalRepo": orig_info,
        "note": "仓库外视频素材不在 git 管控内：以「14 段齐全 + sha256 记录 + mtime 早于冻结截止」留证；"
                "examples/pen_mb 与 pen_mb 证据以 git diff（相对基线 commit）为准。",
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("verdict=%s checks=%s -> %s" % (verdict, checks, out.relative_to(ROOT).as_posix()))
    if changed_files:
        print("changed:", changed_files[:10])
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
