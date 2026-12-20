#!/usr/bin/env python3
"""sch_layout_metrics.py — 原理图 .esch2 几何重合度量（离线、只读、零依赖）。

用途：量化一张原理图页里「文字—文字 / 文字—元件 / 文字—走线 / 走线穿元件 /
元件—元件」五类重合，以及「元件/文字越出模块框」「页面尺寸」。
结果既可由 CLI 打印 JSON，也可被 cases/test_sch_layout_clean.py 直接 import。

几何约定（与客户端 .esch2 记录一致）：
  - 坐标 mil，y 向上；
  - COMPONENT 原点 (x,y) + rotation（0/90/180/270 CCW）；
  - 符号体 = 该符号文档 PART.BBOX；
  - 文字框按「字号 × 字符宽」估算（ASCII 0.62 em、CJK/fullwidth 1.0 em，高 1.15 em），
    对齐方式按 align 字段（LEFT/RIGHT/CENTER × TOP/BOTTOM/MIDDLE）换算成矩形。
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

EPS = 0.5


def _parse(path):
    recs = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("||")
            if len(parts) < 2:
                continue
            try:
                recs.append((json.loads(parts[0]), json.loads(parts[1].rstrip("|"))))
            except Exception:  # noqa: BLE001
                continue
    return recs


def _rot(x, y, deg):
    d = deg % 360
    if d == 0:
        return x, y
    if d == 90:
        return -y, x
    if d == 180:
        return -x, -y
    if d == 270:
        return y, -x
    c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
    return x * c - y * s, x * s + y * c


def _text_w(s, fs):
    return sum(1.0 if ord(ch) > 0x2E80 else 0.62 for ch in s) * fs


def _text_box(x, y, w, h, align):
    al = align or "LEFT_BOTTOM"
    if al.startswith("LEFT"):
        x1, x2 = x, x + w
    elif al.startswith("RIGHT"):
        x1, x2 = x - w, x
    else:
        x1, x2 = x - w / 2, x + w / 2
    if al.endswith("BOTTOM"):
        y1, y2 = y, y + h
    elif al.endswith("TOP"):
        y1, y2 = y - h, y
    else:
        y1, y2 = y - h / 2, y + h / 2
    return (x1, y1, x2, y2)


def _ov(a, b, e=EPS):
    return a[0] < b[2] - e and b[0] < a[2] - e and a[1] < b[3] - e and b[1] < a[3] - e


def _inside(outer, inner):
    return (inner[0] >= outer[0] - 0.01 and inner[1] >= outer[1] - 0.01
            and inner[2] <= outer[2] + 0.01 and inner[3] <= outer[3] + 0.01)


def _seg_rect(x1, y1, x2, y2, r):
    """Liang–Barsky：线段是否与矩形相交。"""
    rx1, ry1, rx2, ry2 = r
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rx1), (dx, rx2 - x1), (-dy, y1 - ry1), (dy, ry2 - y1)):
        if abs(p) < 1e-9:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return t0 <= t1


def _pt_seg_dist(px, py, seg):
    x1, y1, x2, y2 = seg
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def load_page(path):
    """解析一页 .esch2 → {items, texts, pin_texts, wire_labels, frames, wires, page_size}。

    口径补强：可见导线网络名（ATTR key=NET valueVisible=true）进入 texts
    （key=WIRELABEL），缺 x/y 记入 wire_labels[*].anchorMissing；符号内
    Pin Name / Pin Number 文本进入 pin_texts（按元件旋转平移）。
    """
    recs = _parse(path)
    docs = {}
    cur = None
    for h, b in recs:
        t = h.get("type")
        if t == "DOCHEAD":
            cur = {"t": b.get("docType"), "r": []}
            docs[b.get("uuid")] = cur
        elif cur is not None:
            cur["r"].append((h, b))
    ix = [i for i, (h, _b) in enumerate(recs) if h.get("type") == "DOCHEAD"]
    root = recs[ix[-1] + 1:] if ix else recs

    child = defaultdict(dict)
    for h, b in root:
        if h.get("type") == "ATTR" and b.get("parentId"):
            child[b["parentId"]][b.get("key")] = b

    # symbol docs → body bbox（PART.BBOX；无 BBOX 时退回 PIN/RECT 几何）
    syms = {}
    for u, d in docs.items():
        if d["t"] != "SYMBOL":
            continue
        xs, ys = [], []
        bb_part = None
        for h, b in d["r"]:
            if h.get("type") == "PART" and b.get("BBOX"):
                bb_part = b["BBOX"]
        if bb_part is not None:
            # 有 PART.BBOX 就只用它（= 符号体，不含引脚桩）；引脚桩不算「体」
            syms[u] = (min(bb_part[0], bb_part[2]), min(bb_part[1], bb_part[3]),
                       max(bb_part[0], bb_part[2]), max(bb_part[1], bb_part[3]))
            continue
        for h, b in d["r"]:
            t = h.get("type")
            if t == "PIN" and b.get("x") is not None:
                ln = b.get("length") or 0
                a = math.radians(b.get("rotation") or 0)
                xs += [b["x"], b["x"] + ln * math.cos(a)]
                ys += [b["y"], b["y"] + ln * math.sin(a)]
            elif t == "RECT" and b.get("dotX1") is not None:
                xs += [b["dotX1"], b["dotX2"]]
                ys += [b["dotY1"], b["dotY2"]]
        if xs:
            syms[u] = (min(xs), min(ys), max(xs), max(ys))

    # 符号内的引脚名/号文本模板（valueVisible=true 的 Pin Name / Pin Number）
    sym_pin_texts = {}
    for u, d in docs.items():
        if d["t"] != "SYMBOL":
            continue
        pin_ids = {h["id"] for h, b in d["r"] if h.get("type") == "PIN"}
        rows = []
        for h, b in d["r"]:
            if (h.get("type") == "ATTR" and b.get("parentId") in pin_ids
                    and b.get("key") in ("Pin Name", "Pin Number")
                    and b.get("valueVisible") and b.get("x") is not None):
                rows.append(b)
        sym_pin_texts[u] = rows

    items, texts, pin_texts, frames, wires = [], [], [], [], []
    wire_label_recs = []
    psize = None
    wmap = {}
    for h, b in root:
        t = h.get("type")
        if t == "COMPONENT":
            ch = child.get(h["id"], {})
            try:
                dn = json.loads(b.get("attrs", {}).get("DeviceName") or "{}").get("name")
            except Exception:  # noqa: BLE001
                dn = None
            if dn == "Drawing-Symbol_A4":  # 图框
                w = ch.get("Width", {}).get("value")
                hh = ch.get("Height", {}).get("value")
                if w and hh:
                    psize = (float(w), float(hh))
                continue
            sx = b.get("x") or 0
            sy = b.get("y") or 0
            rr = b.get("rotation") or 0
            bb = syms.get(ch.get("Symbol", {}).get("value"))
            body = None
            if bb:
                pts = [_rot(x, y, rr) for x in (bb[0], bb[2]) for y in (bb[1], bb[3])]
                bx = [sx + p[0] for p in pts]
                by = [sy + p[1] for p in pts]
                body = (min(bx), min(by), max(bx), max(by))
            des = ch.get("Designator", {}).get("value")
            kind = "part" if des else "flag"
            name = des or ch.get("Name", {}).get("value") or dn
            if kind == "flag" and body is not None:
                # 旗标符号的「体」不含连接点那一侧：GND 旗标画在锚点下方 5..20 mil，
                # 电源旗标画在锚点上方；端口体从热点沿 dir 偏移 3..40 mil。
                # 否则「导线端点落在锚点上」会被误判为穿体。
                is_port = "NetName" in (ch.get("Global Net Name", {}).get("value") or "") or False
                bx1, by1, bx2, by2 = body
                bd = ch.get("_bodydir")
                # 用几何判别：端口=细长矩形（一边≥30 且另一边≤18）
                w, hh = bx2 - bx1, by2 - by1
                if w >= 30 or hh >= 30:
                    # 端口：取长边方向，从热点起偏 3
                    if w >= hh:
                        body = (sx + 3, by1, sx + w - 0.0 + bx1 if bx1 > sx - 1 else bx2, by2) if False else ((bx1 + 3, by1, bx2, by2) if bx1 >= sx else (bx1, by1, bx2 - 3, by2))
                    else:
                        body = (bx1, by1 + 3, bx2, by2) if by1 >= sy else (bx1, by1, bx2, by2 - 3)
                else:
                    # 旗标：去掉锚点附近 5 mil 的条带
                    if by2 <= sy + 1:        # 体在锚点下方（GND）
                        body = (bx1, by1, bx2, sy - 4)
                    elif by1 >= sy - 1:      # 体在锚点上方（电源）
                        body = (bx1, sy + 4, bx2, by2)
            it = {"k": kind, "id": h["id"], "name": name, "dn": dn, "body": body,
                  "x": sx, "y": sy, "rot": rr}
            items.append(it)
            for key in ("Designator", "Name"):
                a = ch.get(key)
                if not a:
                    continue
                if key == "Name" and kind == "part" and not a.get("valueVisible"):
                    continue
                val = a.get("value") or (dn if key == "Name" else None)
                if not val or a.get("x") is None:
                    continue
                fs = a.get("fontSize") or (7.0 if kind == "flag" else 6.75)
                texts.append({
                    "own": h["id"], "lab": name, "key": key, "val": str(val), "fs": fs,
                    "box": _text_box(a["x"], a["y"], _text_w(str(val), fs), fs * 1.15, a.get("align")),
                })
            # 引脚名 / 引脚号文本（符号文档内）：先在符号局部坐标算 box，再把四角随元件旋转
            # （只旋转锚点、不旋转文字方向，180° 旋转的器件会误报压字）
            sym_u = ch.get("Symbol", {}).get("value")
            for pi, pa in enumerate(sym_pin_texts.get(sym_u, [])):
                pv = str(pa.get("value") or "")
                if not pv:
                    continue
                pfs = pa.get("fontSize") or 7.0
                # 0.95 em 估高：9.72 字号 ≈ 9.2 < 10-unit 间距（客户端 100mil 符号正常不叠字）
                lb = _text_box(pa["x"], pa["y"], _text_w(pv, pfs), pfs * 0.95, pa.get("align"))
                cs = [_rot(cx, cy, rr) for cx in (lb[0], lb[2]) for cy in (lb[1], lb[3])]
                pin_texts.append({
                    "own": "%s:pin:%d" % (h["id"], pi), "lab": name, "key": pa.get("key"),
                    "val": pv, "fs": pfs,
                    "box": (sx + min(c[0] for c in cs), sy + min(c[1] for c in cs),
                            sx + max(c[0] for c in cs), sy + max(c[1] for c in cs)),
                })
        elif t == "TEXT":
            fs = b.get("fontSize") or 10
            val = str(b.get("value") or "")
            texts.append({"own": "T:" + h["id"], "lab": "TEXT", "key": "TEXT", "val": val, "fs": fs,
                          "box": _text_box(b["x"], b["y"], _text_w(val, fs), fs * 1.15, b.get("align"))})
        elif t == "RECT" and (b.get("zIndex") or 0) >= 90:
            frames.append({"box": (b["dotX1"], b["dotY1"], b["dotX2"], b["dotY2"]),
                           "id": h["id"], "z": b.get("zIndex")})
        elif t == "WIRE":
            w = {"id": h["id"], "segs": []}
            wires.append(w)
            wmap[h["id"]] = w
    for h, b in root:
        if h.get("type") == "LINE" and b.get("lineGroup") in wmap:
            wmap[b["lineGroup"]]["segs"].append(
                (b["startX"], b["startY"], b["endX"], b["endY"]))
        elif h.get("type") == "ATTR" and b.get("key") == "NET" and b.get("parentId") in wmap:
            wmap[b["parentId"]]["net"] = b.get("value")
            if b.get("valueVisible") and (b.get("value") or ""):
                wire_label_recs.append(b)
    segs = []
    for w in wires:
        for sg in w["segs"]:
            segs.append(sg + (w.get("net"),))

    # 可见导线网络名：进入 texts（WIRELABEL），缺锚点/离线的单独记账
    wire_labels = []
    for b in wire_label_recs:
        val = str(b.get("value") or "")
        wid = b.get("parentId")
        x, y = b.get("x"), b.get("y")
        fs = b.get("fontSize") or 7.5
        missing = x is None or y is None or not isinstance(x, (int, float)) or not isinstance(y, (int, float))
        rec = {"own": "W:" + str(b.get("id")), "lab": "wire:" + str(wid)[:8],
               "key": "WIRELABEL", "val": val, "fs": fs, "wire": wid,
               "x": x, "y": y, "align": b.get("align"), "anchorMissing": missing}
        if missing:
            rec["box"] = None
        else:
            rec["box"] = _text_box(x, y, _text_w(val, fs), fs * 1.15, b.get("align"))
            own_segs = wmap.get(wid, {}).get("segs", [])
            rec["ownWire"] = bool(own_segs) and min(_pt_seg_dist(x, y, s) for s in own_segs) <= 36.0
            texts.append({k: rec[k] for k in ("own", "lab", "key", "val", "fs", "box")})
        wire_labels.append(rec)
    return {"page_size": psize, "items": items, "texts": texts, "pin_texts": pin_texts,
            "wire_labels": wire_labels, "frames": frames, "segs": segs, "wires": wmap}


def analyze(path, max_detail=6):
    d = load_page(path)
    its, ts, segs = d["items"], d["texts"], d["segs"]
    B = lambda r: [int(round(v)) for v in r]  # noqa: E731

    tt = [(a, b) for i, a in enumerate(ts) for b in ts[i + 1:]
          if a["own"] != b["own"] and _ov(a["box"], b["box"])]
    tb = [(a, it) for a in ts for it in its
          if it["id"] != a["own"] and it["body"] and _ov(a["box"], it["body"], 0.8)]
    tw = [(a, s) for a in ts for s in segs if _seg_rect(s[0], s[1], s[2], s[3], a["box"])]
    bb = [(a, b) for i, a in enumerate(its) for b in its[i + 1:]
          if a["body"] and b["body"] and _ov(a["body"], b["body"], 0.8)]
    wb = []
    for s in segs:
        for it in its:
            if not it["body"]:
                continue
            # 同网导线接在自己的旗标/端口符号端点上不算穿体（那就是它的连接点）
            if it["k"] == "flag" and len(s) > 4 and s[4] is not None and s[4] == it["name"]:
                continue
            r = (it["body"][0] + 0.5, it["body"][1] + 0.5, it["body"][2] - 0.5, it["body"][3] - 0.5)
            if r[0] < r[2] and r[1] < r[3] and _seg_rect(s[0], s[1], s[2], s[3], r):
                wb.append((s, it))
    # 引脚名/号文本：同元件内两两互压（PT）与压到其它文字（PX）
    pts = d["pin_texts"]
    pt = [(a, b) for i, a in enumerate(pts) for b in pts[i + 1:] if a["own"] != b["own"] and _ov(a["box"], b["box"])]
    px = [(a, b) for a in pts for b in ts if _ov(a["box"], b["box"])]
    # 导线网络名：缺锚点（LA）与锚点离所属导线 >10 mil（LO）
    wls = d["wire_labels"]
    la = [w for w in wls if w["anchorMissing"]]
    lo = [w for w in wls if not w["anchorMissing"] and not w.get("ownWire")]
    # 越框：不属于任何框的元件/文字（元件按原点判定），以及越出全部框边界的文字
    out_parts, out_texts = [], []
    frames = [f["box"] for f in d["frames"]]
    for it in its:
        if it["k"] != "part" or not frames:
            continue
        cx, cy = it["x"], it["y"]
        if not any(f[0] <= cx <= f[2] and f[1] <= cy <= f[3] for f in frames):
            out_parts.append(it["name"])
    for a in ts:
        if a["key"] == "TEXT":
            continue
        if frames and not any(_inside(f, a["box"]) for f in frames):
            out_texts.append((a["lab"], a["key"], B(a["box"])))
    return {
        "counts": {"TT": len(tt), "TB": len(tb), "TW": len(tw), "WB": len(wb), "BB": len(bb),
                   "PT": len(pt), "PX": len(px), "LA": len(la), "LO": len(lo),
                   "outParts": len(out_parts), "outTexts": len(out_texts)},
        "page_size": d["page_size"],
        "frames": [B(f["box"]) for f in d["frames"]],
        "items": len(its), "texts": len(ts), "pinTexts": len(pts), "wireLabels": len(wls), "segs": len(segs),
        "details": {
            "TT": [(a["lab"], a["key"], a["val"][:14], B(a["box"]), b["lab"], b["key"], b["val"][:14], B(b["box"]))
                   for a, b in tt[:max_detail]],
            "TB": [(a["lab"], a["key"], a["val"][:14], B(a["box"]), it["name"], it["dn"], B(it["body"]))
                   for a, it in tb[:max_detail]],
            "TW": [(a["lab"], a["key"], a["val"][:14], B(a["box"]), B(s[:4]), s[4] if len(s) > 4 else None) for a, s in tw[:max_detail]],
            "WB": [(B(s[:4]), s[4] if len(s) > 4 else None, it["name"], it["dn"]) for s, it in wb[:max_detail]],
            "BB": [(a["name"], b["name"]) for a, b in bb[:max_detail]],
            "PT": [(a["lab"], a["key"], a["val"][:14], B(a["box"]), b["key"], b["val"][:14], B(b["box"])) for a, b in pt[:max_detail]],
            "PX": [(a["lab"], a["key"], a["val"][:14], B(a["box"]), b["lab"], b["key"], b["val"][:14], B(b["box"])) for a, b in px[:max_detail]],
            "LA": [(w["val"], w["wire"]) for w in la[:max_detail]],
            "LO": [(w["val"], round(w["x"], 1), round(w["y"], 1), w["wire"]) for w in lo[:max_detail]],
            "outParts": out_parts[:max_detail],
            "outTexts": out_texts[:max_detail],
        },
    }


def scan_sch_dir(sch_dir, max_detail=6):
    out = {}
    for p in sorted(Path(sch_dir).glob("*.esch2")):
        page = p.stem
        # 只统计带模块框（zIndex>=90 RECT）的电气页；跳过封面/空页由调用方过滤
        r = analyze(str(p), max_detail=max_detail)
        r["hasFrames"] = bool(r["frames"])
        out[page] = r
    return out


def main(argv):
    sch_dir = argv[1] if len(argv) > 1 else "examples/hs_bga/sch/Schematic1"
    only_frames = "--all" not in argv
    res = scan_sch_dir(sch_dir)
    if only_frames:
        res = {k: v for k, v in res.items() if v["hasFrames"]}
    tot = {"TT": 0, "TB": 0, "TW": 0, "WB": 0, "BB": 0, "outParts": 0, "outTexts": 0}
    for v in res.values():
        for k in tot:
            tot[k] += v["counts"][k]
    print(json.dumps({"pages": res, "total": tot}, ensure_ascii=False, indent=1))
    return 0 if sum(tot.values()) == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
