'use strict';
/**
 * sch-label-fit.js — 原理图文字避让（离线、确定性）。
 *
 * 问题：位号/名称、电源旗标名、端口名、导线网络名的默认落点是固定偏移，
 * 只看符号本身，不看周围已经画好的东西——结果文字压到邻件、旗标名互相
 * 叠字、网络名落在别人的导线上（sch_layout_metrics.py 的 TT/TB/TW 类）。
 *
 * 做法：布线完成后，把每段文字的候选落点按优先级试一遍，选第一个「与已
 * 占用区域（元件体 / 旗标体 / 端口体 / 导线 / 已放文字）零相交」的位置；
 * 全都冲突时选冲突面积最小的那个。只改文字锚点（ATTR 的 x/y/align），
 * 不动任何电气几何（元件、导线、旗标位置都不变）。
 *
 * 输出是给 build.js 的 override：
 *   parts: Map(pl → {Designator:{x,y,align}, Name:{x,y,align}})
 *   flags: Map(flag → {x,y,align})
 *   ports: Map(port → {x,y,align})
 *   wires: Map(wire → {x,y,align})
 */

const G = require('./geom');

const EPS = 0.5;
const ov = (a, b, e) => a.x1 < b.x2 - (e === undefined ? EPS : e) && b.x1 < a.x2 - (e === undefined ? EPS : e)
  && a.y1 < b.y2 - (e === undefined ? EPS : e) && b.y1 < a.y2 - (e === undefined ? EPS : e);
const intersectArea = (a, b) => Math.max(0, Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1))
  * Math.max(0, Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1));

function textW(s, fs) {
  let w = 0;
  for (const ch of String(s)) w += ch.codePointAt(0) > 0x2e80 ? 1.0 : 0.62;
  return w * fs;
}

/** anchor(x,y) + align → rect（与 sch_layout_metrics.py 的 _text_box 同规则）。 */
function textBox(x, y, w, h, align) {
  const al = align || 'LEFT_BOTTOM';
  let x1; let x2;
  if (al.startsWith('LEFT')) { x1 = x; x2 = x + w; } else if (al.startsWith('RIGHT')) { x1 = x - w; x2 = x; } else { x1 = x - w / 2; x2 = x + w / 2; }
  let y1; let y2;
  if (al.endsWith('BOTTOM')) { y1 = y; y2 = y + h; } else if (al.endsWith('TOP')) { y1 = y - h; y2 = y; } else { y1 = y - h / 2; y2 = y + h / 2; }
  return { x1, y1, x2, y2 };
}

/** 元件体的落地包围盒（与 build.js 的 bodyExtent 同规则：只取符号 bbox 四角）。 */
function bodyBox(pl) {
  const bb = pl.sym && pl.sym.bbox;
  if (!bb) return pl.extent ? { x1: pl.extent.x1, y1: pl.extent.y1, x2: pl.extent.x2, y2: pl.extent.y2 } : null;
  const pts = [[bb.x1, bb.y1], [bb.x2, bb.y1], [bb.x2, bb.y2], [bb.x1, bb.y2]]
    .map(([x, y]) => G.rotate(x, y, pl.rotation || 0));
  const xs = pts.map((p) => pl.x + p.x); const ys = pts.map((p) => pl.y + p.y);
  return { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
}

/** Pin Name / Pin Number text boxes of one placed symbol (what the client draws
 *  inside/at the pins). Used only as label-avoidance obstacles, never moved. */
function pinTextBoxes(pl) {
  const doc = pl && pl.sym && pl.sym.entry && pl.sym.entry.symbolDoc;
  if (!Array.isArray(doc)) return [];
  const recs = [];
  for (const line of doc) {
    if (typeof line !== 'string') continue;
    const cut = line.indexOf('||');
    if (cut < 0) continue;
    try {
      const head = JSON.parse(line.slice(0, cut));
      let src = line.slice(cut + 2).replace(/\|+\s*$/, '');
      const body = src.trim() ? JSON.parse(src) : {};
      recs.push({ head, body });
    } catch (e) { /* tolerate stray records */ }
  }
  const pinIds = new Set(recs.filter((r) => r.head && r.head.type === 'PIN').map((r) => r.head.id));
  const out = [];
  const rot = pl.rotation || 0;
  for (const r of recs) {
    const b = r.body;
    if (!b || r.head.type !== 'ATTR' || !pinIds.has(b.parentId)) continue;
    if (b.key !== 'Pin Name' && b.key !== 'Pin Number') continue;
    if (!b.valueVisible || b.x === undefined || b.x === null) continue;
    const val = String(b.value === undefined || b.value === null ? '' : b.value);
    if (!val) continue;
    const fs = b.fontSize || 7;
    // local box, then rotate its four corners with the component (text rotates too)
    const lb = textBox(b.x, b.y, textW(val, fs), fs * 0.95, b.align);
    const cs = [[lb.x1, lb.y1], [lb.x2, lb.y1], [lb.x2, lb.y2], [lb.x1, lb.y2]].map(([x, y]) => G.rotate(x, y, rot));
    const xs = cs.map((p) => pl.x + p.x); const ys = cs.map((p) => pl.y + p.y);
    out.push({ x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) });
  }
  return out;
}

function portBody(port) {
  const d = port.dir && (port.dir.x || port.dir.y) ? port.dir : { x: 1, y: 0 };
  if (d.x > 0) return { x1: port.x, y1: port.y - 8, x2: port.x + 40, y2: port.y + 8 };
  if (d.x < 0) return { x1: port.x - 40, y1: port.y - 8, x2: port.x, y2: port.y + 8 };
  if (d.y > 0) return { x1: port.x - 8, y1: port.y, x2: port.x + 8, y2: port.y + 40 };
  return { x1: port.x - 8, y1: port.y - 40, x2: port.x + 8, y2: port.y };
}

function flagBody(flag) {
  const down = flag.style === 'down';
  return down ? { x1: flag.x - 12, y1: flag.y - 20, x2: flag.x + 12, y2: flag.y + 2 }
    : { x1: flag.x - 12, y1: flag.y - 2, x2: flag.x + 12, y2: flag.y + 20 };
}

function segBox(s) {
  const m = 2;
  return { x1: Math.min(s.x1, s.x2) - m, y1: Math.min(s.y1, s.y2) - m, x2: Math.max(s.x1, s.x2) + m, y2: Math.max(s.y1, s.y2) + m };
}

/** 候选落点：位号/名称的 4 方位。 */
function partCandidates(body, twoPin, vertical) {
  const cx = (body.x1 + body.x2) / 2; const cy = (body.y1 + body.y2) / 2;
  const des = String(twoPin); void des;
  const up = { Designator: { x: body.x1, y: body.y2 + 8, align: 'LEFT_BOTTOM' }, Name: { x: body.x1, y: body.y1 - 12, align: 'LEFT_BOTTOM' } };
  const right = { Designator: { x: body.x2 + 8, y: cy + 6, align: 'LEFT_MIDDLE' }, Name: { x: body.x2 + 8, y: cy - 6, align: 'LEFT_MIDDLE' } };
  const left = { Designator: { x: body.x1 - 8, y: cy + 6, align: 'RIGHT_MIDDLE' }, Name: { x: body.x1 - 8, y: cy - 6, align: 'RIGHT_MIDDLE' } };
  const down = { Designator: { x: body.x1, y: body.y1 - 14, align: 'LEFT_BOTTOM' }, Name: { x: body.x1, y: body.y2 + 4, align: 'LEFT_BOTTOM' } };
  const topCenter = { Designator: { x: cx, y: body.y2 + 8, align: 'CENTER_BOTTOM' }, Name: { x: cx, y: body.y1 - 12, align: 'CENTER_BOTTOM' } };
  if (twoPin && vertical) return [right, left, up, topCenter, down];
  return [up, right, left, topCenter, down];
}

function flagCandidates(flag) {
  const down = flag.style === 'down';
  const base = down ? { x: flag.x, y: flag.y - 19, align: 'CENTER_TOP' } : { x: flag.x, y: flag.y + 10, align: 'CENTER_BOTTOM' };
  const altSide = down ? { x: flag.x, y: flag.y + 6, align: 'CENTER_BOTTOM' } : { x: flag.x, y: flag.y - 10, align: 'CENTER_TOP' };
  const r = { x: flag.x + 14, y: flag.y, align: 'LEFT_MIDDLE' };
  const l = { x: flag.x - 14, y: flag.y, align: 'RIGHT_MIDDLE' };
  const far = down ? { x: flag.x, y: flag.y - 34, align: 'CENTER_TOP' } : { x: flag.x, y: flag.y + 26, align: 'CENTER_BOTTOM' };
  const far2 = down ? { x: flag.x, y: flag.y - 50, align: 'CENTER_TOP' } : { x: flag.x, y: flag.y + 40, align: 'CENTER_BOTTOM' };
  const r2 = { x: flag.x + 24, y: flag.y, align: 'LEFT_MIDDLE' };
  const l2 = { x: flag.x - 24, y: flag.y, align: 'RIGHT_MIDDLE' };
  const rUp = { x: flag.x + 14, y: flag.y + (down ? 12 : -12), align: 'LEFT_MIDDLE' };
  const lUp = { x: flag.x - 14, y: flag.y + (down ? 12 : -12), align: 'RIGHT_MIDDLE' };
  // 拥挤处（BGA 引脚间夹着多个电源符号）再给更远/斜向的位置
  const r3 = { x: flag.x + 36, y: flag.y, align: 'LEFT_MIDDLE' };
  const l3 = { x: flag.x - 36, y: flag.y, align: 'RIGHT_MIDDLE' };
  const r4 = { x: flag.x + 50, y: flag.y, align: 'LEFT_MIDDLE' };
  const l4 = { x: flag.x - 50, y: flag.y, align: 'RIGHT_MIDDLE' };
  const diag = [];
  for (const dy of [12, 22, 34, 48, 64, 80]) {
    const yy = flag.y + (down ? -dy : dy);
    diag.push({ x: flag.x + 16, y: yy, align: down ? 'LEFT_TOP' : 'LEFT_BOTTOM' });
    diag.push({ x: flag.x - 16, y: yy, align: down ? 'RIGHT_TOP' : 'RIGHT_BOTTOM' });
  }
  // 2D 小网格兜底：拥挤的 BGA 电源符号区任何方向都能找到一个空位
  const grid = [];
  for (const dx of [-44, -32, -20, -10, 10, 20, 32, 44]) {
    for (const dy of [10, 20, 30, 40, 52, 64, 78]) {
      for (const sy of [1, -1]) {
        const yy = flag.y + sy * dy;
        grid.push({ x: flag.x + dx, y: yy, align: `${dx < 0 ? 'RIGHT' : 'LEFT'}_${(down ? sy < 0 : sy > 0) ? 'TOP' : 'BOTTOM'}` });
      }
    }
  }
  return [base, r, l, altSide, far, far2, r2, l2, rUp, lUp, r3, l3, r4, l4, ...diag, ...grid];
}

function portCandidates(port) {
  const d = port.dir && (port.dir.x || port.dir.y) ? port.dir : { x: 1, y: 0 };
  const OUT = 45;
  const list = [];
  if (d.x > 0) {
    list.push({ x: port.x + OUT, y: port.y, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x + 20, y: port.y + 14, align: 'CENTER_BOTTOM' });
    list.push({ x: port.x + 20, y: port.y - 10, align: 'CENTER_TOP' });
    list.push({ x: port.x + 20, y: port.y, align: 'CENTER_MIDDLE' });
    list.push({ x: port.x + 40, y: port.y + 20, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x + 40, y: port.y - 20, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x + 40, y: port.y + 36, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x + 40, y: port.y - 36, align: 'LEFT_MIDDLE' });
    for (const dy of [56, 72, 90]) {
      for (const dx of [20, 40, 62]) {
        list.push({ x: port.x + dx, y: port.y + dy, align: 'LEFT_MIDDLE' });
        list.push({ x: port.x + dx, y: port.y - dy, align: 'LEFT_MIDDLE' });
      }
    }
  } else if (d.x < 0) {
    list.push({ x: port.x - OUT, y: port.y, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 20, y: port.y + 14, align: 'CENTER_BOTTOM' });
    list.push({ x: port.x - 20, y: port.y - 10, align: 'CENTER_TOP' });
    list.push({ x: port.x - 20, y: port.y, align: 'CENTER_MIDDLE' });
    list.push({ x: port.x - 40, y: port.y + 20, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 40, y: port.y - 20, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 40, y: port.y + 36, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 40, y: port.y - 36, align: 'RIGHT_MIDDLE' });
    for (const dy of [56, 72, 90]) {
      for (const dx of [20, 40, 62]) {
        list.push({ x: port.x - dx, y: port.y + dy, align: 'RIGHT_MIDDLE' });
        list.push({ x: port.x - dx, y: port.y - dy, align: 'RIGHT_MIDDLE' });
      }
    }
  } else {
    const cap = d.y > 0 ? 'CENTER_BOTTOM' : 'CENTER_TOP';
    list.push({ x: port.x + 12, y: port.y + d.y * 20, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x, y: port.y + d.y * 46, align: cap });
    list.push({ x: port.x, y: port.y + d.y * 8, align: cap });
    // 竖向端口也可以把名字贴到端口左侧/更远的上空位，避开相邻竖导线
    list.push({ x: port.x - 12, y: port.y + d.y * 20, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 12, y: port.y + d.y * 8, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x - 12, y: port.y - d.y * 10, align: 'RIGHT_MIDDLE' });
    list.push({ x: port.x, y: port.y + d.y * 62, align: cap });
    list.push({ x: port.x + 12, y: port.y - d.y * 8, align: 'LEFT_MIDDLE' });
    list.push({ x: port.x - 12, y: port.y - d.y * 8, align: 'RIGHT_MIDDLE' });
    // 拥挤区域再向外找空位（不遮挡邻端口/器件）
    for (const dy of [80, 100, 120, 145]) {
      const yy = port.y + d.y * dy;
      list.push({ x: port.x, y: yy, align: cap });
      list.push({ x: port.x + 12, y: yy, align: 'LEFT_MIDDLE' });
      list.push({ x: port.x - 12, y: yy, align: 'RIGHT_MIDDLE' });
    }
  }
  return list;
}

/** Routed wire segs are {x1,y1,x2,y2}; older fixtures use startX/startY/endX/endY.
 *  Normalize to the start/end shape so a field-name drift can never turn a
 *  candidate into NaN (JSON null) again. */
function normalizeSegs(wire) {
  return (wire.segs || []).map((s) => ({
    startX: Number.isFinite(s.startX) ? s.startX : s.x1,
    startY: Number.isFinite(s.startY) ? s.startY : s.y1,
    endX: Number.isFinite(s.endX) ? s.endX : s.x2,
    endY: Number.isFinite(s.endY) ? s.endY : s.y2
  }));
}

/** 导线网络名候选：默认锚点来自 wireBlock 规则，再给几个翻转/换段。 */
function wireCandidates(wire) {
  const segs = normalizeSegs(wire);
  const last = segs[segs.length - 1];
  const first = segs[0];
  const snap5 = (n) => Math.round(n / 5) * 5;
  const out = [];
  const vert = (s) => Math.abs(s.startX - s.endX) < 1e-6;
  const mkHoriz = (s, side) => {
    const leftward = s.endX < s.startX;
    if (side === 'end') {
      return { x: snap5(s.endX + (leftward ? -3 : 3)), y: snap5(s.endY), align: leftward ? 'RIGHT_MIDDLE' : 'LEFT_MIDDLE' };
    }
    if (side === 'start') {
      const rightward = s.endX > s.startX;
      return { x: snap5(s.startX + (rightward ? -3 : 3)), y: snap5(s.startY), align: rightward ? 'RIGHT_MIDDLE' : 'LEFT_MIDDLE' };
    }
    const mx = (s.startX + s.endX) / 2; const my = (s.startY + s.endY) / 2;
    return side === 'above'
      ? { x: snap5(mx), y: snap5(my + 3), align: 'CENTER_BOTTOM' }
      : { x: snap5(mx), y: snap5(my - 3), align: 'CENTER_TOP' };
  };
  const mkVert = (s, side) => (side === 'left'
    ? { x: snap5(s.endX - 5), y: snap5(s.endY), align: 'RIGHT_MIDDLE' }
    : { x: snap5(s.endX + 5), y: snap5(s.endY), align: 'LEFT_MIDDLE' });
  const addSegs = (s) => {
    if (vert(s)) {
      out.push(mkVert(s, 'right'), mkVert(s, 'left'));
      out.push({ x: snap5(s.endX), y: snap5((s.startY + s.endY) / 2), align: 'LEFT_MIDDLE' });
      const my = snap5((s.startY + s.endY) / 2);
      for (const off of [10, 15]) {
        out.push({ x: snap5(s.endX + off), y: my, align: 'LEFT_MIDDLE' });
        out.push({ x: snap5(s.endX - off), y: my, align: 'RIGHT_MIDDLE' });
      }
    } else {
      out.push(mkHoriz(s, 'end'), mkHoriz(s, 'start'), mkHoriz(s, 'above'), mkHoriz(s, 'below'));
      // extra clearance candidates (clear of wires / ports / pin texts when the
      // greedy first four all collide): above/below the wire and the free end
      const leftward = s.endX < s.startX;
      const ex = snap5(s.endX + (leftward ? -3 : 3));
      const ey = snap5(s.endY);
      const mx = snap5((s.startX + s.endX) / 2);
      for (const dy of [10, 15, 20, 25, 30, 35, 42, 50, 58]) {
        out.push({ x: mx, y: snap5(ey + dy), align: 'CENTER_BOTTOM' });
        out.push({ x: mx, y: snap5(ey - dy), align: 'CENTER_TOP' });
        out.push({ x: ex, y: snap5(ey + dy), align: leftward ? 'RIGHT_BOTTOM' : 'LEFT_BOTTOM' });
        out.push({ x: ex, y: snap5(ey - dy), align: leftward ? 'RIGHT_BOTTOM' : 'LEFT_BOTTOM' });
        // quarter points: short stubs often have a free pocket near one end only
        for (const t of [0.25, 0.75]) {
          const qx = snap5(s.startX + (s.endX - s.startX) * t);
          out.push({ x: qx, y: snap5(ey + dy), align: 'CENTER_BOTTOM' });
          out.push({ x: qx, y: snap5(ey - dy), align: 'CENTER_TOP' });
        }
      }
    }
  };
  addSegs(last);
  if (segs.length > 1) addSegs(first);
  // 导线名字的小网格兜底（围绕最后一段的中线，沿 X/Y 多档偏移）
  {
    const s = last;
    const mx = snap5((s.startX + s.endX) / 2);
    const my = snap5((s.startY + s.endY) / 2);
    for (const dx of [-40, -28, -16, 0, 16, 28, 40]) {
      for (const dy of [8, 14, 22, 30, 40, 52, 66]) {
        for (const sy of [1, -1]) {
          out.push({ x: snap5(mx + dx), y: snap5(my + sy * dy), align: sy > 0 ? 'CENTER_BOTTOM' : 'CENTER_TOP' });
        }
      }
    }
  }
  return out;
}

function fitLabels(design, placements, routed, blocks) {
  const parts = new Map(); const flags = new Map(); const ports = new Map(); const wires = new Map();
  const sheets = new Set();
  for (const pl of placements) sheets.add(pl.sheet || 1);
  for (const w of routed.wires) sheets.add(w.sheet || 1);

  for (const s of sheets) {
    const sheetPls = placements.filter((pl) => (pl.sheet || 1) === s);
    const sheetWires = routed.wires.filter((w) => (w.sheet || 1) === s);
    const sheetFlags = routed.flags.filter((f) => (f.sheet || 1) === s);
    const sheetPorts = routed.ports.filter((p) => (p.sheet || 1) === s);

    const obstacles = [];   // 不可被文字压到的几何
    for (const pl of sheetPls) {
      const b = bodyBox(pl);
      if (b) obstacles.push({ r: b, kind: 'part' });
      for (const pb of pinTextBoxes(pl)) obstacles.push({ r: pb, kind: 'pintext' });
    }
    for (const f of sheetFlags) obstacles.push({ r: flagBody(f), kind: 'flag' });
    for (const p of sheetPorts) obstacles.push({ r: portBody(p), kind: 'port' });
    for (const w of sheetWires) for (const sg of w.segs) obstacles.push({ r: segBox(sg), kind: 'wire' });

    const placed = [];      // 已放文字框
    const cost = (box) => {
      let c = 0;
      for (const o of obstacles) if (ov(box, o.r, EPS)) c += 1 + intersectArea(box, o.r) / 100;
      for (const t of placed) if (ov(box, t, EPS)) c += 2 + intersectArea(box, t) / 100;
      return c;
    };

    // 1) 元件位号 / 名称
    for (const pl of sheetPls) {
      const body = bodyBox(pl);
      if (!body) continue;
      const twoPin = pl.sym && pl.sym.pins && pl.sym.pins.length <= 2;
      const vertical = twoPin && (body.y2 - body.y1) > (body.x2 - body.x1);
      const name = pl.part.name || pl.part.value || null;
      const desText = pl.part.multiUnitBase || pl.part.id;
      const cands = partCandidates(body, twoPin, vertical);
      let best = null;
      for (const cnd of cands) {
        let c = 0;
        const boxes = [];
        for (const key of ['Designator', 'Name']) {
          const t = key === 'Designator' ? desText : name;
          if (!t) continue;
          const fs = 6.75;
          const b = textBox(cnd[key].x, cnd[key].y, textW(t, fs), fs * 1.15, cnd[key].align);
          c += cost(b);
          boxes.push(b);
        }
        if (!best || c < best.c) best = { c, cnd, boxes };
        if (c === 0) break;
      }
      if (best) {
        parts.set(pl, { Designator: best.cnd.Designator, Name: best.cnd.Name });
        placed.push(...best.boxes);
      }
    }

    // 2) 导线网络名
    for (const w of sheetWires) {
      const label = w.net;
      if (!label) continue;
      const cands = wireCandidates(w);
      const fs = 7.5;
      const bad = cands.find((c) => !Number.isFinite(c.x) || !Number.isFinite(c.y)
        || typeof c.x !== 'number' || typeof c.y !== 'number');
      if (!cands.length || bad) {
        throw new Error(`wire label candidates invalid for net "${label}" (segs=${JSON.stringify(w.segs)})`);
      }
      let best = null;
      for (const cnd of cands) {
        const b = textBox(cnd.x, cnd.y, textW(label, fs), fs * 1.15, cnd.align);
        const c = cost(b);
        if (!best || c < best.c) best = { c, cnd, box: b };
        if (c === 0) break;
      }
      if (best) { wires.set(w, best.cnd); placed.push(best.box); }
    }

    // 3) 电源旗标名
    for (const f of sheetFlags) {
      const cands = flagCandidates(f);
      const fs = 7.0;
      let best = null;
      for (const cnd of cands) {
        const b = textBox(cnd.x, cnd.y, textW(f.net, fs), fs * 1.15, cnd.align);
        const c = cost(b);
        if (!best || c < best.c) best = { c, cnd, box: b };
        if (c === 0) break;
      }
      if (best) { flags.set(f, best.cnd); placed.push(best.box); }
    }

    // 4) 端口名
    for (const p of sheetPorts) {
      const cands = portCandidates(p);
      const fs = 7.0;
      let best = null;
      for (const cnd of cands) {
        const b = textBox(cnd.x, cnd.y, textW(p.net, fs), fs * 1.15, cnd.align);
        const c = cost(b);
        if (!best || c < best.c) best = { c, cnd, box: b };
        if (c === 0) break;
      }
      if (best) { ports.set(p, best.cnd); placed.push(best.box); }
    }
  }
  void blocks; void design;
  return { parts, flags, ports, wires };
}

module.exports = { fitLabels, textBox, textW };
