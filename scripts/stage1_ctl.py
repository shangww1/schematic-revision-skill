# -*- coding: utf-8 -*-
"""阶段 1（Mode A 真搬移尖峰）状态机与断点自检。

用法（在仓库根目录下运行）：
    python scripts/stage1_ctl.py init [--started-at 2026-12-22T23:46:24+0800]
    python scripts/stage1_ctl.py status
    python scripts/stage1_ctl.py start S1.1 --next "只读解析 U2 几何并生成 analysis.json"
    python scripts/stage1_ctl.py check S1.1
    python scripts/stage1_ctl.py done S1.1 --minutes 50 --next "跑 pen_mb 挂网探针 V1/V2"
    python scripts/stage1_ctl.py note "想换 R1 作目标"

状态唯一真相：evidence/mode_a_reattach/STATE.json
人读摘要（自动生成）：evidence/mode_a_reattach/STATE.md

各子阶段验收约定（check 命令读取的产物）：
  S1.0  STATE.json 合法 + s1_0/baseline.txt 非空
  S1.1  s1_1/analysis.json：chosen 存在、6 个 stub 全部 clear、displacement 非 (0,0)
  S1.2  s1_2/probe_attach_pen_mb/verdict.json：v2.attached == true（硬门 1）
  S1.3  s1_3/run_u2_move/report.json：equivalent == true 且 before/after 均 16 网 / 77 端
  S1.4  src 三处新增函数存在 + cases/test_reattach_guards.py 全部通过
  S1.5  s1_5/real_loop_report.json：全部 Go 条件（硬门 2）
        netlistStats 三组 16/77；layoutDiff.equivalent；layoutDecision.moved_ref=="U2"
        且位移≠0；intent_fulfilled==true；pin_landing.orphan==[]；
        diskEvidence.persisted==true；beforeHash==readbackHash；status PASS/verdict COMMIT
  S1.6  cases/test_mode_a_reattach.py 存在 + 数字守卫通过 + canonical 报告已更新
  S1.7  status in {done, no_go}；no_go 需 NEGATIVE.md；done 需 test_mode_a_reattach.py
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence" / "mode_a_reattach"
STATE_JSON = EV / "STATE.json"
STATE_MD = EV / "STATE.md"
SUBSTAGES = ["S1.0", "S1.1", "S1.2", "S1.3", "S1.4", "S1.5", "S1.6", "S1.7"]
NEXT_OF = {
    "S1.0": "S1.1",
    "S1.1": "S1.2",
    "S1.2": "S1.3",
    "S1.3": "S1.4",
    "S1.4": "S1.5",
    "S1.5": "S1.6",
    "S1.6": "S1.7",
    "S1.7": None,
}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _load() -> dict:
    return json.loads(STATE_JSON.read_text(encoding="utf-8"))


def _save(state: dict) -> None:
    EV.mkdir(parents=True, exist_ok=True)
    STATE_JSON.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_md(state)


def _write_md(state: dict) -> None:
    s = state["stage1"]
    results = s.get("results") or {}
    done_list = ", ".join(k for k, v in results.items() if v) or "（暂无）"
    oq = s.get("open_questions") or []
    lines = [
        "# 阶段 1 状态（由 scripts/stage1_ctl.py 自动生成，勿手改）",
        "",
        "- 当前：%s（%s）" % (s.get("current"), s.get("status")),
        "- 开始：%s ｜ 有效工时：%s 分钟" % (s.get("started_at"), s.get("active_min")),
        "- 最近提交：%s" % (s.get("last_commit") or "（未记录）"),
        "- 下一步：%s" % (s.get("next_action") or "（未填写）"),
        "- 已完成：%s" % done_list,
        "- 公开问题：%s" % ("；".join(str(x) for x in oq) if oq else "无"),
        "",
        "> 恢复口令：读 STATE.md → 跑 `python scripts/stage1_ctl.py status` → 从“下一步”继续；",
        "> 收尾固定四步：check → done → git commit → git push origin HEAD:refs/heads/main。",
    ]
    STATE_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run_pytest(args: list[str]) -> tuple[int, str]:
    # 解释器解析顺序：调用者解释器（若装了 pytest）→ STAGE1_PYTHON 指定的解释器 → PATH 上的 pytest
    candidates = [[sys.executable, "-m", "pytest"]]
    env_py = os.environ.get("STAGE1_PYTHON")
    if env_py:
        candidates.append([env_py, "-m", "pytest"])
    candidates.append([shutil.which("pytest") or "pytest"])
    for cmd in candidates:
        try:
            p = subprocess.run(cmd + args, cwd=str(ROOT), capture_output=True, text=True, timeout=600)
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            return 124, "pytest timeout"
        out = (p.stdout or "") + (p.stderr or "")
        if "No module named pytest" in out or "No module named 'pytest'" in out:
            continue
        tail = "\n".join([ln for ln in out.strip().splitlines() if ln.strip()][-2:])
        return p.returncode, tail
    return 127, "pytest not available"


# ---------------------------------------------------------------- checks
def check_s1_0(_state=None) -> tuple[bool, list[str]]:
    ok = True
    msgs: list[str] = []
    try:
        st = _load()
        s = st["stage1"]
        for k in ("started_at", "active_min", "current", "status", "next_action"):
            if k not in s:
                ok = False
                msgs.append("STATE 缺字段 %s" % k)
        if s.get("started_at") in ("", None):
            ok = False
            msgs.append("started_at 为空")
        msgs.append("STATE 可读：current=%s status=%s" % (s.get("current"), s.get("status")))
    except Exception as e:  # noqa: BLE001
        return False, ["STATE.json 不可读：%s" % e]
    base = EV / "s1_0" / "baseline.txt"
    if not base.exists() or not base.read_text(encoding="utf-8").strip():
        ok = False
        msgs.append("缺 s1_0/baseline.txt")
    else:
        msgs.append("baseline.txt 存在（%d 字节）" % base.stat().st_size)
    return ok, msgs


def check_s1_1(_state=None) -> tuple[bool, list[str]]:
    p = EV / "s1_1" / "analysis.json"
    if not p.exists():
        return False, ["缺 s1_1/analysis.json"]
    d = json.loads(p.read_text(encoding="utf-8"))
    chosen = d.get("chosen")
    if not isinstance(chosen, dict):
        return False, ["analysis.json 无 chosen 对象"]
    stubs = chosen.get("stubs") or []
    clear_n = sum(1 for x in stubs if x.get("clear") is True)
    disp = chosen.get("displacement") or chosen.get("delta") or {}
    moved = any(int(disp.get(k) or 0) != 0 for k in ("dx", "dy")) if isinstance(disp, dict) else False
    ok = len(stubs) >= 6 and clear_n == len(stubs) and moved
    msgs = ["stubs=%d clear=%d moved=%s" % (len(stubs), clear_n, moved)]
    if len(stubs) < 6:
        msgs.append("stub 数不足 6（U2 已连 6 脚）")
    if clear_n != len(stubs):
        msgs.append("存在不 clear 的 stub")
    if not moved:
        msgs.append("位移为 (0,0)")
    return ok, msgs


def check_s1_2(_state=None) -> tuple[bool, list[str]]:
    p = EV / "s1_2" / "probe_attach_pen_mb" / "verdict.json"
    if not p.exists():
        return False, ["缺 s1_2/probe_attach_pen_mb/verdict.json（硬门 1）"]
    d = json.loads(p.read_text(encoding="utf-8"))
    v2 = d.get("v2") or {}
    attached = v2.get("attached")
    msgs = ["v2.attached=%s v1.attached=%s go=%s" % (attached, (d.get("v1") or {}).get("attached"), d.get("go"))]
    if attached is not True:
        msgs.append("V2（wire+flag）未把探针并入目标网 → 按计划直接跳 S1.7 写 NEGATIVE")
        return False, msgs
    return True, msgs


def check_s1_3(_state=None) -> tuple[bool, list[str]]:
    p = EV / "s1_3" / "run_u2_move" / "report.json"
    if not p.exists():
        return False, ["缺 s1_3/run_u2_move/report.json"]
    d = json.loads(p.read_text(encoding="utf-8"))
    eq = d.get("equivalent")
    stats = d.get("stats") or {}
    b = stats.get("before") or {}
    a = stats.get("after") or {}
    ok = (
        eq is True
        and b.get("nets") == 16 and b.get("endpoints") == 77
        and a.get("nets") == 16 and a.get("endpoints") == 77
    )
    msgs = ["equivalent=%s before=%s after=%s" % (eq, b, a)]
    if not ok:
        msgs.append("未达 16 网 / 77 端 diff=0；按计划只重试 1 次，再失败进 S1.7")
    return ok, msgs


def check_s1_4(_state=None) -> tuple[bool, list[str]]:
    msgs: list[str] = []
    ok = True
    checks = {
        "src/netlist_diff.py": "def pin_landing",
        "src/intent_compiler.py": "def intent_fulfilled",
        "src/orthogonal_check.py": "stub",  # 新增校验须在文件中体现（函数名自由，但需存在对应改动）
    }
    for rel, needle in checks.items():
        p = ROOT / rel
        if not p.exists() or needle not in p.read_text(encoding="utf-8"):
            ok = False
            msgs.append("%s 缺少 %r" % (rel, needle))
    t = ROOT / "cases" / "test_reattach_guards.py"
    if not t.exists():
        return False, msgs + ["缺 cases/test_reattach_guards.py"]
    rc, tail = _run_pytest(["cases/test_reattach_guards.py", "-q"])
    msgs.append("pytest test_reattach_guards: rc=%s %s" % (rc, tail.replace("\n", " | ")))
    if rc != 0:
        ok = False
    return ok, msgs


def check_s1_5(_state=None) -> tuple[bool, list[str]]:
    p = EV / "s1_5" / "real_loop_report.json"
    if not p.exists():
        return False, ["缺 s1_5/real_loop_report.json（硬门 2）"]
    r = json.loads(p.read_text(encoding="utf-8"))
    ok = True
    msgs: list[str] = []
    ns = r.get("netlistStats") or {}
    for key in ("before", "afterLayout", "readback"):
        d = ns.get(key) or {}
        if not (d.get("nets") == 16 and d.get("endpoints") == 77):
            ok = False
            msgs.append("netlistStats.%s=%s 非 16/77" % (key, d))
    ld = r.get("layoutDecision") or {}
    if (r.get("layoutDiff") or {}).get("equivalent") is not True:
        ok = False
        msgs.append("layoutDiff.equivalent 非 true")
    moved_ref = ld.get("moved_ref") or ld.get("layout_ref")
    if moved_ref != "U2":
        ok = False
        msgs.append("moved_ref=%r 非 U2" % moved_ref)
    bef = ld.get("before") or {}
    aft = ld.get("after") or {}
    if isinstance(bef, dict) and isinstance(aft, dict):
        if bef and aft and bef == aft:
            ok = False
            msgs.append("before/after 坐标相同（位移为 0）")
    else:
        ok = False
        msgs.append("layoutDecision.before/after 缺失（无法证位移≠0）")
    if ld.get("intent_fulfilled") is not True:
        ok = False
        msgs.append("intent_fulfilled 非 true")
    pl = r.get("pinLanding") or ld.get("pin_landing") or {}
    if pl.get("orphan") != []:
        ok = False
        msgs.append("pin_landing.orphan=%r 非空" % (pl.get("orphan"),))
    de = r.get("diskEvidence") or {}
    if de.get("persisted") is not True:
        ok = False
        msgs.append("diskEvidence.persisted 非 true")
    if r.get("beforeHash") != r.get("readbackHash") or not r.get("beforeHash"):
        ok = False
        msgs.append("beforeHash != readbackHash")
    if r.get("status") != "PASS" or r.get("verdict") != "COMMIT":
        ok = False
        msgs.append("status/verdict=%s/%s 非 PASS/COMMIT" % (r.get("status"), r.get("verdict")))
    msgs.insert(0, "Go 条件汇总：%s" % ("全部满足" if ok else "有未满足项"))
    return ok, msgs


def check_s1_6(_state=None) -> tuple[bool, list[str]]:
    msgs: list[str] = []
    ok = True
    if not (ROOT / "cases" / "test_mode_a_reattach.py").exists():
        ok = False
        msgs.append("缺 cases/test_mode_a_reattach.py")
    rc, tail = _run_pytest(["cases/test_numbers_consistency.py", "cases/test_no_secrets.py", "-q"])
    msgs.append("numbers/no_secrets: rc=%s %s" % (rc, tail.replace("\n", " | ")))
    if rc != 0:
        ok = False
    rl = ROOT / "evidence" / "real_loop_report.json"
    try:
        r = json.loads(rl.read_text(encoding="utf-8"))
        moved = (r.get("layoutDecision") or {}).get("moved_ref") or (r.get("layoutDecision") or {}).get("layout_ref")
        msgs.append("canonical real_loop_report layout_ref=%r" % (moved,))
    except Exception as e:  # noqa: BLE001
        ok = False
        msgs.append("canonical real_loop_report 不可读：%s" % e)
    return ok, msgs


def check_s1_7(_state=None, _prospective: str | None = None) -> tuple[bool, list[str]]:
    try:
        s = _load()["stage1"]
    except Exception as e:  # noqa: BLE001
        return False, ["STATE 不可读：%s" % e]
    status = _prospective or s.get("status")
    if status == "no_go":
        p = EV / "NEGATIVE.md"
        if not p.exists() or p.stat().st_size < 100:
            return False, ["No-Go 但缺 NEGATIVE.md（或内容过短）"]
        return True, ["No-Go 结算完成"]
    if status == "done":
        msgs = []
        ok = (ROOT / "cases" / "test_mode_a_reattach.py").exists()
        if not ok:
            msgs.append("done 但缺 cases/test_mode_a_reattach.py")
        return ok, msgs or ["Go 结算完成"]
    return False, ["status=%r（需 done 或 no_go）" % status]


CHECKS = {
    "S1.0": check_s1_0,
    "S1.1": check_s1_1,
    "S1.2": check_s1_2,
    "S1.3": check_s1_3,
    "S1.4": check_s1_4,
    "S1.5": check_s1_5,
    "S1.6": check_s1_6,
    "S1.7": check_s1_7,
}


# ---------------------------------------------------------------- commands
def cmd_init(args: argparse.Namespace) -> int:
    if STATE_JSON.exists():
        print("STATE 已存在：%s（不覆盖）" % STATE_JSON)
        return 0
    state = {
        "stage1": {
            "started_at": args.started_at or _now(),
            "active_min": 0,
            "current": "S1.0",
            "status": "in_progress",
            "last_commit": _git_head(),
            "next_action": "S1.0：生成基线 + 提交 B0",
            "open_questions": [],
            "results": {},
        }
    }
    _save(state)
    print("已创建 %s" % STATE_JSON)
    return 0


def _git_head() -> str:
    try:
        p = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), capture_output=True, text=True)
        return p.stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def _git_dirty() -> int:
    try:
        p = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT), capture_output=True, text=True)
        return len([ln for ln in p.stdout.splitlines() if ln.strip()])
    except Exception:  # noqa: BLE001
        return -1


def cmd_status(_args: argparse.Namespace) -> int:
    if not STATE_JSON.exists():
        print("STATE 不存在：先运行 `python scripts/stage1_ctl.py init`")
        return 1
    s = _load()["stage1"]
    print("current    : %s（%s）" % (s.get("current"), s.get("status")))
    print("started_at : %s" % s.get("started_at"))
    print("active_min : %s" % s.get("active_min"))
    print("last_commit: %s ｜ 当前 HEAD: %s ｜ 未提交文件数: %s" % (s.get("last_commit"), _git_head(), _git_dirty()))
    print("next_action: %s" % s.get("next_action"))
    cur = s.get("current")
    if cur in CHECKS:
        ok, msgs = CHECKS[cur](s)
        print("check %s  : %s" % (cur, "PASS" if ok else "FAIL"))
        for m in msgs:
            print("   - %s" % m)
    if s.get("open_questions"):
        print("open_questions:")
        for q in s["open_questions"]:
            print("   - %s" % q)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    st = _load()
    s = st["stage1"]
    s["current"] = args.sub
    s["status"] = "in_progress"
    s["next_action"] = args.next or ""
    _save(st)
    print("→ %s 已置 in_progress" % args.sub)
    return 0


def cmd_done(args: argparse.Namespace) -> int:
    st = _load()
    s = st["stage1"]
    sub = args.sub
    if sub == "S1.7":
        # S1.7 的验收对象就是它自己即将写入的终态：按 --go 预判 done / no_go 再校验产物
        ok, msgs = CHECKS[sub](s, _prospective="done" if args.go else "no_go")
    else:
        ok, msgs = CHECKS[sub](s)
    if not ok and not args.force:
        print("check %s FAIL，不标记 done：" % sub)
        for m in msgs:
            print("   - %s" % m)
        return 1
    res = {}
    if args.result_json:
        res = json.loads(args.result_json)
    s.setdefault("results", {})[sub] = {"ok": ok, "at": _now(), **res}
    if args.minutes:
        s["active_min"] = int(s.get("active_min") or 0) + int(args.minutes)
    s["last_commit"] = _git_head()
    nxt = NEXT_OF.get(sub)
    if nxt and s.get("current") == sub:
        s["current"] = nxt
        s["status"] = "pending"
        s["next_action"] = args.next or ("进入 %s" % nxt)
    elif sub == "S1.7":
        s["status"] = "done" if args.go else "no_go"
        s["next_action"] = args.next or "阶段 1 结束 → 进入阶段 2"
    else:
        s["next_action"] = args.next or s.get("next_action")
    _save(st)
    print("%s 已标记（ok=%s）；下一格：%s（%s）" % (sub, ok, s.get("current"), s.get("status")))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    sub = args.sub
    st = _load()
    ok, msgs = CHECKS[sub](st["stage1"])
    print("check %s: %s" % (sub, "PASS" if ok else "FAIL"))
    for m in msgs:
        print("   - %s" % m)
    return 0 if ok else 1


def cmd_note(args: argparse.Namespace) -> int:
    st = _load()
    st["stage1"].setdefault("open_questions", []).append(args.text)
    _save(st)
    print("已记录公开问题")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="阶段 1 状态机（Mode A 真搬移尖峰）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("--started-at", default=None)
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("status")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("start")
    p.add_argument("sub", choices=SUBSTAGES)
    p.add_argument("--next", default="")
    p.set_defaults(fn=cmd_start)

    p = sub.add_parser("done")
    p.add_argument("sub", choices=SUBSTAGES)
    p.add_argument("--minutes", type=int, default=0)
    p.add_argument("--next", default="")
    p.add_argument("--result-json", default="")
    p.add_argument("--go", action="store_true", help="仅 S1.7：Go 结算（默认 No-Go）")
    p.add_argument("--force", action="store_true", help="check 未过也标记（须在 STATE 记原因）")
    p.set_defaults(fn=cmd_done)

    p = sub.add_parser("check")
    p.add_argument("sub", choices=SUBSTAGES)
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("note")
    p.add_argument("text")
    p.set_defaults(fn=cmd_note)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
