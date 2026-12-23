# -*- coding: utf-8 -*-
"""正交走线断言、stub 端点保持、写后读回回滚。

对应经历中的失败类型：
- #5 斜线被静默丢弃 -> orthogonal_wire 拒绝斜线，manhattan_split 拆分
- #2 平移丢 stub 自由端 -> check_stub_integrity 检出孤立网络
- #3 静默清网表 / #4 net 污染 -> readback_diff 成员级比对
- #6 落盘边界 -> verify_before_save 阻断未闭合改动的保存
"""
from __future__ import annotations

from typing import Any, Iterable


Wire = dict[str, Any]


def is_orthogonal(wire: Wire) -> bool:
    """导线必须水平或垂直：line = [x1, y1, x2, y2]。"""
    line = wire.get("line", [])
    if len(line) != 4:
        return False
    x1, y1, x2, y2 = line
    return x1 == x2 or y1 == y2


def find_diagonal(wires: Iterable[Wire]) -> list[Wire]:
    return [w for w in wires if not is_orthogonal(w)]


def manhattan_split(wire: Wire) -> list[Wire]:
    """把一条斜线拆成两段曼哈顿正交线（先水平后垂直）。"""
    x1, y1, x2, y2 = wire["line"]
    if x1 == x2 or y1 == y2:
        return [wire]
    mid = {"line": [x1, y1, x2, y1], "id": wire.get("id", "") + "_h"}
    mid2 = {"line": [x2, y1, x2, y2], "id": wire.get("id", "") + "_v"}
    return [mid, mid2]


def check_stub_integrity(
    net_map: dict[str, set[tuple[str, str, str]]],
    before_map: dict[str, set[tuple[str, str, str]]] | None = None,
    isolated_threshold: int = 1,
    reattach_stubs: Iterable[dict[str, Any]] | None = None,
    pin_positions: dict[str, tuple[float, float]] | None = None,
    body_boxes: Iterable[tuple[float, float, float, float]] | None = None,
) -> dict[str, Any]:
    """端点保持校验：检测 stub 自由端未跟随平移导致的端点丢失。

    有 before_map 时（推荐）：改版后成员数比改版前减少即为丢失。
    无 before_map 时：退回按阈值判断孤立网络（基线可能含合法单点网络，慎用）。

    S1.4 扩展：给出 reattach_stubs（重连短桩）时，额外校验其几何正确性
    （起点落引脚热点、正交、不压其它符号体、旗标位于 stub 末端）。缺省参数时行为不变。
    """
    isolated: dict[str, Any] = {}
    if before_map is not None:
        for net, eps in net_map.items():
            prior = before_map.get(net, set())
            lost = prior - eps
            if lost:
                isolated[net] = {
                    "lost": sorted(list(lost)),
                    "before_count": len(prior),
                    "after_count": len(eps),
                }
    else:
        isolated = {
            net: {"after_count": len(eps), "endpoints": sorted(list(eps))}
            for net, eps in net_map.items()
            if len(eps) < isolated_threshold
        }
    out: dict[str, Any] = {
        "isolated_networks": isolated,
        "passed": not isolated,
    }
    if reattach_stubs is not None:
        geo = check_reattach_stubs(
            reattach_stubs, pin_positions=pin_positions, body_boxes=body_boxes
        )
        out["reattach_stubs"] = geo
        out["passed"] = bool(out["passed"] and geo["passed"])
    return out


def readback_diff(before_hash: str, after_hash: str, readback_hash: str) -> dict[str, Any]:
    """写后读回校验：读回哈希必须与基线一致（电气等价改版下）。"""
    return {
        "before_hash": before_hash,
        "after_write_hash": after_hash,
        "readback_hash": readback_hash,
        "passed": before_hash == after_hash == readback_hash,
    }


def verify_before_save(diff_result: dict[str, Any]) -> bool:
    """落盘边界：diff 未闭合（不等价）时禁止保存。"""
    return bool(diff_result.get("equivalent", False))


def evaluate_guards(
    before_map: dict[str, set[tuple[str, str, str]]],
    after_map: dict[str, set[tuple[str, str, str]]],
    intent: dict[str, Any],
    before_hash: str,
    after_write_hash: str,
    readback_hash: str,
    diff_result: dict[str, Any],
) -> dict[str, Any]:
    """在真实路径一次性汇总所有护栏：端点保持、读回、意图断言、落盘门禁。"""
    stub = check_stub_integrity(after_map, before_map=before_map)
    rb = readback_diff(before_hash, after_write_hash, readback_hash)

    assertion_results: list[dict[str, Any]] = []
    for assertion in intent.get("assertions", []):
        if not isinstance(assertion, dict):
            continue
        kind = assertion.get("type")
        if kind == "netlist_equivalent":
            ok: bool | None = bool(diff_result.get("equivalent"))
        elif kind == "net_unchanged":
            nets = assertion.get("nets", [])
            ok = all(before_map.get(n) == after_map.get(n) for n in nets)
        elif kind == "scope_only":
            # 纯网表无法验证"哪些元件被移动"；布局变更由 CLI 脚本回读自证。
            ok = None
        else:
            ok = None
        assertion_results.append({"type": kind, "ok": ok, "rule": assertion.get("rule")})

    decisive = [r["ok"] for r in assertion_results if r["ok"] is not None]
    assertions_ok = all(decisive)
    can_save = (
        verify_before_save(diff_result)
        and stub["passed"]
        and rb["passed"]
        and assertions_ok
    )
    return {
        "stub": stub,
        "readback": rb,
        "assertions": assertion_results,
        "assertions_ok": assertions_ok,
        "can_save": can_save,
        "passed": can_save,
    }


def guard_wires(wires: Iterable[Wire]) -> dict[str, Any]:
    """正交护栏：拒绝斜线并给出曼哈顿修正方案。"""
    diagonals = find_diagonal(wires)
    rejected = []
    repaired = []
    for w in diagonals:
        rejected.append({"id": w.get("id"), "line": w.get("line")})
        repaired.extend(manhattan_split(w))
    return {
        "total": sum(1 for _ in wires),
        "diagonal_count": len(diagonals),
        "rejected": rejected,
        "repaired_wires": repaired,
        "passed_after_repair": not find_diagonal(repaired),
    }


def _pt(x_or_pt: Any, y: Any = None) -> tuple[float, float]:
    if isinstance(x_or_pt, dict):
        return float(x_or_pt.get("x", 0)), float(x_or_pt.get("y", 0))
    if isinstance(x_or_pt, (list, tuple)):
        return float(x_or_pt[0]), float(x_or_pt[1])
    return float(x_or_pt), float(y)


def _seg_rect_intersect(a: tuple[float, float], b: tuple[float, float],
                       rect: tuple[float, float, float, float]) -> bool:
    """线段与矩形（闭集）是否相交（含端点落入）。Liang-Barsky 裁剪。"""
    x1, y1, x2, y2 = rect
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x1), (dx, x2 - a[0]), (-dy, a[1] - y1), (dy, y2 - a[1])):
        if abs(p) < 1e-9:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def check_reattach_stubs(
    stubs: Iterable[dict[str, Any]],
    pin_positions: dict[str, tuple[float, float]] | None = None,
    body_boxes: Iterable[tuple[float, float, float, float]] | None = None,
    eps: float = 0.01,
) -> dict[str, Any]:
    """重连 stub 几何校验（S1.4 新增）：起点落引脚、正交、不压符号体、末端在旗标位。

    参数：
    - stubs：`[{pin, net, tip:[x,y] 或 {x,y}, end:..., flagPos:...}]`（如 mutate_layout 返回的 reattached）
    - pin_positions：`{引脚号: (x,y)}` 移动后的引脚热点坐标；给出时校验 stub 起点与热点重合
    - body_boxes：其它元件符号体包围盒 `(x1,y1,x2,y2)`（调用方负责排除被移动元件自身的体）
    """
    st = list(stubs)
    boxes = [tuple(map(float, b)) for b in (body_boxes or [])]
    problems: list[dict[str, Any]] = []
    checked = 0
    for s in st:
        checked += 1
        tag = str(s.get("pin", "?"))
        if not s.get("tip") or not s.get("end"):
            problems.append({"pin": tag, "reason": "missing tip/end"})
            continue
        tip = _pt(s["tip"])
        end = _pt(s["end"])
        if abs(tip[0] - end[0]) < eps and abs(tip[1] - end[1]) < eps:
            problems.append({"pin": tag, "reason": "degenerate zero-length stub"})
        elif abs(tip[0] - end[0]) > eps and abs(tip[1] - end[1]) > eps:
            problems.append({"pin": tag, "reason": "non-orthogonal stub", "tip": tip, "end": end})
        if pin_positions is not None:
            hot = pin_positions.get(tag) or pin_positions.get(str(tag))
            if hot is None:
                problems.append({"pin": tag, "reason": "pin position unknown"})
            else:
                hx, hy = _pt(hot)
                if abs(hx - tip[0]) > eps or abs(hy - tip[1]) > eps:
                    problems.append({"pin": tag, "reason": "stub start does not land on pin tip",
                                     "tip": tip, "pinTip": (hx, hy)})
        if s.get("flagPos"):
            fp = _pt(s["flagPos"])
            if abs(fp[0] - end[0]) > eps or abs(fp[1] - end[1]) > eps:
                problems.append({"pin": tag, "reason": "flag not at stub end", "end": end, "flagPos": fp})
        for bx in boxes:
            if _seg_rect_intersect(tip, end, bx):
                problems.append({"pin": tag, "reason": "stub crosses symbol body", "rect": bx})
                break
    return {
        "checked": checked,
        "problems": problems,
        "passed": not problems,
    }
