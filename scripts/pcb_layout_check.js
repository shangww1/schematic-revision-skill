#!/usr/bin/env node
'use strict';
/**
 * pcb_layout_check.js — PCB 布局量化检查（离线只读）。
 *
 * 用法：node scripts/pcb_layout_check.js --pcb <PCB1.epcb2> [--rules rules/pcb-rules.hs_bga.json]
 * 输出 JSON：器件 bbox 重叠、焊盘到板框边距、关键器件到 U4 的距离、去耦距离（R3 口径）、
 * 各模块组中心到 U4 的距离、占板面积比、去耦环分布。
 */
const fs = require('fs');
const drc = require('./lib/drc');
const review = require('./lib/pcb_review');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] && !String(process.argv[i + 1]).startsWith('--') ? process.argv[i + 1] : dflt;
}
const pcb = arg('pcb');
const rulesPath = arg('rules', 'rules/pcb-rules.hs_bga.json');
if (!pcb) { console.error('usage: node scripts/pcb_layout_check.js --pcb <file> [--rules <json>]'); process.exit(2); }

const geo = drc.pcbGeometry(pcb);
const byRef = {};
for (const p of geo.pads) (byRef[p.ref] = byRef[p.ref] || []).push(p);
const refs = Object.keys(byRef);

function bboxOf(ps) {
  return {
    x1: Math.min(...ps.map((p) => p.x - p.w / 2)), y1: Math.min(...ps.map((p) => p.y - p.h / 2)),
    x2: Math.max(...ps.map((p) => p.x + p.w / 2)), y2: Math.max(...ps.map((p) => p.y + p.h / 2))
  };
}
const bboxes = {};
for (const r of refs) bboxes[r] = bboxOf(byRef[r]);

// 1) component bbox overlaps
const overlaps = [];
for (let i = 0; i < refs.length; i += 1) {
  for (let j = i + 1; j < refs.length; j += 1) {
    const a = refs[i]; const b = refs[j];
    const A = bboxes[a]; const B = bboxes[b];
    if (A.x1 < B.x2 && B.x1 < A.x2 && A.y1 < B.y2 && B.y1 < A.y2) overlaps.push([a, b]);
  }
}

// 2) pad -> board outline margins
const o = geo.outline || { x1: 0, y1: 0, x2: 0, y2: 0 };
let minMargin = Infinity; let minRef = null;
for (const p of geo.pads) {
  const m = Math.min(p.x - p.w / 2 - o.x1, o.x2 - (p.x + p.w / 2), p.y - p.h / 2 - o.y1, o.y2 - (p.y + p.h / 2));
  if (m < minMargin) { minMargin = m; minRef = `${p.ref}.${p.num}`; }
}
const outside = geo.pads.filter((p) => p.x - p.w / 2 < o.x1 || p.x + p.w / 2 > o.x2 || p.y - p.h / 2 < o.y1 || p.y + p.h / 2 > o.y2).length;

// 3) U4 anchor
const u4 = byRef.U4 || [];
const ux = u4.reduce((s, p) => s + p.x, 0) / Math.max(1, u4.length);
const uy = u4.reduce((s, p) => s + p.y, 0) / Math.max(1, u4.length);
const u4box = bboxes.U4;

function nearestDist(ref, targetRef) {
  const A = byRef[ref] || []; const B = byRef[targetRef] || [];
  let best = Infinity;
  for (const a of A) for (const b of B) {
    const d = Math.hypot(a.x - b.x, a.y - b.y);
    if (d < best) best = d;
  }
  return best;
}
function pinMatchDist(ref, targetRef, net) {
  const A = (byRef[ref] || []).filter((p) => p.net === net);
  const B = (byRef[targetRef] || []).filter((p) => p.net === net);
  let best = Infinity;
  for (const a of A) for (const b of B) {
    const d = Math.hypot(a.x - b.x, a.y - b.y);
    if (d < best) best = d;
  }
  return best;
}
function centerOf(ref) {
  const ps = byRef[ref] || [];
  return [ps.reduce((s, p) => s + p.x, 0) / ps.length, ps.reduce((s, p) => s + p.y, 0) / ps.length];
}

const FOCUS = ['Y1', 'Y2', 'R3', 'R4', 'U5', 'U7', 'U8', 'J3', 'U6', 'R12', 'C28', 'C29', 'R1', 'C30', 'C31'];
const focus = {};
for (const r of FOCUS) {
  if (!byRef[r]) continue;
  const c = centerOf(r);
  focus[r] = { center: [Math.round(c[0]), Math.round(c[1])], nearestPadToU4: Math.round(nearestDist(r, 'U4')) };
}
// 关键网络同网焊盘距离（串阻/晶振/去耦与 U4 同网球）
const netDist = {};
for (const [ref, net] of [['R3', 'USB_DP'], ['R4', 'USB_DN'], ['Y1', 'OSC_IN'], ['Y2', 'RTC_XI'],
  ['C6', '3V3'], ['C26', '1V2'], ['C24', '1V8'], ['C32', '3V3']]) {
  if (byRef[ref] && byRef.U4) netDist[`${ref}@${net}`] = Math.round(pinMatchDist(ref, 'U4', net));
}

// 4) R3 decoupling distances (same as pcw_review ruleR3)
let r3 = null;
try {
  const rules = JSON.parse(fs.readFileSync(rulesPath, 'utf8'));
  const cfg = rules.rules && rules.rules.R3;
  if (cfg && cfg.enabled !== false) {
    const pairs = cfg.pairs || [];
    const maxD = Number(cfg.max_distance_mil);
    const violations = []; const dists = [];
    for (const pr of pairs) {
      const cp = byRef[pr.cap] || []; const tp = byRef[pr.target] || [];
      if (!cp.length || !tp.length) continue;
      const c = pr.net ? cp.filter((p) => p.net === pr.net) : cp.filter((p) => !/^(GND|AGND)$/.test(p.net || ''));
      const t = pr.net ? tp.filter((p) => p.net === pr.net) : tp;
      if (!c.length || !t.length) continue;
      let best = Infinity;
      for (const a of c) for (const b of t) best = Math.min(best, Math.hypot(a.x - b.x, a.y - b.y));
      dists.push(Math.round(best * 10) / 10);
      if (best > maxD) violations.push({ cap: pr.cap, net: pr.net || '', distance_mil: Math.round(best * 10) / 10, max_distance_mil: maxD });
    }
    r3 = { checked: dists.length, violations: violations.length, min: Math.min(...dists), max: Math.max(...dists),
      median: dists.slice().sort((a, b) => a - b)[Math.floor(dists.length / 2)], pairsOver200: violations };
  }
} catch (e) {
  r3 = { error: String(e).slice(0, 200) };
}

// 5) board utilisation
let compArea = 0;
for (const r of refs) { const b = bboxes[r]; compArea += (b.x2 - b.x1) * (b.y2 - b.y1); }
const boardArea = (o.x2 - o.x1) * (o.y2 - o.y1);

// 6) decap ring spread (unique refs of R3 pairs)
const out = {
  schema: 'pcb-layout-check/1',
  pcb,
  counts: { pads: geo.pads.length, refs: refs.length, tracks: (geo.tracks || []).length, vias: (geo.vias || []).length },
  anchor: { ref: 'U4', center: [ux, uy], bbox: { x1: Math.round(u4box.x1), y1: Math.round(u4box.y1), x2: Math.round(u4box.x2), y2: Math.round(u4box.y2) } },
  overlaps: { count: overlaps.length, pairs: overlaps.slice(0, 20) },
  edges: { minPadMarginMil: Math.round(minMargin * 10) / 10, minAt: minRef, padsOutside: outside,
    outline: { x1: o.x1, y1: o.y1, x2: o.x2, y2: o.y2 } },
  focus,
  netDist,
  decapR3: r3,
  utilisation: { componentBboxArea: Math.round(compArea), boardArea: Math.round(boardArea),
    percent: Math.round((compArea / boardArea) * 1000) / 10 }
};
console.log(JSON.stringify(out, null, 2));
