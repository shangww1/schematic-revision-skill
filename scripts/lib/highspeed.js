'use strict';
/**
 * highspeed.js — 高速信号完整性度量（S2-1，纯函数，无三方依赖）。
 *
 * 五类能力（每类都带 tier，绝不夸大）：
 *
 *  1. 阻抗（tier: declared+estimated / measured）
 *     微带  Z0 = 87/√(Er+1.41) · ln(5.98·H / (0.8·W+T))
 *     带状  Z0 = 60/√(Er)     · ln(4·b / (0.67π·(0.8·W+T)))
 *     差分  Zdiff = 2·Z0·(1 − 0.48·e^(−0.96·S/H))
 *     用二分法由目标阻抗反解 W / S；对实际走线按层几何反算 Z0 与目标比偏差。
 *     注：公式为 IPC-2141 闭式近似，偏保守（±10% 级），不是 2D 场解。
 *
 *  2. 差分对（tier: declared+measured）
 *     两网长度差、最小边沿间距（同层平行段）。
 *
 *  3. 等长组（tier: declared+measured）
 *     按网汇总走线长度（含可选过孔等效长度），报 max−min 与容差。
 *
 *  4. 参考平面（tier: declared only when no copper）
 *     对信号线投影采样，检查参考层 POLY/POUR/FILL 的覆盖；无铺铜即如实报 no_copper。
 *
 *  5. 串扰（tier: measured，纯几何）
 *     同层不同网平行段：边沿间距 < 3H 且重叠长度 ≥ 阈值 → 报警。
 *
 * 板子几何取自 `drc.pcbGeometry(file)` 与 `drc.pcbCopperPolygons(file)`。
 */

const fs = require('fs');
const drc = require('./drc');

// ---------------------------------------------------------------- 闭式公式
function microstripZ0(W, H, T, Er) {
  // W/H/T 同单位；Er 相对介电常数
  return (87 / Math.sqrt(Er + 1.41)) * Math.log((5.98 * H) / (0.8 * W + T));
}

function striplineZ0(W, b, T, Er) {
  return (60 / Math.sqrt(Er)) * Math.log((4 * b) / (0.67 * Math.PI * (0.8 * W + T)));
}

function diffZdiff(z0, S, H) {
  return 2 * z0 * (1 - 0.48 * Math.exp(-0.96 * S / H));
}

/** 二分法：解 f(W) = target 的 W（f 随 W 单调递减，区间 [lo, hi]） */
function bisect(decreasing, target, lo, hi, iters) {
  let a = lo; let b = hi;
  for (let i = 0; i < (iters || 80); i += 1) {
    const m = (a + b) / 2;
    const v = decreasing(m);
    // decreasing: 值随参数增大而减小 → 目标偏大需要更宽
    if ((v > target) === true) a = m; else b = m;
  }
  return (a + b) / 2;
}

function solveMicrostripWidth(targetOhm, H, T, Er) {
  return bisect((W) => microstripZ0(W, H, T, Er), targetOhm, 0.5, 200);
}

function solveStriplineWidth(targetOhm, b, T, Er) {
  return bisect((W) => striplineZ0(W, b, T, Er), targetOhm, 0.5, 200);
}

/**
 * 差分对求解：给定目标 Zdiff、间距 S、层几何，反解线宽 W。
 * 单端 Z0 由 Zdiff / (2·(1−0.48·e^(−0.96S/H))) 得到，再按微带/带状反解 W。
 */
function solveDiffPair(opts) {
  const o = opts || {};
  const H = Number(o.H);
  const Er = Number(o.Er);
  const T = Number(o.T) || 1.378;
  const S = Number(o.gap);
  const target = Number(o.targetZdiff);
  const mode = o.mode === 'stripline' ? 'stripline' : 'microstrip';
  if (!(H > 0) || !(Er > 0) || !(S > 0) || !(target > 0)) return null;
  const k = 2 * (1 - 0.48 * Math.exp(-0.96 * S / H));
  const z0Target = target / k;
  const W = mode === 'stripline'
    ? solveStriplineWidth(z0Target, H, T, Er)
    : solveMicrostripWidth(z0Target, H, T, Er);
  const z0 = mode === 'stripline' ? striplineZ0(W, H, T, Er) : microstripZ0(W, H, T, Er);
  return {
    mode, gap: S, H, Er, T,
    width: Math.round(W * 100) / 100,
    z0Single: Math.round(z0 * 100) / 100,
    zdiff: Math.round(diffZdiff(z0, S, H) * 100) / 100,
    targetZdiff: target
  };
}

// ---------------------------------------------------------------- 叠层读取
function _parseLine(line) {
  const i = line.indexOf('||');
  if (i < 0) return null;
  let body = line.slice(i + 2);
  if (body.endsWith('|')) body = body.slice(0, -1);
  try {
    return { head: JSON.parse(line.slice(0, i)), body: JSON.parse(body) };
  } catch (e) { return null; }
}

/**
 * 读 PCB 段的叠层（LAYER + LAYER_PHYS，按 zIndex 排序）。
 * 返回 {copper:[{layerId,name,thickness}], diel:[{layerId,thickness,er}], geo:{layerId->{mode,H,Er,T}}, total}
 */
function readStackup(file) {
  const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/);
  let curDoc = null;
  const copperUse = new Map();
  const phys = [];
  for (const line of lines) {
    const r = _parseLine(line);
    if (!r) continue;
    if (r.head.type === 'DOCHEAD') { curDoc = r.body && r.body.docType; continue; }
    if (curDoc !== 'PCB') continue;
    if (r.head.type === 'LAYER' && r.body && r.body.use === true
      && ['TOP', 'BOTTOM', 'SIGNAL'].indexOf(r.body.layerType) >= 0) {
      copperUse.set(Number(r.body.layerId), String(r.body.layerName || ''));
    } else if (r.head.type === 'LAYER_PHYS' && r.body) {
      let lid = null;
      try { const a = JSON.parse(r.head.id); lid = Number(a[1]); } catch (e) { lid = null; }
      if (lid === null || Number.isNaN(lid)) continue;
      phys.push({ layerId: lid, thickness: Number(r.body.thickness) || 0, er: Number(r.body.permittivity) || 0, z: Number(r.body.zIndex) || 0 });
    }
  }
  phys.sort((a, b) => a.z - b.z);
  const copper = [];
  let pendingDiel = []; // dielectric rows since last copper
  const between = [];   // between[i] = dielectric aggregate between copper i and i+1
  for (const row of phys) {
    if (copperUse.has(row.layerId)) {
      if (copper.length) between.push(pendingDiel);
      pendingDiel = [];
      copper.push({ layerId: row.layerId, name: copperUse.get(row.layerId), thickness: row.thickness || 1.378 });
    } else if (row.thickness > 0) {
      pendingDiel.push(row);
    }
  }
  const agg = (rows) => {
    let t = 0; let te = 0;
    for (const r of rows) { t += r.thickness; te += r.thickness * (r.er || 4.2); }
    return { H: t, Er: t > 0 ? te / t : 4.2 };
  };
  const geo = new Map();
  copper.forEach((c, i) => {
    if (i === 0 && between[0]) {
      const d = agg(between[0]);
      geo.set(c.layerId, { mode: 'microstrip', H: d.H, Er: d.Er, T: c.thickness });
    } else if (i === copper.length - 1 && between[between.length - 1]) {
      const d = agg(between[between.length - 1]);
      geo.set(c.layerId, { mode: 'microstrip', H: d.H, Er: d.Er, T: c.thickness });
    } else if (i > 0 && i < copper.length - 1) {
      const d = agg((between[i - 1] || []).concat(between[i] || []));
      geo.set(c.layerId, { mode: 'stripline', H: d.H, Er: d.Er, T: c.thickness });
    }
  });
  let total = 0;
  for (const p of phys) total += p.thickness;
  return { copper, geo, total };
}

function z0AtWidth(geo, W) {
  if (!geo) return null;
  return geo.mode === 'stripline'
    ? striplineZ0(W, geo.H, geo.T, geo.Er)
    : microstripZ0(W, geo.H, geo.T, geo.Er);
}

// ---------------------------------------------------------------- 几何工具
function segLen(t) { return Math.hypot(t.x2 - t.x1, t.y2 - t.y1); }

function pathLength(tracks, net) {
  let len = 0; let n = 0;
  for (const t of tracks) {
    if (t.net !== net) continue;
    len += segLen(t); n += 1;
  }
  return { length: len, segments: n };
}

/** 两条线段是否平行（夹角 < 2°）且边沿间距为多少、重叠投影长度多少 */
function parallelGap(a, b) {
  const ax = a.x2 - a.x1; const ay = a.y2 - a.y1;
  const bx = b.x2 - b.x1; const by = b.y2 - b.y1;
  const la = Math.hypot(ax, ay); const lb = Math.hypot(bx, by);
  if (la < 1e-9 || lb < 1e-9) return null;
  const uax = ax / la; const uay = ay / la;
  const ubx = bx / lb; const uby = by / lb;
  const dot = Math.abs(uax * ubx + uay * uby);
  const ang = Math.acos(Math.min(1, dot)) * 180 / Math.PI;
  if (ang > 2) return null;
  // perpendicular distance between lines
  const dx = b.x1 - a.x1; const dy = b.y1 - a.y1;
  const perp = Math.abs(dx * (-uay) + dy * uax);
  // projection overlap along a's direction
  const ux = dot >= 0 ? uax : -uax; const uy = dot >= 0 ? uay : -uay;
  const a0 = a.x1 * ux + a.y1 * uy; const a1 = a.x2 * ux + a.y2 * uy;
  const b0 = b.x1 * ux + b.y1 * uy; const b1 = b.x2 * ux + b.y2 * uy;
  const lo = Math.max(Math.min(a0, a1), Math.min(b0, b1));
  const hi = Math.min(Math.max(a0, a1), Math.max(b0, b1));
  const overlap = hi - lo;
  if (overlap <= 0) return null;
  const edgeGap = perp - (a.width || 0) / 2 - (b.width || 0) / 2;
  return { edgeGap, centerGap: perp, overlap, angle: ang };
}

function pointInPoly(p, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i].x !== undefined ? poly[i].x : poly[i][0];
    const yi = poly[i].y !== undefined ? poly[i].y : poly[i][1];
    const xj = poly[j].x !== undefined ? poly[j].x : poly[j][0];
    const yj = poly[j].y !== undefined ? poly[j].y : poly[j][1];
    const hit = ((yi > p.y) !== (yj > p.y))
      && (p.x < (xj - xi) * (p.y - yi) / ((yj - yi) || 1e-12) + xi);
    if (hit) inside = !inside;
  }
  return inside;
}

// ---------------------------------------------------------------- 报告
function tierOf(declared, measured) {
  if (!declared) return 'none';
  return measured ? 'declared+measured' : 'declared only';
}

/**
 * 1) 阻抗报告
 *   targets: [{net, targetOhm, layer?}]
 *   files:   pcb file
 */
function impedanceReport(file, targets) {
  const stack = readStackup(file);
  const g = drc.pcbGeometry(file);
  const rows = [];
  for (const tg of targets || []) {
    const tracks = g.tracks.filter((t) => t.net === tg.net && (tg.layer === undefined || tg.layer === null || t.layer === tg.layer));
    const row = { net: tg.net, targetOhm: tg.targetOhm, layer: tg.layer === undefined ? null : tg.layer };
    if (!tracks.length) {
      // 无铜：按叠层逐层解算所需线宽（声明级估算），并给出每层表
      const per = [];
      for (const [lid, geo] of stack.geo.entries()) {
        const W = geo.mode === 'stripline'
          ? solveStriplineWidth(tg.targetOhm, geo.H, geo.T, geo.Er)
          : solveMicrostripWidth(tg.targetOhm, geo.H, geo.T, geo.Er);
        per.push({
          layerId: lid, mode: geo.mode, widthMil: Math.round(W * 100) / 100,
          H: Math.round(geo.H * 1000) / 1000, Er: Math.round(geo.Er * 100) / 100, T: geo.T
        });
      }
      const refW = Number(tg.declaredWidthMil) > 0 ? Number(tg.declaredWidthMil) : 8;
      per.sort((a, b) => Math.abs(a.widthMil - refW) - Math.abs(b.widthMil - refW));
      const best = per[0] || null;
      row.status = 'no_copper';
      row.tier = 'declared only';
      row.declaredWidthMil = Number(tg.declaredWidthMil) > 0 ? Number(tg.declaredWidthMil) : null;
      row.solvedPerLayer = per;
      row.recommendedWidthMil = best ? best.widthMil : null;
      row.recommendedLayer = best ? best.layerId : null;
      row.geo = best ? { mode: best.mode, H: best.H, Er: best.Er, T: best.T } : null;
      rows.push(row);
      continue;
    }
    // 主导线宽（出现最多的 width）
    const hist = {};
    for (const t of tracks) { const k = String(t.width); hist[k] = (hist[k] || 0) + 1; }
    const width = Number(Object.keys(hist).sort((a, b) => hist[b] - hist[a])[0]);
    const layerId = Number(tracks[0].layer);
    const geo = stack.geo.get(layerId);
    const z0 = geo ? z0AtWidth(geo, width) : null;
    row.status = 'measured';
    row.tier = 'declared+measured';
    row.widthMil = width;
    row.layerUsed = layerId;
    row.z0Actual = z0 === null ? null : Math.round(z0 * 100) / 100;
    row.geo = geo ? { mode: geo.mode, H: Math.round(geo.H * 1000) / 1000, Er: Math.round(geo.Er * 100) / 100, T: geo.T } : null;
    if (z0 !== null) {
      row.deviationPct = Math.round((z0 - tg.targetOhm) / tg.targetOhm * 10000) / 100;
      row.within15Pct = Math.abs(row.deviationPct) <= 15;
    }
    rows.push(row);
  }
  return {
    schema: 'hs-impedance/1', file: String(file), tierNote: '闭式公式近似（IPC-2141），非 2D 场解',
    stackTotalMil: Math.round(stack.total * 1000) / 1000,
    rows
  };
}

/** 2) 差分对报告：长度差 + 最小边沿间距 */
function diffReport(file, pairs) {
  const stack = readStackup(file);
  const g = drc.pcbGeometry(file);
  const rows = [];
  for (const p of pairs || []) {
    const lp = pathLength(g.tracks, p.positive);
    const ln = pathLength(g.tracks, p.negative);
    const row = {
      name: p.name, positive: p.positive, negative: p.negative,
      targetZdiff: p.targetZdiff === undefined ? null : p.targetZdiff,
      gapMil: p.gapMil === undefined ? null : p.gapMil,
      lengthToleranceMil: p.lengthToleranceMil === undefined ? null : p.lengthToleranceMil
    };
    if (!lp.segments && !ln.segments) {
      row.status = 'no_copper';
      row.tier = 'declared only';
      if (p.targetZdiff && p.gapMil) {
        // 按叠层逐层反解线宽（声明级估算）
        const per = [];
        for (const [lid, geo] of stack.geo.entries()) {
          const sol = solveDiffPair({ mode: geo.mode, H: geo.H, Er: geo.Er, T: geo.T, gap: p.gapMil, targetZdiff: p.targetZdiff });
          if (sol) per.push({ layerId: lid, mode: sol.mode, widthMil: sol.width, gapMil: sol.gap, z0Single: sol.z0Single, zdiff: sol.zdiff });
        }
        const refW = Number(p.declaredWidthMil) > 0 ? Number(p.declaredWidthMil) : 8;
        per.sort((a, b) => Math.abs(a.widthMil - refW) - Math.abs(b.widthMil - refW));
        row.declaredWidthMil = Number(p.declaredWidthMil) > 0 ? Number(p.declaredWidthMil) : null;
        row.solvedPerLayer = per;
        row.solved = per[0] || null;
      }
      rows.push(row);
      continue;
    }
    row.status = 'measured';
    row.tier = 'declared+measured';
    row.lengthPositiveMil = Math.round(lp.length * 100) / 100;
    row.lengthNegativeMil = Math.round(ln.length * 100) / 100;
    row.lengthDeltaMil = Math.round(Math.abs(lp.length - ln.length) * 100) / 100;
    // 最小边沿间距：同层不同网的平行段
    let minGap = null;
    for (const a of g.tracks) {
      if (a.net !== p.positive) continue;
      for (const b of g.tracks) {
        if (b.net !== p.negative || b.layer !== a.layer) continue;
        const pg = parallelGap(a, b);
        if (pg && (minGap === null || pg.edgeGap < minGap)) minGap = pg.edgeGap;
      }
    }
    row.minEdgeGapMil = minGap === null ? null : Math.round(minGap * 100) / 100;
    if (row.lengthToleranceMil !== null) {
      row.lengthOk = row.lengthDeltaMil <= row.lengthToleranceMil;
    }
    rows.push(row);
  }
  return { schema: 'hs-diffpair/1', file: String(file), rows };
}

/** 3) 等长组报告 */
function lengthReport(file, groups, opts) {
  const o = opts || {};
  const viaLen = Number(o.viaLengthMil) || 0;
  const g = drc.pcbGeometry(file);
  const rows = [];
  for (const grp of groups || []) {
    const members = [];
    let min = Infinity; let max = -Infinity; let anyCopper = false;
    for (const net of grp.nets || []) {
      const pl = pathLength(g.tracks, net);
      const vias = g.vias.filter((v) => v.net === net).length;
      const total = pl.length + vias * viaLen;
      if (pl.segments) anyCopper = true;
      if (total < min) min = total;
      if (total > max) max = total;
      members.push({ net, lengthMil: Math.round(total * 100) / 100, segments: pl.segments, vias });
    }
    const spread = anyCopper ? Math.round((max - min) * 100) / 100 : null;
    rows.push({
      name: grp.name,
      toleranceMil: grp.toleranceMil === undefined ? null : grp.toleranceMil,
      viaLengthAssumedMil: viaLen,
      status: anyCopper ? 'measured' : 'no_copper',
      tier: anyCopper ? 'declared+measured' : 'declared only',
      spreadMil: spread,
      withinTolerance: anyCopper && grp.toleranceMil !== null && grp.toleranceMil !== undefined
        ? spread <= grp.toleranceMil : null,
      members
    });
  }
  return { schema: 'hs-length/1', file: String(file), rows };
}

/** 4) 参考平面覆盖报告 */
function referencePlaneReport(file, planes, opts) {
  const o = opts || {};
  const nets = o.nets || null; // 只检查这些信号网；null → 所有走线
  const g = drc.pcbGeometry(file);
  const polys = drc.pcbCopperPolygons(file).polygons;
  const stack = readStackup(file);
  const order = stack.copper.map((c) => c.layerId);
  const rows = [];
  for (const pl of planes || []) {
    const layer = pl.layer === undefined ? null : pl.layer;
    const mine = polys.filter((p) => String(p.net) === String(pl.net) && (layer === null || Number(p.layer) === Number(layer)));
    // 参考层上下相邻的信号层
    const idx = order.indexOf(Number(layer));
    const adjacent = new Set();
    if (idx > 0) adjacent.add(order[idx - 1]);
    if (idx >= 0 && idx < order.length - 1) adjacent.add(order[idx + 1]);
    const tracks = g.tracks.filter((t) => adjacent.has(Number(t.layer)) && (!nets || nets.indexOf(t.net) >= 0));
    let samples = 0; let covered = 0; let gaps = 0;
    for (const t of tracks) {
      const len = segLen(t);
      const n = Math.max(2, Math.ceil(len / 20));
      let prevInside = null;
      for (let i = 0; i <= n; i += 1) {
        const x = t.x1 + (t.x2 - t.x1) * i / n;
        const y = t.y1 + (t.y2 - t.y1) * i / n;
        let inside = false;
        for (const poly of mine) { if (pointInPoly({ x, y }, poly.points)) { inside = true; break; } }
        samples += 1;
        if (inside) covered += 1;
        if (prevInside === true && !inside) gaps += 1;
        prevInside = inside;
      }
    }
    rows.push({
      net: pl.net, layer: layer,
      polygonCount: mine.length,
      tracksChecked: tracks.length,
      samples, covered,
      coverage: samples ? Math.round(covered / samples * 10000) / 100 : null,
      gaps,
      status: mine.length === 0 ? 'no_copper' : 'measured',
      tier: mine.length === 0 ? 'declared only' : 'declared+measured',
      adjacentSignalLayers: Array.from(adjacent)
    });
  }
  return { schema: 'hs-referenceplane/1', file: String(file), rows };
}

/** 5) 串扰报告（纯几何） */
function crosstalkReport(file, opts) {
  const o = opts || {};
  const kH = Number(o.clearanceH) || 3;
  const minOverlap = Number(o.minOverlapMil) || 50;
  const stack = readStackup(file);
  const g = drc.pcbGeometry(file);
  const byLayer = new Map();
  for (const t of g.tracks) {
    if (!t.net) continue;
    const k = Number(t.layer);
    if (!byLayer.has(k)) byLayer.set(k, []);
    byLayer.get(k).push(t);
  }
  const pairs = [];
  for (const [layer, tracks] of byLayer.entries()) {
    const geo = stack.geo.get(layer);
    const thr = geo ? kH * geo.H : null;
    for (let i = 0; i < tracks.length; i += 1) {
      for (let j = i + 1; j < tracks.length; j += 1) {
        const a = tracks[i]; const b = tracks[j];
        if (a.net === b.net) continue;
        const pg = parallelGap(a, b);
        if (!pg) continue;
        if (pg.overlap < minOverlap) continue;
        if (thr === null) continue;
        if (pg.edgeGap < thr) {
          pairs.push({
            layer, netA: a.net, netB: b.net,
            edgeGapMil: Math.round(pg.edgeGap * 100) / 100,
            thresholdMil: Math.round(thr * 100) / 100,
            overlapMil: Math.round(pg.overlap * 100) / 100
          });
        }
      }
    }
  }
  pairs.sort((p, q) => p.edgeGapMil - q.edgeGapMil);
  return {
    schema: 'hs-crosstalk/1', file: String(file),
    rule: 'edge gap < ' + kH + '×H 且平行重叠 ≥ ' + minOverlap + ' mil',
    status: g.tracks.length ? 'measured' : 'no_copper',
    tier: g.tracks.length ? 'measured' : 'no_copper',
    pairCount: pairs.length, pairs: pairs.slice(0, 50)
  };
}

module.exports = {
  microstripZ0, striplineZ0, diffZdiff,
  solveMicrostripWidth, solveStriplineWidth, solveDiffPair,
  readStackup, z0AtWidth,
  pathLength, parallelGap, pointInPoly,
  impedanceReport, diffReport, lengthReport, referencePlaneReport, crosstalkReport
};
