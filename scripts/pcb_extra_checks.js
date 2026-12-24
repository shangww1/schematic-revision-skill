#!/usr/bin/env node
'use strict';
/**
 * pcb_extra_checks.js — 阶段 3 附加几何检查（离线只读，warn-only，不参与 P6 门）。
 *
 * 六类（阈值取 rules/board-profile.hs_bga.json 的 extra_checks 块）：
 *   short_stubs      碎线：走线长度 < stub_max_len_mil 且至少一端悬空
 *   long_diagonals   长斜线：与 0/45/90/135 夹角偏差 > angle_tolerance_deg 且长度 >= diagonal_min_len_mil
 *   t_junctions      T 分叉：走线端点落在另一条同层走线内部，或 >=3 条走线端点汇聚于同一点
 *   body_crossings   穿器件：<= body_max_pads 脚器件、同层、异网走线穿入其焊盘包围盒内部（有长度）
 *   via_in_pad       盘中孔：过孔中心落在焊盘内（含同网，按"需要塞孔"口径一律列出）
 *   edge_clearance   板边距：走线/过孔到板框最小净距 < edge_clearance_mil
 *
 * 用法：
 *   node scripts/pcb_extra_checks.js --pcb <file.epcb2|file.epcb2.gz>
 *        [--profile rules/board-profile.hs_bga.json] [--out evidence/hs_bga/pcb/extra_checks.json]
 *
 * 输出 schema：pcb-extra-checks/1（tier=warn-only, participationInP6Gate=false）。
 * 只读：不改 .epcb2；.gz 先解压到系统临时目录，解析后删除。
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const crypto = require('crypto');
const os = require('os');
const drc = require('./lib/drc');

const SCHEMA = 'pcb-extra-checks/1';
const MAX_FINDINGS = 50;
const DEFAULTS = {
  stub_max_len_mil: 2.0,
  diagonal_min_len_mil: 10.0,
  angle_tolerance_deg: 0.5,
  t_junction_tol_mil: 0.5,
  body_max_pads: 4,
  via_in_pad_margin_mil: 0.0,
  edge_clearance_mil: 10.0,
};

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] !== undefined ? process.argv[i + 1] : dflt;
}

function toPosix(p) {
  return String(p).replace(/\\/g, '/');
}

function relToCwd(p) {
  const abs = path.resolve(String(p));
  const rel = path.relative(process.cwd(), abs);
  return toPosix(rel && !rel.startsWith('..') ? rel : path.basename(abs));
}

function round2(v) {
  return Math.round(Number(v) * 100) / 100;
}

function pointSegDist(px, py, s) {
  const dx = s.x2 - s.x1;
  const dy = s.y2 - s.y1;
  const l2 = dx * dx + dy * dy || 1;
  let u = ((px - s.x1) * dx + (py - s.y1) * dy) / l2;
  u = Math.max(0, Math.min(1, u));
  return Math.hypot(px - (s.x1 + u * dx), py - (s.y1 + u * dy));
}

/** 线段穿入矩形内部的长度（mil）；Liang–Barsky 裁剪。 */
function segRectInteriorLen(a, b, r) {
  const x1 = Math.min(r.x1, r.x2);
  const x2 = Math.max(r.x1, r.x2);
  const y1 = Math.min(r.y1, r.y2);
  const y2 = Math.max(r.y1, r.y2);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  let t0 = 0;
  let t1 = 1;
  for (const [p, q] of [[-dx, a.x - x1], [dx, x2 - a.x], [-dy, a.y - y1], [dy, y2 - a.y]]) {
    if (Math.abs(p) < 1e-9) {
      if (q < 0) return 0;
    } else {
      const t = q / p;
      if (p < 0) {
        if (t > t1) return 0;
        if (t > t0) t0 = t;
      } else {
        if (t < t0) return 0;
        if (t < t1) t1 = t;
      }
    }
  }
  if (t1 <= t0) return 0;
  return (t1 - t0) * Math.hypot(dx, dy);
}

function padRect(p) {
  return { x1: p.x - p.w / 2, y1: p.y - p.h / 2, x2: p.x + p.w / 2, y2: p.y + p.h / 2 };
}

function analyzeGeometry(geo, thresholds) {
  const th = Object.assign({}, DEFAULTS, thresholds || {});
  const tracks = geo.tracks || [];
  const pads = geo.pads || [];
  const vias = geo.vias || [];
  const outline = geo.outline || null;

  function endpointConnected(t, x, y) {
    const tol = 0.5;
    for (const p of pads) {
      if (p.layer !== t.layer && p.layer !== 12) continue;
      if (Math.abs(x - p.x) <= p.w / 2 + tol && Math.abs(y - p.y) <= p.h / 2 + tol) return true;
    }
    for (const v of vias) {
      if (Math.hypot(v.x - x, v.y - y) <= (v.width || 0) / 2 + tol) return true;
    }
    for (const o of tracks) {
      if (o === t || o.layer !== t.layer) continue;
      if (pointSegDist(x, y, o) <= tol + (o.width || 0) / 2) return true;
    }
    return false;
  }

  // 1) 碎线：长度 < 阈值且至少一端悬空
  const shortStubs = [];
  for (const t of tracks) {
    const len = Math.hypot(t.x2 - t.x1, t.y2 - t.y1);
    if (len >= th.stub_max_len_mil) continue;
    const c1 = endpointConnected(t, t.x1, t.y1);
    const c2 = endpointConnected(t, t.x2, t.y2);
    if (!c1 || !c2) {
      shortStubs.push({
        net: t.net, layer: t.layer, lengthMil: round2(len),
        x: round2(t.x1), y: round2(t.y1), endpointConnected: { a: c1, b: c2 },
      });
    }
  }

  // 2) 长斜线：角度偏离 45° 整数倍超过容差，且长度达到阈值
  const longDiagonals = [];
  for (const t of tracks) {
    const dx = t.x2 - t.x1;
    const dy = t.y2 - t.y1;
    const len = Math.hypot(dx, dy);
    if (len < th.diagonal_min_len_mil || len <= 0) continue;
    let ang = Math.abs(Math.atan2(dy, dx) * 180 / Math.PI); // [0,180]
    const off = Math.abs(ang - 45 * Math.round(ang / 45));
    if (off > th.angle_tolerance_deg) {
      longDiagonals.push({
        net: t.net, layer: t.layer, lengthMil: round2(len),
        angleDeg: round2(ang), deviationDeg: round2(off),
        x: round2(t.x1), y: round2(t.y1),
      });
    }
  }

  // 3) T 分叉：端点落在另一同层走线内部，或 >=3 个走线端点汇聚于同一点
  const tJunctions = [];
  const seenJ = [];
  function addJunction(x, y, layer, kind, extra) {
    const tol = th.t_junction_tol_mil;
    for (const s of seenJ) {
      if (s.layer === layer && Math.hypot(s.x - x, s.y - y) <= tol) return;
    }
    seenJ.push({ x, y, layer });
    tJunctions.push(Object.assign({ x: round2(x), y: round2(y), layer, kind }, extra || {}));
  }
  for (const t of tracks) {
    for (const [x, y] of [[t.x1, t.y1], [t.x2, t.y2]]) {
      for (const o of tracks) {
        if (o === t || o.layer !== t.layer) continue;
        const dx = o.x2 - o.x1;
        const dy = o.y2 - o.y1;
        const l2 = dx * dx + dy * dy || 1;
        const u = ((x - o.x1) * dx + (y - o.y1) * dy) / l2;
        if (u > 0.01 && u < 0.99 && pointSegDist(x, y, o) <= th.t_junction_tol_mil) {
          addJunction(x, y, t.layer, 'endpoint-on-track', { net: t.net, hostNet: o.net });
        }
      }
    }
  }
  // 端点聚类（同层）
  const clusters = [];
  for (const t of tracks) {
    for (const [x, y] of [[t.x1, t.y1], [t.x2, t.y2]]) {
      let c = null;
      for (const k of clusters) {
        if (k.layer === t.layer && Math.hypot(k.x - x, k.y - y) <= th.t_junction_tol_mil) { c = k; break; }
      }
      if (!c) { c = { x, y, layer: t.layer, deg: 0 }; clusters.push(c); }
      c.deg += 1;
    }
  }
  for (const c of clusters) {
    if (c.deg >= 3) addJunction(c.x, c.y, c.layer, 'branch', { degree: c.deg });
  }

  // 4) 穿器件：<= body_max_pads 脚器件、同层、异网走线穿入其焊盘包围盒内部
  const byRef = {};
  for (const p of pads) (byRef[p.ref] = byRef[p.ref] || []).push(p);
  const bodyCrossings = [];
  for (const ref of Object.keys(byRef)) {
    const ps = byRef[ref];
    if (ps.length > th.body_max_pads) continue;
    const layers = new Set();
    const nets = new Set();
    for (const p of ps) {
      if (p.net) nets.add(p.net);
      if (p.layer === 12) { layers.add(1); layers.add(2); } else layers.add(p.layer);
    }
    const box = {
      x1: Math.min(...ps.map((p) => p.x - p.w / 2)),
      y1: Math.min(...ps.map((p) => p.y - p.h / 2)),
      x2: Math.max(...ps.map((p) => p.x + p.w / 2)),
      y2: Math.max(...ps.map((p) => p.y + p.h / 2)),
    };
    for (const t of tracks) {
      if (!layers.has(t.layer)) continue;
      if (nets.has(t.net)) continue;
      const inside = segRectInteriorLen({ x: t.x1, y: t.y1 }, { x: t.x2, y: t.y2 }, box);
      if (inside > 0.5) {
        bodyCrossings.push({
          ref, layer: t.layer, net: t.net, trackLenMil: round2(Math.hypot(t.x2 - t.x1, t.y2 - t.y1)),
          insideMil: round2(inside), componentNets: Array.from(nets).sort(),
        });
      }
    }
  }

  // 5) 盘中孔：过孔中心落在焊盘内
  const viaInPad = [];
  for (const v of vias) {
    for (const p of pads) {
      const m = Number(th.via_in_pad_margin_mil) || 0;
      if (Math.abs(v.x - p.x) <= p.w / 2 + m && Math.abs(v.y - p.y) <= p.h / 2 + m) {
        viaInPad.push({
          viaNet: v.net, padRef: p.ref, padNum: p.num, padNet: p.net,
          sameNet: v.net === p.net, x: round2(v.x), y: round2(v.y),
        });
      }
    }
  }

  // 6) 板边距：走线/过孔到板框净距
  const edgeClearance = [];
  if (outline) {
    const o = outline;
    for (const t of tracks) {
      const m = Math.min(
        t.x1 - o.x1, o.x2 - t.x1, t.y1 - o.y1, o.y2 - t.y1,
        t.x2 - o.x1, o.x2 - t.x2, t.y2 - o.y1, o.y2 - t.y2
      ) - (t.width || 0) / 2;
      if (m < th.edge_clearance_mil) {
        edgeClearance.push({ kind: 'track', net: t.net, layer: t.layer, marginMil: round2(m) });
      }
    }
    for (const v of vias) {
      const m = Math.min(v.x - o.x1, o.x2 - v.x, v.y - o.y1, o.y2 - v.y) - (v.width || 0) / 2;
      if (m < th.edge_clearance_mil) {
        edgeClearance.push({ kind: 'via', net: v.net, marginMil: round2(m) });
      }
    }
  }

  const raw = {
    short_stubs: shortStubs,
    long_diagonals: longDiagonals,
    t_junctions: tJunctions,
    body_crossings: bodyCrossings,
    via_in_pad: viaInPad,
    edge_clearance: edgeClearance,
  };
  const categories = {};
  const counts = {};
  for (const k of Object.keys(raw)) {
    counts[k] = raw[k].length;
    categories[k] = {
      count: raw[k].length,
      level: 'warn',
      truncated: raw[k].length > MAX_FINDINGS,
      findings: raw[k].slice(0, MAX_FINDINGS),
    };
  }
  const knownCleanCategories = Object.keys(counts).filter((k) => counts[k] === 0).sort();
  return {
    categories, counts, knownCleanCategories,
    thresholds: th,
    geometry: {
      pads: pads.length, tracks: tracks.length, vias: vias.length,
      pours: (geo.pours || []).length, outline: outline || null,
    },
  };
}

function readPcb(pcbPath) {
  const raw = fs.readFileSync(pcbPath);
  if (!/\.gz$/i.test(pcbPath)) {
    return { buf: raw, tmpPath: null };
  }
  const buf = zlib.gunzipSync(raw);
  const tmpPath = path.join(os.tmpdir(), 'pcb_extra_' + process.pid + '_' + Date.now() + '.epcb2');
  fs.writeFileSync(tmpPath, buf);
  return { buf, tmpPath };
}

function main() {
  const pcbPath = arg('pcb', '');
  const profilePath = arg('profile', 'rules/board-profile.hs_bga.json');
  const outPath = arg('out', '');
  if (!pcbPath) {
    console.error('usage: node scripts/pcb_extra_checks.js --pcb <file.epcb2|.epcb2.gz> [--profile <json>] [--out <json>]');
    process.exit(2);
  }
  let thresholds = Object.assign({}, DEFAULTS);
  let profileNote = null;
  if (profilePath && fs.existsSync(profilePath)) {
    const prof = JSON.parse(fs.readFileSync(profilePath, 'utf8'));
    if (prof && prof.extra_checks) thresholds = Object.assign(thresholds, prof.extra_checks);
    else profileNote = 'profile has no extra_checks block; using defaults';
  } else {
    profileNote = 'profile not found; using defaults';
  }

  const { buf, tmpPath } = readPcb(pcbPath);
  let geo;
  try {
    geo = drc.pcbGeometry(tmpPath || pcbPath);
  } finally {
    if (tmpPath) { try { fs.unlinkSync(tmpPath); } catch (e) { /* ignore */ } }
  }
  const res = analyzeGeometry(geo, thresholds);
  const total = Object.values(res.counts).reduce((a, b) => a + b, 0);
  const out = {
    schema: SCHEMA,
    pcb: relToCwd(pcbPath),
    pcbSha256: crypto.createHash('sha256').update(buf).digest('hex'),
    pcbBytes: buf.length,
    generatedAt: new Date().toISOString(),
    tier: 'warn-only',
    method: 'offline-parse',
    warnOnly: true,
    participationInP6Gate: false,
    profile: profilePath && fs.existsSync(profilePath) ? relToCwd(profilePath) : null,
    profileNote,
    thresholds: res.thresholds,
    geometry: res.geometry,
    categories: res.categories,
    counts: res.counts,
    knownCleanCategories: res.knownCleanCategories,
    totalWarnings: total,
    summary: total === 0
      ? 'no warnings (warn-only; P6 gate unaffected)'
      : total + ' warning(s) (warn-only; P6 gate unaffected)',
  };
  const text = JSON.stringify(out, null, 2) + '\n';
  if (outPath) {
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, text, 'utf8');
    console.log('wrote ' + outPath + ' | counts=' + JSON.stringify(out.counts));
  } else {
    process.stdout.write(text);
  }
}

module.exports = { SCHEMA, DEFAULTS, MAX_FINDINGS, analyzeGeometry, pointSegDist, segRectInteriorLen, padRect };

if (require.main === module) main();
