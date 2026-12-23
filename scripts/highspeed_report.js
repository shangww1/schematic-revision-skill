#!/usr/bin/env node
'use strict';
/**
 * highspeed_report.js — 高速信号完整性五份报告（S2-4）。
 *
 * 用法：
 *   node scripts/highspeed_report.js --pcb <file.epcb2> --design <design.json> --out <dir>
 *   node scripts/highspeed_report.js --selftest
 *
 * 产出（--out 目录）：
 *   impedance_report.json / diff_pair_report.json / length_match.json /
 *   reference_plane.json  / crosstalk.json  + summary.json
 *
 * 设计 JSON 里取声明：nets[*].impedance / diffPair / lengthGroup 以及
 * expect.highspeed.{diffPairs,lengthGroups,referencePlanes}。
 *
 * 每份报告都带 tier：declared only（无铜/无铺铜）/ declared+measured / measured。
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const hs = require('./lib/highspeed');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  if (i < 0) return dflt;
  const v = process.argv[i + 1];
  if (v === undefined || v.startsWith('--')) return true;
  return v;
}

/** 从 design JSON（build_*_demo.js --print-design 输出）抽出高速声明。 */
function modelFromDesign(design) {
  const nets = design.nets || {};
  const eh = (design.expect && design.expect.highspeed) || {};
  const impedance = [];
  const pairsByName = new Map();
  const groupsByName = new Map();

  for (const [net, spec] of Object.entries(nets)) {
    if (!spec || typeof spec !== 'object') continue;
    // NOTE: for a differential-pair member the per-net `impedance` value is the
    // PAIR's differential target (e.g. USB2.0 HS = 90 Ω diff), NOT a single-ended
    // target — it feeds diffPairs[].targetZdiff and is not listed as single-ended.
    if (spec.impedance !== undefined && spec.impedance !== null && !spec.diffPair) {
      impedance.push({ net, targetOhm: Number(spec.impedance), declaredWidthMil: spec.width === undefined ? null : Number(spec.width) });
    }
    if (spec.diffPair) {
      const name = String(spec.diffPair);
      if (!pairsByName.has(name)) pairsByName.set(name, { name, positive: null, negative: null });
      const p = pairsByName.get(name);
      if (spec.diffPositive === true) p.positive = net; else p.negative = net;
      if (spec.gapMil !== undefined) p.gapMil = Number(spec.gapMil);
      if (spec.lengthToleranceMil !== undefined) p.lengthToleranceMil = Number(spec.lengthToleranceMil);
      if (spec.impedance !== undefined && spec.impedance !== null) p.targetZdiff = Number(spec.impedance);
      if (spec.width !== undefined) p.declaredWidthMil = Number(spec.width);
    }
    if (spec.lengthGroup) {
      const name = String(spec.lengthGroup);
      if (!groupsByName.has(name)) groupsByName.set(name, { name, nets: [], toleranceMil: null });
      const g = groupsByName.get(name);
      if (!g.nets.includes(net)) g.nets.push(net);
      if (spec.lengthToleranceMil !== undefined) g.toleranceMil = Number(spec.lengthToleranceMil);
    }
  }
  for (const p of eh.diffPairs || []) {
    const name = String(p.name);
    if (!pairsByName.has(name)) pairsByName.set(name, { name });
    const cur = pairsByName.get(name);
    if (p.positive) cur.positive = p.positive;
    if (p.negative) cur.negative = p.negative;
    if (p.gapMil !== undefined) cur.gapMil = p.gapMil;
    if (p.lengthToleranceMil !== undefined) cur.lengthToleranceMil = p.lengthToleranceMil;
    if (p.targetImpedance !== undefined) cur.targetZdiff = p.targetImpedance;
  }
  for (const g of eh.lengthGroups || []) {
    const name = String(g.name);
    if (!groupsByName.has(name)) groupsByName.set(name, { name, nets: [], toleranceMil: null });
    const cur = groupsByName.get(name);
    for (const n of g.nets || []) if (!cur.nets.includes(n)) cur.nets.push(n);
    if (g.toleranceMil !== undefined) cur.toleranceMil = g.toleranceMil;
  }
  const diffPairs = [];
  for (const p of pairsByName.values()) {
    diffPairs.push({
      name: p.name, positive: p.positive, negative: p.negative,
      targetZdiff: p.targetZdiff === undefined ? null : p.targetZdiff,
      gapMil: p.gapMil === undefined ? null : p.gapMil,
      lengthToleranceMil: p.lengthToleranceMil === undefined ? null : p.lengthToleranceMil,
      declaredWidthMil: p.declaredWidthMil === undefined ? null : p.declaredWidthMil
    });
  }
  const referencePlanes = (eh.referencePlanes || []).map((rp) => ({ net: rp.net, layer: rp.layer === undefined ? null : rp.layer }));
  return { impedance, diffPairs, lengthGroups: Array.from(groupsByName.values()), referencePlanes };
}

function runReports(pcbFile, design, outDir) {
  const m = modelFromDesign(design);
  const imp = hs.impedanceReport(pcbFile, m.impedance);
  const diff = hs.diffReport(pcbFile, m.diffPairs);
  const len = hs.lengthReport(pcbFile, m.lengthGroups, { viaLengthMil: 0 });
  const ref = hs.referencePlaneReport(pcbFile, m.referencePlanes, { nets: m.diffPairs.map((p) => p.positive).concat(m.diffPairs.map((p) => p.negative)) });
  const xt = hs.crosstalkReport(pcbFile, { clearanceH: 3, minOverlapMil: 50 });

  if (outDir) {
    fs.mkdirSync(outDir, { recursive: true });
    const w = (name, obj) => fs.writeFileSync(path.join(outDir, name), JSON.stringify(obj, null, 2) + '\n', 'utf8');
    w('impedance_report.json', imp);
    w('diff_pair_report.json', diff);
    w('length_match.json', len);
    w('reference_plane.json', ref);
    w('crosstalk.json', xt);
  }
  const tiers = {
    impedance: imp.rows.map((r) => r.tier),
    diffPair: diff.rows.map((r) => r.tier),
    lengthMatch: len.rows.map((r) => r.tier),
    referencePlane: ref.rows.map((r) => r.tier),
    crosstalk: xt.tier
  };
  const counts = {
    impedance: imp.rows.length, diffPairs: diff.rows.length,
    lengthGroups: len.rows.length, referencePlanes: ref.rows.length,
    crosstalkPairs: xt.pairCount
  };
  // 阶段 2：拆「现在（无铜）可算的」与「必须铺铜后才能实测的」——
  // 同一批声明目标，两列口径不同：measurable 是声明值 + 公式解算表/声明容差/声明层；
  // requires_copper 才是实测阻抗/实测走线长度/铺铜覆盖/真实串扰。
  const scope = {
    measurable: {
      impedance: { count: counts.impedance, basis: 'declared 目标 + solvedPerLayer 公式解算（IPC-2141 闭式近似，非 2D 场解）' },
      diffPairs: { count: counts.diffPairs, basis: 'declared gap/targetZdiff + solved 表' },
      lengthGroups: { count: counts.lengthGroups, basis: 'declared toleranceMil（声明容差，未量实测长度）' },
      referencePlanes: { count: counts.referencePlanes, basis: 'declared net/layer（声明层与网）' }
    },
    requires_copper: {
      impedance: { count: counts.impedance, needs: '实测铜几何（线宽/铜厚/介质）→ 实测 Z0' },
      diffPairs: { count: counts.diffPairs, needs: '实测走线 → 实测差分阻抗' },
      lengthGroups: { count: counts.lengthGroups, needs: '实测走线端点 → 实测等长偏差' },
      referencePlanes: { count: counts.referencePlanes, needs: '实际铺铜 → 覆盖/缺口' },
      crosstalk: { count: counts.crosstalkPairs, needs: '实际相邻走线几何 → 串扰对' }
    },
    declaredOnly: Object.entries(tiers).every(([, v]) => (
      Array.isArray(v) ? v.every((t) => t === 'declared only') : v === 'no_copper'
    )),
    declaredOnlyScope: `${counts.impedance} 阻抗 / ${counts.diffPairs} 差分对 / ${counts.lengthGroups} 等长组 / ${counts.referencePlanes} 参考平面 / ${counts.crosstalkPairs} 串扰对`
  };
  return {
    schema: 'hs-summary/1',
    pcb: String(pcbFile),
    generatedAt: new Date().toISOString(),
    counts,
    tiers,
    scope
  };
}

// ---------------------------------------------------------------- selftest
function selftest() {
  const results = [];
  const ok = (name, cond, detail) => results.push({ name, ok: !!cond, detail: detail === undefined ? null : detail });

  // 1) formulas & inverse solver
  const z = hs.microstripZ0(8, 8, 1.378, 4.3);
  ok('microstrip formula', Math.abs(z - 66.14) < 0.2, { z0: +z.toFixed(2) });
  const W = hs.solveMicrostripWidth(50, 8, 1.378, 4.3);
  ok('microstrip inverse', Math.abs(hs.microstripZ0(W, 8, 1.378, 4.3) - 50) < 0.01, { widthMil: +W.toFixed(3) });
  const Ws = hs.solveStriplineWidth(50, 16, 1.378, 4.3);
  ok('stripline inverse', Math.abs(hs.striplineZ0(Ws, 16, 1.378, 4.3) - 50) < 0.01, { widthMil: +Ws.toFixed(3) });
  const dp = hs.solveDiffPair({ mode: 'microstrip', H: 8, Er: 4.3, T: 1.378, gap: 6, targetZdiff: 90 });
  ok('diff pair inverse', dp && Math.abs(dp.zdiff - 90) < 0.05, dp);

  // 2) geometry helpers
  const pg = hs.parallelGap({ x1: 0, y1: 0, x2: 100, y2: 0, width: 10 }, { x1: 0, y1: 16, x2: 100, y2: 16, width: 10 });
  ok('parallelGap', pg && Math.abs(pg.edgeGap - 6) < 1e-6 && Math.abs(pg.overlap - 100) < 1e-6, pg);
  const poly = [{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 10, y: 10 }, { x: 0, y: 10 }];
  ok('pointInPoly inside', hs.pointInPoly({ x: 5, y: 5 }, poly) === true);
  ok('pointInPoly outside', hs.pointInPoly({ x: 15, y: 5 }, poly) === false);

  // 3) synthetic copper fixture: append tracks to a copy of the hs_bga PCB
  const src = path.join(__dirname, '..', 'examples', 'hs_bga', 'pcb', 'PCB1.epcb2');
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hs-selftest-'));
  const fixture = path.join(tmpDir, 'PCB1.epcb2');
  fs.copyFileSync(src, fixture);
  const rec = (type, ticket, id, body) => JSON.stringify({ type, ticket, id }) + '||' + JSON.stringify(body) + '|';
  const lines = [];
  let t = 900000;
  // USB_DP / USB_DN pair on L1 (microstrip): two 200-mil parallel tracks, 6-mil edge gap
  lines.push(rec('LINE', ++t, 'selftest0000001', { partitionId: '', groupId: 0, netName: 'USB_DP', layerId: 1, startX: 500, startY: 500, endX: 700, endY: 500, width: 10, locked: false, zIndex: -1 }));
  lines.push(rec('LINE', ++t, 'selftest0000002', { partitionId: '', groupId: 0, netName: 'USB_DN', layerId: 1, startX: 500, startY: 516, endX: 700, endY: 516, width: 10, locked: false, zIndex: -1 }));
  // SD_CLK on L3 (inner2, stripline): 300 mil + one via
  lines.push(rec('LINE', ++t, 'selftest0000003', { partitionId: '', groupId: 0, netName: 'SD_CLK', layerId: 16, startX: 800, startY: 500, endX: 1100, endY: 500, width: 5, locked: false, zIndex: -1 }));
  lines.push(rec('VIA', ++t, 'selftest0000004', { partitionId: '', groupId: 0, netName: 'SD_CLK', ruleName: 'viaSize', centerX: 800, centerY: 500, holeDiameter: 12.0078, viaDiameter: 24.0158, viaType: 'NORMAL', topSolderExpansion: null, bottomSolderExpansion: null, unlocked: true, unusedInnerLayers: [], locked: false, zIndex: -1 }));
  // SD_D0 on L3: 260 mil (equal-length group SDIO with SD_CLK)
  lines.push(rec('LINE', ++t, 'selftest0000005', { partitionId: '', groupId: 0, netName: 'SD_D0', layerId: 16, startX: 800, startY: 600, endX: 1060, endY: 600, width: 5, locked: false, zIndex: -1 }));
  // a GND pour on L2 (inner1) covering the USB tracks → reference plane coverage
  const pourBody = { partitionId: '', groupId: 0, netName: 'GND', layerId: 15, width: 0.2, name: 'POUR_GND_SE', order: 0, path: [['R', 400, 560, 400, 200, 0, 0]], pourType: { pourType: 'SOLID', fineness: 8 }, keepIsland: false, locked: false, zIndex: -1 };
  lines.push(rec('POUR', ++t, 'selftest0000006', pourBody));
  fs.appendFileSync(fixture, '\n' + lines.join('\n') + '\n', 'utf8');

  const design = {
    nets: {
      USB_DP: { diffPair: 'USB', diffPositive: true, impedance: 90, lengthGroup: 'USB_HS', lengthToleranceMil: 25 },
      USB_DN: { diffPair: 'USB', diffPositive: false, impedance: 90, lengthGroup: 'USB_HS', lengthToleranceMil: 25 },
      SD_CLK: { impedance: 50, lengthGroup: 'SDIO', lengthToleranceMil: 20 },
      SD_D0: { impedance: 50, lengthGroup: 'SDIO', lengthToleranceMil: 20 }
    },
    expect: { highspeed: { diffPairs: [{ name: 'USB', positive: 'USB_DP', negative: 'USB_DN', targetImpedance: 90, gapMil: 6 }], lengthGroups: [{ name: 'USB_HS', nets: ['USB_DP', 'USB_DN'], toleranceMil: 25 }, { name: 'SDIO', nets: ['SD_CLK', 'SD_D0'], toleranceMil: 20 }], referencePlanes: [{ net: 'GND', layer: 15 }] } }
  };
  const m = modelFromDesign(design);
  const imp = hs.impedanceReport(fixture, m.impedance);
  // NOTE: diff-pair members carry the PAIR's differential target, so the
  // single-ended impedance list holds SD_CLK / SD_D0 (measured on L16, width 5)
  const sdImp = imp.rows.find((r) => r.net === 'SD_CLK');
  ok('impedance measured', sdImp && sdImp.status === 'measured' && sdImp.tier === 'declared+measured' && typeof sdImp.z0Actual === 'number', sdImp);
  const diff = hs.diffReport(fixture, m.diffPairs);
  const usb = diff.rows[0];
  ok('diff pair measured', usb && usb.status === 'measured' && Math.abs(usb.minEdgeGapMil - 6) < 0.5 && Math.abs(usb.lengthDeltaMil) < 0.01, usb);
  const len = hs.lengthReport(fixture, m.lengthGroups, { viaLengthMil: 0 });
  const sdio = len.rows.find((r) => r.name === 'SDIO');
  ok('length group measured', sdio && sdio.status === 'measured' && Math.abs(sdio.spreadMil - 40) < 0.01 && sdio.withinTolerance === false, sdio);
  const ref = hs.referencePlaneReport(fixture, [{ net: 'GND', layer: 15 }], { nets: ['USB_DP', 'USB_DN'] });
  const gnd = ref.rows[0];
  ok('reference plane coverage measured', gnd && gnd.status === 'measured' && gnd.polygonCount === 1 && gnd.tracksChecked === 2, gnd);
  const xt = hs.crosstalkReport(fixture, { clearanceH: 40, minOverlapMil: 50 });
  ok('crosstalk detects close pair', xt.pairCount >= 1 && xt.pairs.some((p) => (p.netA === 'USB_DP' && p.netB === 'USB_DN')), xt.pairs);
  fs.rmSync(tmpDir, { recursive: true, force: true });

  const failed = results.filter((r) => !r.ok);
  process.stdout.write(JSON.stringify({ schema: 'hs-selftest/1', passed: results.length - failed.length, total: results.length, results }, null, 2) + '\n');
  process.exit(failed.length ? 1 : 0);
}

const selftestFlag = process.argv.includes('--selftest');
if (selftestFlag) {
  selftest();
} else {
  const pcb = arg('pcb', '');
  const designPath = arg('design', '');
  const out = arg('out', '');
  if (!pcb || !designPath) {
    console.error('usage: node scripts/highspeed_report.js --pcb <file.epcb2> --design <design.json> [--out <dir>]');
    process.exit(2);
  }
  const design = JSON.parse(fs.readFileSync(designPath, 'utf8'));
  const summary = runReports(pcb, design, out || '');
  if (out) fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(summary, null, 2) + '\n', 'utf8');
  process.stdout.write(JSON.stringify(summary, null, 2) + '\n');
}
