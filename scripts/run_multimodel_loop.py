# -*- coding: utf-8 -*-
"""阶段 3：同题多模型批量跑批脚本 + 口径表生成（一键复跑）。

用法：
    # 1) 只生成口径表（不调用模型/EDA；阶段 3 用它建表）
    python scripts/run_multimodel_loop.py --coverage-only

    # 2) 全部已提供 key 的目标各跑一次完整真实 CLI 闭环（阶段 4 代码冻结后正式跑）
    python scripts/run_multimodel_loop.py

    # 3) 只跑某一家冒烟（输出写 .work，不碰仓库证据）
    python scripts/run_multimodel_loop.py --only deepseek-flash \\
        --out-root .work/multimodel_smoke --coverage-out .work/multimodel_smoke/coverage.json

口径（与 ACCEPTANCE.md G9 一致）：
- 同一作品版本（`version_sha` = git HEAD）、同一组测试样例（`sample_id` = pen_mb-24c-16n-77e）、
  同一条意图；每个目标独立工作副本 + 独立证据目录 + 独立子进程 env；
- 通过标准：status=PASS、verdict=COMMIT、intentSource=llm、layoutDiff.equivalent=true、
  负对照 equivalent=false、diskEvidence.persisted=true；
- 官方网关 4 家（models.json）与聚合网关 4 个 model id **分开列示、不混算**；
- 密钥只从本机 models.json / 进程环境变量读取后注入子进程 env，不打印、不落盘；
  未提供 key 的目标标 `NOT_PROVIDED`，不得写成已复跑。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

SCHEMA_RUN = "multimodel-run/1"
SCHEMA_COVERAGE = "multimodel-coverage/1"
SAMPLE_ID = "pen_mb-24c-16n-77e"
DEFAULT_INTENT = "把 I2C 相关器件聚拢，其它别动"
DEFAULT_OUT_ROOT = "evidence/multimodel_s4"
DEFAULT_COVERAGE_JSON = "evidence/multimodel_coverage.json"
DEFAULT_COVERAGE_MD = "evidence/MULTIMODEL_COVERAGE.md"
ARK_PLAN_BASE_URL = "https://ark.cn-beijing.volces.com/api/plan/v3"

# 目标清单：官方网关（models.json 里存在）与聚合网关（ARK_* 环境变量）分开列示
OFFICIAL_TARGETS = [
    {"id": "deepseek-flash", "provider": "deepseek", "model_id": "deepseek-flash",
     "gateway_type": "official", "vendor": "DeepSeek", "key_env": "DEEPSEEK_API_KEY",
     "key_source": "models.json", "extra_env": {}},
    {"id": "kimi-k3.1-pro", "provider": "kimi", "model_id": "kimi-k3.1-pro",
     "gateway_type": "official", "vendor": "月之暗面", "key_env": "KIMI_API_KEY",
     "key_source": "models.json",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "glm-5.3", "provider": "zhipu", "model_id": "glm-5.3",
     "gateway_type": "official", "vendor": "智谱", "key_env": "ZHIPU_API_KEY",
     "key_source": "models.json",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300", "LLM_MAX_TOKENS": "16000"}},
    {"id": "MiniMax-M3.1-Flash", "provider": "minimax", "model_id": "MiniMax-M3.1-Flash",
     "gateway_type": "official", "vendor": "MiniMax", "key_env": "MINIMAX_API_KEY",
     "key_source": "models.json",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
]
ARK_TARGETS = [
    {"id": "doubao-seed-2.1-pro", "provider": "ark", "model_id": "doubao-seed-2.1-pro",
     "gateway_type": "aggregator", "vendor": "字节（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env", "extra_env": {}},
    {"id": "glm-5.4", "provider": "ark", "model_id": "glm-5.4",
     "gateway_type": "aggregator", "vendor": "智谱（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env", "extra_env": {}},
    {"id": "kimi-k3.1-pro", "provider": "ark", "model_id": "kimi-k3.1-pro",
     "gateway_type": "aggregator", "vendor": "月之暗面（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TEMPERATURE": "1", "LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "minimax-m4", "provider": "ark", "model_id": "minimax-m4",
     "gateway_type": "aggregator", "vendor": "MiniMax（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_NO_RESPONSE_FORMAT": "1"}},
    # ---- 阶段 4 新增：CodingPlan 当前开放的新模型（2026-12-24 探测确认 200） ----
    # glm-5.x 为思考型模型：放宽 token 预算并允许一次截断重试
    {"id": "glm-5.3", "provider": "ark", "model_id": "glm-5.3",
     "gateway_type": "aggregator", "vendor": "智谱（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300", "LLM_MAX_TOKENS": "16000"}},
    {"id": "glm-5.2", "provider": "ark", "model_id": "glm-5.2",
     "gateway_type": "aggregator", "vendor": "智谱（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300", "LLM_MAX_TOKENS": "16000"}},
    # kimi 系列只接受 temperature=1
    {"id": "kimi-k3.1", "provider": "ark", "model_id": "kimi-k3.1",
     "gateway_type": "aggregator", "vendor": "月之暗面（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TEMPERATURE": "1", "LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "kimi-k3", "provider": "ark", "model_id": "kimi-k3",
     "gateway_type": "aggregator", "vendor": "月之暗面（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TEMPERATURE": "1", "LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "kimi-k2.6", "provider": "ark", "model_id": "kimi-k2.6",
     "gateway_type": "aggregator", "vendor": "月之暗面（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TEMPERATURE": "1", "LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "kimi-k3-pro", "provider": "ark", "model_id": "kimi-k3-pro",
     "gateway_type": "aggregator", "vendor": "月之暗面（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TEMPERATURE": "1", "LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
    {"id": "claude-sonnet-4", "provider": "ark", "model_id": "claude-sonnet-4",
     "gateway_type": "aggregator", "vendor": "Anthropic（火山方舟 Code Plan）",
     "key_env": "ARK_API_KEY", "key_source": "env",
     "extra_env": {"LLM_TRUNCATION_RETRY": "1", "LLM_TIMEOUT": "300"}},
]
ALL_TARGETS = OFFICIAL_TARGETS + ARK_TARGETS

# 清理父进程可能残留的覆盖变量，保证每个目标的 env 只来自本目标的配置
_ENV_KEYS_TO_CLEAR = (
    "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_PROVIDER",
    "LLM_TEMPERATURE", "LLM_MAX_TOKENS", "LLM_TIMEOUT", "LLM_TRUNCATION_RETRY",
    "LLM_NO_RESPONSE_FORMAT", "LLM_ENABLED",
    "DEEPSEEK_API_KEY", "DEEPSEEK_API_URL", "DEEPSEEK_MODEL",
    "KIMI_API_KEY", "KIMI_BASE_URL", "KIMI_MODEL",
    "ZHIPU_API_KEY", "ZHIPU_BASE_URL", "ZHIPU_MODEL",
    "MINIMAX_API_KEY", "MINIMAX_BASE_URL", "MINIMAX_MODEL",
    "ARK_API_KEY", "ARK_BASE_URL", "ARK_MODEL",
)

_KEY_LIKE_RE = re.compile(r"(sk-[A-Za-z0-9]{20,}|[0-9a-f]{32}\.[A-Za-z0-9]{16}|ark-[0-9a-f\-]{20,})")


def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(model))


def target_dirname(target: dict[str, Any]) -> str:
    """证据子目录：<provider>_<model_slug>（与既有 evidence/multimodel 命名一致）。"""
    return "%s_%s" % (target["provider"], _slug(target["model_id"]))


def target_key(target: dict[str, Any]) -> str:
    """唯一目标键：<gateway_type>:<id>（kimi-k3.1-pro 在官方/聚合各有一个，必须区分）。"""
    return "%s:%s" % (target["gateway_type"], target["id"])


def find_target(target_id: str) -> dict[str, Any]:
    for t in ALL_TARGETS:
        if target_key(t) == target_id:
            return t
    matches = [t for t in ALL_TARGETS if t["id"] == target_id]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise SystemExit("ambiguous target id %r; use one of: %s" % (
            target_id, ", ".join(target_key(t) for t in matches)))
    raise SystemExit("unknown target id: %s (available: %s)" % (
        target_id, ", ".join(target_key(t) for t in ALL_TARGETS)))


def git_head() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=15)
        return out.stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _rel(path: str | Path) -> str:
    p = Path(path)
    try:
        return p.resolve().relative_to(ROOT.resolve()).as_posix()
    except Exception:  # noqa: BLE001
        return "<OUT>/" + p.name


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_models_entries() -> list[dict[str, Any]]:
    try:
        import load_models_env as loader

        return loader.load_config()
    except Exception:  # noqa: BLE001 - 无本机配置时按未提供处理
        return []


def target_env(target: dict[str, Any], entries: list[dict[str, Any]] | None = None) -> tuple[dict[str, str], dict[str, Any]]:
    """构造该目标的子进程 env（按键名注入；返回值绝不包含可打印的 key 摘要）。"""
    info: dict[str, Any] = {
        "key_env": target["key_env"],
        "key_source": target["key_source"],
        "key_status": "NOT_PROVIDED",
    }
    env: dict[str, str] = {"LLM_ENABLED": "1"}
    if target["provider"] == "ark":
        key = os.environ.get("ARK_API_KEY", "")
        if key:
            env.update({
                "LLM_PROVIDER": "ark",
                "ARK_API_KEY": key,
                "ARK_BASE_URL": os.environ.get("ARK_BASE_URL") or ARK_PLAN_BASE_URL,
                "ARK_MODEL": target["model_id"],
            })
            info["key_status"] = "PROVIDED"
    else:
        entries = entries if entries is not None else _load_models_entries()
        entry = next((e for e in entries if str(e.get("id")) == target["id"]), None)
        if entry:
            import load_models_env as loader

            provider = loader.provider_of(entry)
            key_env, url_env, model_env = loader.env_names(provider)
            key = os.environ.get(key_env) or str(entry.get("apiKey") or "")
            if key:
                env.update({
                    "LLM_PROVIDER": provider,
                    key_env: key,
                    url_env: str(entry.get("url") or ""),
                    model_env: str(entry.get("id") or target["model_id"]),
                })
                info["key_env"] = key_env
                info["key_status"] = "PROVIDED"
    env.update({k: str(v) for k, v in (target.get("extra_env") or {}).items()})
    return env, info


def read_run_meta(out_root: Path, target: dict[str, Any]) -> dict[str, Any] | None:
    meta_path = out_root / target_dirname(target) / "run_meta.json"
    if not meta_path.is_file():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def build_coverage(
    *,
    out_root: str | Path = DEFAULT_OUT_ROOT,
    entries: list[dict[str, Any]] | None = None,
    version_sha: str | None = None,
    sample_id: str = SAMPLE_ID,
    intent: str = DEFAULT_INTENT,
) -> dict[str, Any]:
    """生成口径表数据：有实测 run_meta 的行回填；无 key 的标 NOT_PROVIDED；其余 PENDING。"""
    out = Path(out_root)
    if not out.is_absolute():
        out = ROOT / out
    rows: list[dict[str, Any]] = []
    for target in ALL_TARGETS:
        _, info = target_env(target, entries=entries)
        meta = read_run_meta(out, target)
        row: dict[str, Any] = {
            "target_id": target_key(target),
            "gateway_type": target["gateway_type"],
            "vendor": target["vendor"],
            "provider": target["provider"],
            "model_id": target["model_id"],
            "key_env": info["key_env"],
            "key_source": info["key_source"],
            "key_status": info["key_status"],
            "same_task_rerun": False,
            "version_sha": None,
            "sample_id": sample_id,
            "status": "NOT_PROVIDED" if info["key_status"] != "PROVIDED" else "PENDING_STAGE4_RERUN",
            "evidence_dir": None,
            "ran_at": None,
            "note": "",
        }
        if info["key_status"] == "PROVIDED":
            row["note"] = "key 已提供；阶段 4 代码冻结后统一重跑回填"
        else:
            row["note"] = "未提供 key（%s），不得写成已复跑" % info["key_env"]
        if meta:
            ev_dir = _rel(out / target_dirname(target))
            ok = (meta.get("status") == "PASS" and meta.get("verdict") == "COMMIT"
                  and meta.get("intentSource") == "llm"
                  and meta.get("layoutDiffEquivalent") is True
                  and meta.get("persisted") is True
                  and meta.get("negativeControlEquivalent") is False)
            row.update({
                "same_task_rerun": bool(meta.get("same_task_rerun")),
                "version_sha": meta.get("version_sha"),
                "sample_id": meta.get("sample_id") or sample_id,
                "status": "PASS" if ok else "FAIL",
                "evidence_dir": ev_dir,
                "ran_at": meta.get("ranAt"),
                "intentSource": meta.get("intentSource"),
                "verdict": meta.get("verdict"),
                "note": "" if ok else ("实测未达通过标准：%s" % str(meta.get("error") or "见证据目录")[:200]),
            })
        rows.append(row)
    return {
        "schema": SCHEMA_COVERAGE,
        "generatedAt": _now(),
        "version_sha_base": version_sha or git_head(),
        "sample_id": sample_id,
        "intent": intent,
        "outRoot": _rel(out),
        "note": (
            "阶段 3 只建表：有 key 的标 PENDING_STAGE4_RERUN，未提供 key 的标 NOT_PROVIDED，"
            "均 same_task_rerun=false；历史 evidence/multimodel/ 为历史样例（esp32-s31），不计入本表。"
            "阶段 4 代码冻结后运行 scripts/run_multimodel_loop.py 回填实测。"
        ),
        "rows": rows,
    }


def render_markdown(cov: dict[str, Any]) -> str:
    lines = [
        "# 多模型同题复跑口径表（阶段 3 建表；阶段 4 回填实测）",
        "",
        "> 由 `scripts/run_multimodel_loop.py` 生成；本表只含口径与状态，**不含任何密钥内容**。",
        "> 口径：同一作品版本（`version_sha` = git HEAD）、同一组测试样例（`sample_id`）、同一条意图；",
        "> 官方网关与聚合网关分开列示、不混算；通过标准见 `ACCEPTANCE.md` G9。",
        "",
        "- 当前 HEAD（建表时）：`%s`" % cov.get("version_sha_base"),
        "- sample_id：`%s`" % cov.get("sample_id"),
        "- 统一意图：%s" % cov.get("intent"),
        "",
        "| 网关类型 | vendor | provider | model_id | 密钥（来源/状态） | 是否同题复跑 | version_sha | sample_id | 状态 | 证据目录 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in cov["rows"]:
        lines.append("| %s | %s | %s | `%s` | %s / %s | %s | %s | %s | %s | %s |" % (
            r["gateway_type"], r["vendor"], r["provider"], r["model_id"],
            r["key_source"], r["key_status"],
            "true" if r["same_task_rerun"] else "false",
            ("`%s`" % r["version_sha"]) if r["version_sha"] else "—",
            r["sample_id"],
            r["status"],
            ("`%s`" % r["evidence_dir"]) if r["evidence_dir"] else "—",
        ))
    counts = {}
    for r in cov["rows"]:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    lines += [
        "",
        "## 状态汇总",
        "",
        "| 状态 | 行数 |",
        "|---|---|",
    ]
    for k in sorted(counts):
        lines.append("| %s | %d |" % (k, counts[k]))
    lines += [
        "",
        "> 说明：`PENDING_STAGE4_RERUN` = key 已提供、等待阶段 4 代码冻结后统一重跑；",
        "> `NOT_PROVIDED` = 本机未提供 key（不得写成已复跑）；`PASS/FAIL` = 已按同题同版本实测回填。",
        "> 实测时若某家失败，如实记录 FAIL 与原因，不隐藏、不重写成通过。",
        "",
    ]
    return "\n".join(lines)


def write_coverage(cov: dict[str, Any], json_path: str | Path, md_path: str | Path) -> None:
    jp, mp = Path(json_path), Path(md_path)
    if not jp.is_absolute():
        jp = ROOT / jp
    if not mp.is_absolute():
        mp = ROOT / mp
    jp.parent.mkdir(parents=True, exist_ok=True)
    mp.parent.mkdir(parents=True, exist_ok=True)
    from redact import redact as _redact

    safe = _redact(cov)
    text = json.dumps(safe, ensure_ascii=False, indent=2) + "\n"
    if _KEY_LIKE_RE.search(text):
        raise RuntimeError("coverage contains key-like token; refusing to write")
    jp.write_text(text, encoding="utf-8")
    mp.write_text(render_markdown(safe), encoding="utf-8")


# --------------------------------------------------------------------------- worker


def run_worker(args: argparse.Namespace) -> int:
    target = find_target(args.target_id)
    out_root = Path(args.out_root)
    if not out_root.is_absolute():
        out_root = ROOT / out_root
    model_dir = out_root / target_dirname(target)
    log_dir = model_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    version_sha = args.version_sha or git_head()

    import project_paths
    from agent import run_real_revision
    from cli_bridge import CLIBridge

    meta: dict[str, Any] = {
        "schema": SCHEMA_RUN,
        "version_sha": version_sha,
        "sample_id": SAMPLE_ID,
        "gateway_type": target["gateway_type"],
        "provider": target["provider"],
        "model_id": target["model_id"],
        "target_id": target_key(target),
        "key_env": target["key_env"],
        "key_source": target["key_source"],
        "key_status": "PROVIDED",  # 只有拿到 key 才会起 worker 子进程
        "same_task_rerun": True,
        "intent": args.intent,
        "evidenceDir": _rel(model_dir),
        "ranAt": _now(),
    }
    try:
        pristine = project_paths.pristine_dir()
        cli = project_paths.cli_exe()
        stamp = "mm-%s-%s-%d" % (target["provider"], _slug(target["model_id"]),
                                 int(time.time() * 1000) % 10_000_000)
        work = project_paths.run_workspace(stamp=stamp)
        project = project_paths.project_index(work)
        bridge = CLIBridge(cli, ROOT, log_dir)
        report = run_real_revision(
            bridge, project, args.intent, require_page_count=1,
            pristine_dir=pristine, evidence_dir=model_dir,
            llm_evidence_path=model_dir / "llm_call.json",
        )
        neg_path = model_dir / "negative_control.json"
        neg = json.loads(neg_path.read_text(encoding="utf-8")) if neg_path.is_file() else {}
        meta.update({
            "status": report.get("status"),
            "verdict": report.get("verdict"),
            "intentSource": report.get("intentSource"),
            "layoutDiffEquivalent": (report.get("layoutDiff") or {}).get("equivalent"),
            "persisted": (report.get("diskEvidence") or {}).get("persisted"),
            "negativeControlEquivalent": (neg.get("diff") or {}).get("equivalent"),
            "netlistStats": report.get("netlistStats"),
            "error": None,
        })
        ok = (meta["status"] == "PASS" and meta["verdict"] == "COMMIT"
              and meta["intentSource"] == "llm" and meta["layoutDiffEquivalent"] is True
              and meta["persisted"] is True and meta["negativeControlEquivalent"] is False)
        rc = 0 if ok else 1
        if not ok:
            meta["error"] = "worker finished but did not meet pass criteria"
    except Exception as exc:  # noqa: BLE001
        meta.update({"status": "ERROR", "verdict": "ERROR", "error": "%s: %s" % (type(exc).__name__, str(exc)[:300])})
        rc = 2
    from redact import redact as _redact

    (model_dir / "run_meta.json").write_text(
        json.dumps(_redact(meta), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: meta.get(k) for k in ("target_id", "status", "verdict", "intentSource")},
                     ensure_ascii=False))
    return rc


# --------------------------------------------------------------------------- orchestrator


def run_orchestrator(args: argparse.Namespace) -> int:
    entries = _load_models_entries()
    version_sha = args.version_sha or git_head()
    out_root = Path(args.out_root)
    if not out_root.is_absolute():
        out_root = ROOT / out_root

    if args.coverage_only:
        cov = build_coverage(out_root=out_root, entries=entries, version_sha=version_sha,
                             intent=args.intent)
        write_coverage(cov, args.coverage_json, args.coverage_md)
        counts: dict[str, int] = {}
        for r in cov["rows"]:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        print("coverage written: %s (%s)" % (args.coverage_json, counts))
        return 0

    selected = ALL_TARGETS
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        selected = []
        for w in sorted(wanted):
            try:
                selected.append(find_target(w))
            except SystemExit as exc:
                raise SystemExit("--only: %s" % exc)

    worker_py = args.python or os.environ.get("MULTIMODEL_PYTHON") or sys.executable
    chk = subprocess.run([worker_py, "-c", "import httpx"], capture_output=True, text=True)
    if chk.returncode != 0:
        raise SystemExit(
            "worker python lacks httpx (%s); pass --python <project venv python> "
            "or set MULTIMODEL_PYTHON" % worker_py)

    results: list[dict[str, Any]] = []
    for target in selected:
        env_add, info = target_env(target, entries=entries)
        if info["key_status"] != "PROVIDED":
            results.append({"target_id": target_key(target), "status": "NOT_PROVIDED"})
            print("[skip] %s: NOT_PROVIDED (%s)" % (target_key(target), info["key_env"]))
            continue
        child_env = {k: v for k, v in os.environ.items() if k not in _ENV_KEYS_TO_CLEAR}
        child_env.update(env_add)
        cmd = [
            worker_py, str(Path(__file__).resolve()),
            "--worker", "--target-id", target_key(target),
            "--out-root", str(out_root), "--intent", args.intent,
            "--version-sha", version_sha,
        ]
        print("[run] %s" % target_key(target))
        proc = subprocess.run(cmd, cwd=str(ROOT), env=child_env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=args.worker_timeout)
        tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
        results.append({"target_id": target_key(target), "status": "OK" if proc.returncode == 0 else "FAIL",
                        "rc": proc.returncode, "out": tail[0][:300]})
        print("[done] %s rc=%s %s" % (target_key(target), proc.returncode, tail[0][:200]))

    cov = build_coverage(out_root=out_root, entries=entries, version_sha=version_sha,
                         intent=args.intent)
    write_coverage(cov, args.coverage_json, args.coverage_md)
    counts = {}
    for r in cov["rows"]:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("batch done; coverage=%s" % counts)
    return 0 if all(r["status"] in ("OK", "NOT_PROVIDED") for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="同题多模型批量跑批 / 口径表生成")
    ap.add_argument("--worker", action="store_true", help="内部模式：跑单个目标的完整闭环")
    ap.add_argument("--target-id", default="", help="worker 模式的目标 id")
    ap.add_argument("--only", default="", help="只跑指定目标（逗号分隔，支持 target_id 或目录名）")
    ap.add_argument("--out-root", default=DEFAULT_OUT_ROOT, help="证据根目录（每个目标一个子目录）")
    ap.add_argument("--coverage-only", action="store_true", help="只生成口径表，不调用模型/EDA")
    ap.add_argument("--coverage-json", default=DEFAULT_COVERAGE_JSON)
    ap.add_argument("--coverage-md", default=DEFAULT_COVERAGE_MD)
    ap.add_argument("--intent", default=DEFAULT_INTENT)
    ap.add_argument("--version-sha", default="")
    ap.add_argument("--worker-timeout", type=int, default=1800)
    ap.add_argument("--python", default="", help="worker 解释器（需安装 httpx；默认 sys.executable 或 MULTIMODEL_PYTHON）")
    args = ap.parse_args(argv)
    if args.worker:
        if not args.target_id:
            ap.error("--worker requires --target-id")
        return run_worker(args)
    return run_orchestrator(args)


if __name__ == "__main__":
    raise SystemExit(main())
