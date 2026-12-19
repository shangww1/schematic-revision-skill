'use strict';
/**
 * S3-2 BGA 扇出计划（确定性算法，非 LLM；离线只读 + 可选 --inject）。
 *
 * 用法：
 *   node scripts/pcb_bga_fanout_plan.js --pcb <PCB1.epcb2> --ref U4 \
 *        --nets USB_DP,USB_DN,... [--out <plan.json>] [--inject <out.epcb2>]
 *
 * 目标：对 BGA 阵列（球心网格）的球位做逃逸分类并给出确定性 dog-bone 方案：
 *   - 外圈球（depth=0）：可直接在 L1 出线（escape = "direct"，无需过孔）；
 *   - 内圈球（depth>=1）：在相邻 4 个球间隙（pitch/2 对角）选一个满足间距的
 *     过孔站点（escape = "via"），L1 上用短桩（pad 中心 → 过孔中心）连到过孔；
 *   - 站点校验：到所有邻球中心距离 ≥ viaR + ballR + clearance；在板框内（留 edge 余量）；
 *     与已选站点不重叠。
 *
 * --inject：把内圈 key-net 球的短桩 LINE + 过孔 VIA 写成记录追加到 PCB 文档末尾
 *          （新 ticket = 文件最大 ticket + 1 起；id 用 16 位十六进制随机串的同格式）。
 *          记录形状与 scripts/lib/eprj3.js 的 pcbTrackLine / pcbViaLine 一致。
 *
 * 只读保证：不带 --inject 时绝不写任何文件（--out 除外）。
 */
const fs = require('fs');
const crypto = require('crypto');
const drc = require('./lib/drc');
const nodePath = require('path');

// 证据可公开：输出路径一律相对当前目录（仓库根）；不在当前目录下只保留文件名。
// （避免把本机用户目录写进 evidence——cases/test_redact.py 会拦。）
function displayPath(p) {
  const raw = String(p);
  const norm = raw.replace(/\\/g, '/');
  if (!nodePath.isAbsolute(raw)) return norm;
  const cwd = process.cwd().replace(/\\/g, '/').replace(/\/$/, '');
  if (norm.startsWith(cwd + '/')) return norm.slice(cwd.length + 1);
  return nodePath.basename(p);
}

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
}
const pcbPath = arg('pcb');
const ref = arg('ref', 'U4');
const netsArg = arg('nets', '');
const outPath = arg('out', '');
const injectPath = arg('inject', '');
if (!pcbPath) {
  console.error('usage: node scripts/pcb_bga_fanout_plan.js --pcb <PCB.epcb2> --ref U4 --nets a,b [--out x.json] [--inject out.epcb2]');
  process.exit(2);
}
const keyNets = netsArg ? netsArg.split(',').map((s) => s.trim()).filter(Boolean) : [];

const geo = drc.pcbGeometry(pcbPath);
const pads = (geo.pads || []).filter((p) => p.ref === ref);
if (!pads.length) {
  console.error('no pads for ref ' + ref + ' in ' + pcbPath);
  process.exit(3);
}
const via = { diaMil: 20.0, holeMil: 12.0 };   // DRC: viaMin16/viaMax60, minDrill 11.81, ring 4.0
const stubWidthMil = 5.0;                      // > R5 minTrack 3.75；< pitch 允许
const clearanceMil = 3.94;
const edgeMil = 12;
const viaR = via.diaMil / 2;

// ---- grid reconstruction
const round2 = (v) => Math.round(v * 100) / 100;
const xs = Array.from(new Set(pads.map((p) => round2(p.x)))).sort((a, b) => a - b);
const ys = Array.from(new Set(pads.map((p) => round2(p.y)))).sort((a, b) => a - b);
function minStep(arr) {
  let m = Infinity;
  for (let i = 1; i < arr.length; i += 1) m = Math.min(m, arr[i] - arr[i - 1]);
  return Number.isFinite(m) ? m : 0;
}
const pitchX = minStep(xs);
const pitchY = minStep(ys);
const pitch = Math.min(pitchX || Infinity, pitchY || Infinity);
if (!Number.isFinite(pitch) || pitch <= 0) {
  console.error('cannot reconstruct BGA grid for ' + ref);
  process.exit(4);
}
const colIdx = new Map(xs.map((x, i) => [x, i]));
const rowIdx = new Map(ys.map((y, i) => [y, i]));
const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
const board = geo.outline || { x1: 0, y1: 0, x2: 4000, y2: 3000 };

const balls = pads.map((p) => {
  const col = colIdx.get(round2(p.x));
  const row = rowIdx.get(round2(p.y));
  const depth = Math.min(col, xs.length - 1 - col, row, ys.length - 1 - row);
  return {
    num: String(p.num), net: p.net || '', x: round2(p.x), y: round2(p.y),
    row, col, depth, ballR: (Number(p.w) || 15.7) / 2,
    keyNet: keyNets.indexOf(p.net || '') >= 0,
    escape: depth === 0 ? 'direct' : 'none', site: null, clearanceMil: null
  };
});

// ---- dog-bone site search for inner key-net balls
const chosen = [];   // accepted sites
function siteValid(b, sx, sy) {
  const vx = round2(b.x + sx * pitch / 2);
  const vy = round2(b.y + sy * pitch / 2);
  if (vx - edgeMil < board.x1 || vx + edgeMil > board.x2 || vy - edgeMil < board.y1 || vy + edgeMil > board.y2) {
    return { ok: false, why: 'outside board' };
  }
  let minClr = Infinity;
  for (const o of balls) {
    if (o === b) continue;
    const d = Math.hypot(o.x - vx, o.y - vy) - viaR - o.ballR;
    if (d < minClr) minClr = d;
    if (d < clearanceMil) return { ok: false, why: 'ball ' + o.num + ' clr ' + d.toFixed(2) };
  }
  for (const s of chosen) {
    const d = Math.hypot(s.x - vx, s.y - vy) - via.diaMil;
    if (d < clearanceMil) return { ok: false, why: 'via overlap ' + d.toFixed(2) };
  }
  return { ok: true, site: [vx, vy], clearanceMil: Math.round(minClr * 100) / 100 };
}

for (const b of balls) {
  if (!b.keyNet || b.depth === 0) continue;
  const dx = b.x - cx; const dy = b.y - cy;
  const sx0 = dx >= 0 ? 1 : -1; const sy0 = dy >= 0 ? 1 : -1;
  const dirs = [[sx0, sy0], [sx0, -sy0], [-sx0, sy0], [-sx0, -sy0]];
  let placed = false;
  for (const [sx, sy] of dirs) {
    const r = siteValid(b, sx, sy);
    if (r.ok) {
      b.escape = 'via'; b.site = r.site; b.clearanceMil = r.clearanceMil;
      chosen.push({ x: r.site[0], y: r.site[1], num: b.num });
      placed = true;
      break;
    }
  }
  if (!placed) b.escape = 'none';
}

const keyBalls = balls.filter((b) => b.keyNet);
const keyNetsSupported = [];
const keyNetsUnsupported = [];
for (const n of keyNets) {
  const bs = keyBalls.filter((b) => b.net === n);
  if (bs.length && bs.every((b) => b.escape === 'direct' || b.escape === 'via')) keyNetsSupported.push(n);
  else keyNetsUnsupported.push(n);
}

const plan = {
  schema: 'pcb-bga-fanout/1',
  pcb: displayPath(pcbPath),
  ref,
  generatedAt: new Date().toISOString(),
  method: 'deterministic dog-bone plan (grid reconstructed from pad centres; no LLM)',
  grid: { cols: xs.length, rows: ys.length, pitchX: round2(pitchX), pitchY: round2(pitchY) },
  pitchMil: round2(pitch),
  ballDiaMil: round2((balls[0] || {}).ballR * 2 || 0),
  via: { ...via, rule: 'NORMAL through via', viaR },
  stubWidthMil,
  clearanceMil,
  ballCount: balls.length,
  outerBallCount: balls.filter((b) => b.depth === 0).length,
  innerBallCount: balls.filter((b) => b.depth > 0).length,
  keyBallCount: keyBalls.length,
  innerKeyBallCount: keyBalls.filter((b) => b.depth > 0).length,
  escapedCount: keyBalls.filter((b) => b.escape === 'direct' || b.escape === 'via').length,
  keyNetsSupported,
  keyNetsUnsupported,
  ok: keyNetsUnsupported.length === 0,
  balls: balls.filter((b) => b.keyNet),
  summary: {
    ballCount: balls.length,
    outerBalls: balls.filter((b) => b.depth === 0).length,
    innerBalls: balls.filter((b) => b.depth > 0).length,
    keyBalls: keyBalls.length,
    keyInnerBalls: keyBalls.filter((b) => b.depth > 0).length,
    escaped: keyBalls.filter((b) => b.escape === 'direct' || b.escape === 'via').length,
    viasNeeded: keyBalls.filter((b) => b.escape === 'via').length,
  },
  tier: 'offline-geometry',
};

// ---- optional injection of stub LINE + VIA records
if (injectPath) {
  const raw = fs.readFileSync(pcbPath, 'utf8');
  const lines = raw.split(/\r?\n/).filter((l) => l.length > 0);
  let maxTicket = 0;
  for (const line of lines) {
    const i = line.indexOf('||');
    try {
      const h = JSON.parse(i >= 0 ? line.slice(0, i) : line);
      if (typeof h.ticket === 'number' && h.ticket > maxTicket) maxTicket = h.ticket;
    } catch (e) { /* ignore */ }
  }
  // LINE tickets live in their own sequence; use a safe high base derived from max seen ticket
  let ticket = maxTicket + 1;
  const newLines = [];
  let injectedVias = 0; let injectedStubs = 0;
  const rid = () => crypto.randomBytes(8).toString('hex');
  for (const b of keyBalls) {
    if (b.escape !== 'via' || !b.site) continue;
    const stub = {
      partitionId: '', groupId: 0, netName: b.net, layerId: 1,
      startX: b.x, startY: b.y, endX: b.site[0], endY: b.site[1],
      width: stubWidthMil, locked: false, zIndex: -1
    };
    newLines.push(JSON.stringify({ type: 'LINE', ticket: ticket++, id: rid() }) + '||' + JSON.stringify(stub) + '|');
    const v = {
      partitionId: '', groupId: 0, netName: b.net, ruleName: 'viaSize',
      centerX: b.site[0], centerY: b.site[1], holeDiameter: via.holeMil, viaDiameter: via.diaMil,
      viaType: 'NORMAL', topSolderExpansion: null, bottomSolderExpansion: null,
      unusedInnerLayers: [], locked: false, zIndex: -1
    };
    newLines.push(JSON.stringify({ type: 'VIA', ticket: ticket++, id: rid() }) + '||' + JSON.stringify(v) + '|');
    injectedStubs += 1; injectedVias += 1;
  }
  const outText = lines.join('\n') + '\n' + (newLines.length ? newLines.join('\n') + '\n' : '');
  fs.writeFileSync(injectPath, outText, 'utf8');
  plan.inject = { path: injectPath.replace(/\\/g, '/'), stubs: injectedStubs, vias: injectedVias,
    ticketBase: maxTicket + 1 };
}

const text = JSON.stringify(plan, null, 2) + '\n';
if (outPath) fs.writeFileSync(outPath, text, 'utf8');
process.stdout.write(text);
