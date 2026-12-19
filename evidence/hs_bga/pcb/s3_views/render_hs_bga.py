# -*- coding: utf-8 -*-
"""渲染 hs_bga 板：母本（仅摆放）与 S3 COMMIT 布线后板。"""
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle
from matplotlib.collections import LineCollection
import matplotlib.font_manager as fm

for cand in ("Microsoft YaHei", "SimHei", "DejaVu Sans"):
    if any(cand.lower() in f.name.lower() for f in fm.fontManager.ttflist):
        plt.rcParams["font.sans-serif"] = [cand, "DejaVu Sans"]
        break
plt.rcParams["axes.unicode_minus"] = False

OUT = ".work/view/"
master = json.load(open(OUT + "master.json", encoding="utf-8"))
routed = json.load(open(OUT + "routed.json", encoding="utf-8"))


def load_designators(epcb2_path):
    """从 PCB 文件读取顶层丝印位号 ATTR（key=Designator, valueVisible=true）。"""
    out = []
    cur = None
    for line in open(epcb2_path, encoding="utf-8", errors="replace"):
        parts = line.rstrip("\n").split("||")
        if len(parts) < 2:
            continue
        try:
            h = json.loads(parts[0]); b = json.loads(parts[1].rstrip("|"))
        except Exception:
            continue
        if h.get("type") == "DOCHEAD":
            cur = (b or {}).get("docType")
            continue
        if cur == "PCB" and h.get("type") == "ATTR" and b.get("key") == "Designator" and b.get("valueVisible"):
            out.append(b)
    return out


def draw_designators(ax, attrs, fontsize=4.6, skip=("MH", "U4")):
    for a in attrs:
        if str(a.get("value", "")).startswith(skip):
            continue
        ax.text(a["x"], a["y"] + 8, a["value"], fontsize=fontsize, rotation=0,
                ha="center", va="bottom", color="#111111", zorder=15,
                bbox=dict(facecolor="white", edgecolor="#bbbbbb", linewidth=0.3,
                          alpha=0.82, pad=0.6))


MASTER_EPCB2 = "examples/hs_bga/pcb/PCB1.epcb2"
ROUTED_EPCB2 = ".work/runs/pcb-hs-v3-commit-005128/hs_bga/pcb/PCB1.epcb2"

LAYER_COLOR = {1: "#d62728", 2: "#1f77b4", 15: "#ff7f0e", 16: "#2ca02c", 17: "#9467bd"}
LAYER_NAME = {1: "L1 Top", 2: "L2 Bottom", 15: "L15 Inner1", 16: "L16 Inner2", 17: "L17 Inner3"}

KEY_NETS = {"USB_DP", "USB_DN", "SD_CLK", "SD_CMD", "SD_D0", "SD_D1", "QSPI_CLK", "QSPI_CS"}
DECAPS = [f"C{i}" for i in range(6, 24)] + ["C24", "C25", "C26", "C27", "C32", "C33"]


def draw_pads(ax, pads, alpha=1.0):
    for p in pads:
        if p.get("shape") == "circle":
            ax.add_patch(Circle((p["x"], p["y"]), p["w"] / 2, facecolor="#d4a017" if p["layer"] != 2 else "#8ea9c9",
                                edgecolor="black", linewidth=0.25, alpha=alpha, zorder=5))
        else:
            ax.add_patch(Rectangle((p["x"] - p["w"] / 2, p["y"] - p["h"] / 2), p["w"], p["h"],
                                   facecolor="#c0392b" if p["layer"] != 2 else "#2e86c1",
                                   edgecolor="black", linewidth=0.2, alpha=alpha, zorder=5))


def draw_tracks(ax, tracks, alpha=0.95):
    segs, cols, lws = [], [], []
    for t in tracks:
        segs.append([(t["x1"], t["y1"]), (t["x2"], t["y2"])])
        cols.append(LAYER_COLOR.get(t["layer"], "#555555"))
        lws.append(max(0.8, t["width"] * 0.35))
    if segs:
        ax.add_collection(LineCollection(segs, colors=cols, linewidths=lws, alpha=alpha, zorder=7))


def draw_vias(ax, vias):
    for v in vias:
        ax.add_patch(Circle((v["x"], v["y"]), (v["width"] or 20) / 2, facecolor="#7f8c8d",
                            edgecolor="black", linewidth=0.4, zorder=8))
        ax.add_patch(Circle((v["x"], v["y"]), (v["hole"] or 12) / 2, facecolor="white",
                            edgecolor="none", zorder=9))


def ref_centers(pads):
    acc = {}
    for p in pads:
        a = acc.setdefault(p["ref"], [0.0, 0.0, 0, 1e9, -1e9, 1e9, -1e9])
        a[0] += p["x"]; a[1] += p["y"]; a[2] += 1
        a[3] = min(a[3], p["x"]); a[4] = max(a[4], p["x"]); a[5] = min(a[5], p["y"]); a[6] = max(a[6], p["y"])
    return {k: (v[0] / v[2], v[1] / v[2], v[4] - v[3], v[6] - v[5]) for k, v in acc.items()}


def base_board(ax, g, title):
    ox, oy, x2, y2 = g["outline"]["x1"], g["outline"]["y1"], g["outline"]["x2"], g["outline"]["y2"]
    ax.add_patch(Rectangle((ox, oy), x2 - ox, y2 - oy, facecolor="#f7f3e9", edgecolor="#2c3e50", linewidth=2.2, zorder=1))
    ax.set_xlim(ox - 80, x2 + 80); ax.set_ylim(oy - 80, y2 + 80)
    ax.set_aspect("equal"); ax.set_xlabel("mil"); ax.set_ylabel("mil")
    ax.set_title(title, fontsize=13)
    ax.grid(color="#dddddd", linewidth=0.4, zorder=0)


def label_refs(ax, g, size=5.0):
    for ref, (cx, cy, w, h) in ref_centers(g["pads"]).items():
        if ref == "U4":
            continue
        color = "#b9770e" if ref in DECAPS else "#1b2631"
        ax.text(cx, cy + h / 2 + 18, ref, fontsize=size, ha="center", va="bottom", color=color, zorder=12)


# ---------- 1) 母本：仅摆放 ----------
fig, ax = plt.subplots(figsize=(15, 12), dpi=150)
base_board(ax, master, "hs_bga 母本（placement-only，未布线/未铺铜）· 82 件 / 328 焊盘 / 6 铜层 · 2800×2200 mil")
draw_pads(ax, master["pads"])
draw_designators(ax, load_designators(MASTER_EPCB2))
u4 = [p for p in master["pads"] if p["ref"] == "U4"]
ux = sum(p["x"] for p in u4) / len(u4); uy = sum(p["y"] for p in u4) / len(u4)
ax.add_patch(Circle((ux, uy), 200, facecolor="none", edgecolor="#e74c3c", linewidth=1.2, linestyle="--", zorder=11))
ax.text(ux, uy - 190, "U4 BGA144 · 200 mil 去耦圈", fontsize=8, color="#e74c3c", ha="center", va="top", zorder=12)
ax.text(0.01, 0.985, "白色小字 = 顶层丝印位号（ATTR Designator）；虚线圆 = 200 mil 经验去耦半径；红矩形 = 顶层贴片焊盘；黄圆 = 圆焊盘（BGA 球/测试点）；右侧色块 = 各层走线",
        transform=ax.transAxes, fontsize=8, va="top", color="#333333")
plt.tight_layout()
fig.savefig(OUT + "hs_bga_placement.png"); plt.close(fig)

# ---------- 2) S3 COMMIT 布线后板 ----------
fig, ax = plt.subplots(figsize=(15, 12), dpi=150)
base_board(ax, routed, "hs_bga 布线后（新布局 COMMIT 工作副本，真实 lceda-pro 自动布线 8 关键网：11/14 = 78.57%）")
draw_pads(ax, routed["pads"], alpha=0.85)
draw_tracks(ax, routed["tracks"])
draw_vias(ax, routed["vias"])
draw_designators(ax, load_designators(ROUTED_EPCB2))
# 图例
from matplotlib.lines import Line2D
handles = [Line2D([0], [0], color=LAYER_COLOR[k], lw=3, label=f"{LAYER_NAME[k]}  ({sum(1 for t in routed['tracks'] if t['layer']==k)} 段)")
           for k in (1, 2, 15, 16, 17)]
handles.append(Line2D([0], [0], marker="o", color="w", markerfacecolor="#7f8c8d", markeredgecolor="black", markersize=7,
                      label=f"过孔 ({len(routed['vias'])})"))
ax.legend(handles=handles, loc="lower left", fontsize=8, framealpha=0.92)
plt.tight_layout()
fig.savefig(OUT + "hs_bga_routed.png"); plt.close(fig)

# ---------- 3) BGA 区域放大 ----------
for tag, g, fname, ttl in [
    ("routed", routed, "hs_bga_bga_zoom_routed.png", "U4 BGA144 放大（新布局布线后）：去耦环绕 U4 + 扇出过孔 + 关键网走线"),
    ("master", master, "hs_bga_bga_zoom_placement.png", "U4 BGA144 放大（母本）：12×12 / pitch 31.5 mil / 球径 15.7 mil"),
]:
    fig, ax = plt.subplots(figsize=(11, 11), dpi=160)
    ax.set_facecolor("#f7f3e9")
    ax.set_xlim(ux - 235, ux + 235); ax.set_ylim(uy - 235, uy + 235)
    ax.set_aspect("equal"); ax.grid(color="#e5e5e5", linewidth=0.5)
    if tag == "routed":
        draw_tracks(ax, g["tracks"])
        draw_vias(ax, g["vias"])
    draw_pads(ax, g["pads"])
    if tag == "routed":
        for p in g["pads"]:
            if p["ref"] == "U4" and p["net"] in KEY_NETS:
                ax.text(p["x"], p["y"] - 28, p["net"], fontsize=5.2, ha="center", va="top", color="#0b5394", zorder=14)
    ax.set_title(ttl, fontsize=12)
    ax.set_xlabel("mil"); ax.set_ylabel("mil")
    plt.tight_layout()
    fig.savefig(OUT + fname); plt.close(fig)

print("rendered")
