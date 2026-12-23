'use strict';
/**
 * analyze_u2_geometry.js — S1.1 离线几何勘察（纯离线，不调用 EDA 客户端）。
 *
 * 目的：为 S1.3「移动 U2 + 短 stub + 同网名 flag 重连」选出经过避碰扫描的
 * 位移 (dx,dy) 与每个已连脚的 stub 方向/长度。
 *
 * 几何权威来源（不重写引脚坐标）：
 *   - scripts/lib/pins.js  sheetPins(file) → 全页元件引脚热点与出线方向
 *   - scripts/lib/geom.js  segIntersectsRect / rectsOverlap / expand / pointSegDist / segsIntersect
 *   - scripts/lib/checks.js docsOf(file)   → 文档切片
 *   - scripts/lib/parts.js parseSymbolEntry → SYMBOL PART.BBOX（符号体包围盒）
 *
 * 用法：
 *   node scripts/analyze_u2_geometry.js \
 *     [--sheet examples/pen_mb/sch/Schematic1/P1.esch2] \
 *     [--ref U2] [--out evidence/mode_a_reattach/s1_1/analysis.json]
 */
const fs = require('fs');
const path = require('path');
const E = require('./lib/eprj3');
const G = require('./lib/geom');
const P = require('./lib/parts');
const { docsOf } = require('./lib/checks');
const { sheetPins } = require('./lib/pins');

const ROOT = path.resolve(__dirname, '..');

function parseArgs(argv) {
  const a = {
    sheet: path.join(ROOT, 'examples', 'pen_mb', 'sch', 'Schematic1', 'P1.esch2'),
    ref: 'U2',
    out: path.join(ROOT, 'evidence', 'mode_a_reattach', 's1_1', 'analysis.json')
  };
  for (let i = 2; i < argv.length; i += 1) {
    const k = argv[i];
    if (!k || !k.startsWith('--')) continue;
    const key = k.slice(2);
    if (['sheet', 'ref', 'out'].indexOf(key) >= 0 && argv[i + 1]) {
      a[key] = argv[i + 1];
      i += 1;
    }
  }
  return a;
}

/** 旗标体矩形（与 sch-route.js:flagBodyBox(pos,'up') 等价；探针用 type:'Power', rotation:0）。 */
function flagBodyBox(pos) {
  return G.rect(pos.x - 10, pos.y + 5, pos.x + 10, pos.y + 20);
}

/** 解析 LINE + NET ATTR → [{x1,y1,x2,y2,net,lineGroup}] */
function wireSegs(file) {
  const docs = docsOf(file);
  const main = docs[docs.length - 1] || { lines: [] };
  const recs = main.lines.slice(1).map(E.parseRecord).filter(Boolean);
  const netOf = {};
  for (const r of recs) {
    if (r.type === 'ATTR' && r.body && r.body.key === 'NET' && r.body.parentId) {
      netOf[r.body.parentId] = r.body.value;
    }
  }
  const segs = [];
  for (const r of recs) {
    if (r.type === 'LINE' && r.body && r.body.startX !== undefined && r.body.endX !== undefined) {
      const b = r.body;
      segs.push({
        x1: b.startX, y1: b.startY, x2: b.endX, y2: b.endY,
        net: netOf[b.lineGroup] || null,
        lineGroup: b.lineGroup || null
      });
    }
  }
  return segs;
}

/** 元件符号体包围盒 [{ref,rect}]（SYMBOL PART.BBOX 旋转+平移，与 sch_layout_metrics.load_page 一致）。 */
function bodyBoxes(file, comps) {
  const docs = docsOf(file);
  const symbolByUuid = new Map();
  for (const d of docs) {
    if (d.docType !== 'SYMBOL') continue;
    symbolByUuid.set(d.uuid, P.parseSymbolEntry({
      symbolDoc: d.lines.slice(1).map(E.parseRecord).filter(Boolean).map((r) => E.formatRecord(r.head, r.body))
    }));
  }
  const main = docs[docs.length - 1] || { lines: [] };
  const recs = main.lines.slice(1).map(E.parseRecord).filter(Boolean);
  const symOf = {};
  for (const r of recs) {
    if (r.type !== 'COMPONENT') continue;
    const attrs = recs.filter((x) => x.type === 'ATTR' && x.body && x.body.parentId === r.id);
    const des = attrs.find((x) => x.body.key === 'Designator');
    const sym = attrs.find((x) => x.body.key === 'Symbol');
    if (des && sym) symOf[des.body.value] = sym.body.value;
  }
  const out = [];
  for (const c of comps) {
    const sym = symbolByUuid.get(symOf[c.ref]);
    if (!sym || !sym.bbox) continue;
    const bb = sym.bbox;
    const pts = [[bb.x1, bb.y1], [bb.x2, bb.y1], [bb.x2, bb.y2], [bb.x1, bb.y2]]
      .map(([x, y]) => G.rotate(x, y, c.rotation || 0));
    const xs = pts.map((p) => c.x + p.x);
    const ys = pts.map((p) => c.y + p.y);
    out.push({
      ref: c.ref,
      rect: G.rect(Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys))
    });
  }
  return out;
}

/** 引脚热点是否被某条导线的端点命中（容差 0.01）→ 返回该导线网名。 */
function netAtPoint(pt, segs, tol = 0.01) {
  for (const s of segs) {
    for (const e of [{ x: s.x1, y: s.y1 }, { x: s.x2, y: s.y2 }]) {
      if (Math.abs(e.x - pt.x) <= tol && Math.abs(e.y - pt.y) <= tol) return s.net;
    }
  }
  return null;
}

function main() {
  const args = parseArgs(process.argv);
  if (!fs.existsSync(args.sheet)) throw new Error('sheet missing: ' + args.sheet);

  const comps = sheetPins(args.sheet);
  const segs = wireSegs(args.sheet);
  const bodies = bodyBoxes(args.sheet, comps);

  const u2 = comps.find((c) => c.ref === args.ref);
  if (!u2) throw new Error('component not found: ' + args.ref);
  const u2Body = bodies.find((b) => b.ref === args.ref);
  const otherBodies = bodies.filter((b) => b.ref !== args.ref);

  // 全部引脚点（带网名），用于避碰；U2 自身引脚用 its net 单独判断
  const allPins = [];
  for (const c of comps) {
    for (const p of c.pins) {
      allPins.push({ ref: c.ref, num: p.num, x: p.x, y: p.y, dir: p.dir, net: netAtPoint(p, segs) });
    }
  }

  const pins = u2.pins.map((p) => {
    const net = netAtPoint(p, segs);
    return {
      num: p.num, name: p.name, net,
      tip: [p.x, p.y], dir: [p.dir.x, p.dir.y],
      connected: !!net && net !== 'NC'
    };
  });
  const connected = pins.filter((p) => p.connected);
  const nc = pins.filter((p) => !p.connected).map((p) => p.num);
  // 需要重连的是「母本中接了任意导线」的全部引脚，含名为 NC 的网络：
  // pen_mb 的 U2.5/XDA 与 U2.6/XCL 在母本里连到 "NC" 网，计入 77 端，
  // 移动后若不按网名 NC 重连，网表会丢 2 端（77→75）。
  const reattachPins = pins.filter((p) => !!p.net);

  // 候选位移扫描
  const dxs = [-120, -80, -40, 0, 40, 80, 120];
  const dys = [-80, -40, 0, 40, 80];
  const stubLens = [40, 60, 80];
  const candidates = [];
  let chosen = null;
  let bestCost = Infinity;

  for (const dx of dxs) {
    for (const dy of dys) {
      if (dx === 0 && dy === 0) continue;
      const stubs = [];
      let clearCount = 0;
      let totalStub = 0;
      let allClear = true;

      for (const pin of reattachPins) {
        const tip = { x: pin.tip[0] + dx, y: pin.tip[1] + dy };
        const dir = { x: pin.dir[0], y: pin.dir[1] };
        let pick = null;
        for (const len of stubLens) {
          const end = { x: tip.x + dir.x * len, y: tip.y + dir.y * len };
          const stub = { x1: tip.x, y1: tip.y, x2: end.x, y2: end.y };
          const fbox = flagBodyBox(end);
          let ok = true;
          let reason = null;
          const fail = (r) => { ok = false; reason = r; };

          // 1) stub 不与异网导线相交
          for (const s of segs) {
            if (s.net === pin.net) continue;
            if (G.segsIntersect(stub, { x1: s.x1, y1: s.y1, x2: s.x2, y2: s.y2 }, true)) {
              fail('stub hits foreign wire ' + s.net); break;
            }
          }
          // 2) stub 不落在异网引脚热点上
          if (ok) {
            for (const q of allPins) {
              if (q.ref === args.ref) continue;
              if (q.net === pin.net) continue;
              if (G.pointSegDist({ x: q.x, y: q.y }, stub) < 0.01) {
                fail('stub touches foreign pin ' + q.ref + '.' + q.num); break;
              }
            }
          }
          // 3) stub 不穿过其它元件符号体
          if (ok) {
            for (const b of otherBodies) {
              if (G.segIntersectsRect(stub, b.rect)) { fail('stub hits body ' + b.ref); break; }
            }
          }
          // 4) flag 体不与其它元件体 / 异网导线 / 异网旗标体重叠
          if (ok) {
            for (const b of otherBodies) {
              if (G.rectsOverlap(fbox, b.rect)) { fail('flag hits body ' + b.ref); break; }
            }
          }
          if (ok) {
            for (const s of segs) {
              if (s.net === pin.net) continue;
              if (G.segIntersectsRect({ x1: s.x1, y1: s.y1, x2: s.x2, y2: s.y2 }, fbox)) {
                fail('flag hits foreign wire ' + s.net); break;
              }
            }
          }
          if (ok) {
            for (const q of allPins) {
              if (q.ref === args.ref || q.net === pin.net) continue;
              if (G.rectContains(fbox, { x: q.x, y: q.y })) {
                fail('flag hits foreign pin ' + q.ref + '.' + q.num); break;
              }
            }
          }
          if (ok) { pick = { len, end }; break; }
        }
        const stubRec = {
          pin: pin.num, net: pin.net, dir: pin.dir,
          stubLen: pick ? pick.len : stubLens[0],
          tip: [tip.x, tip.y],
          end: pick ? [pick.end.x, pick.end.y] : [tip.x + dir.x * stubLens[0], tip.y + dir.y * stubLens[0]],
          flagPos: pick ? [pick.end.x, pick.end.y] : [tip.x + dir.x * stubLens[0], tip.y + dir.y * stubLens[0]],
          clear: !!pick
        };
        stubs.push(stubRec);
        if (pick) { clearCount += 1; totalStub += pick.len; }
        else allClear = false;
      }

      candidates.push({
        displacement: { dx, dy },
        clear_count: clearCount,
        total_stub: totalStub,
        all_clear: allClear
      });

      if (allClear) {
        // 代价：位移幅度 + stub 总长；同代价时略偏向朝 U7（dx>0）方向以贴合"聚拢"叙事
        const moveCost = Math.abs(dx) + Math.abs(dy);
        const cost = moveCost + totalStub - (dx > 0 ? 2 : 0);
        if (cost < bestCost) {
          bestCost = cost;
          chosen = { displacement: { dx, dy }, stubs };
        }
      }
    }
  }

  candidates.sort((a, b) => (b.clear_count - a.clear_count) || (a.total_stub - b.total_stub)
    || ((Math.abs(a.displacement.dx) + Math.abs(a.displacement.dy))
      - (Math.abs(b.displacement.dx) + Math.abs(b.displacement.dy))));

  const result = {
    schema: 'u2-geometry-analysis/1',
    sheet: path.relative(ROOT, args.sheet).replace(/\\/g, '/'),
    ref: args.ref,
    page_size: null,
    u2: {
      center: [u2.x, u2.y],
      rotation: u2.rotation || 0,
      body: u2Body ? [u2Body.rect.x1, u2Body.rect.y1, u2Body.rect.x2, u2Body.rect.y2] : null,
      pins
    },
    connected_pins: connected.map((p) => p.num),
    nc_pins: nc,
    candidate_count: candidates.length,
    all_clear_candidate_count: candidates.filter((c) => c.all_clear).length,
    candidates: candidates.slice(0, 20),
    chosen,
    reattach_pins: reattachPins.map((p) => p.num),
    notes: chosen
      ? ['chosen 由 pins.js 权威热点 + geom.js 避碰扫描得出，' + reattachPins.length + ' 个接了导线的脚（含 NC 网）全部 clear；'
        + 'stub 起点 = 移动后引脚热点（坐标重合），flag 置于 stub 末端（Power/rotation=0）']
      : ['无 ' + reattachPins.length + ' 脚全 clear 的候选；按 S1.0 §0.5 默认决策换 R1（2 脚）或调整候选位移网格']
  };

  const outDir = path.dirname(args.out);
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(args.out, JSON.stringify(result, null, 2) + '\n', 'utf8');
  console.log('U2 pins:', pins.length, 'connected:', result.connected_pins, 'nc:', nc);
  console.log('candidates:', result.candidate_count, 'all_clear:', result.all_clear_candidate_count);
  console.log('chosen:', chosen ? JSON.stringify(chosen.displacement) + ' stubs=' + chosen.stubs.length : 'NONE');
  console.log('written:', path.relative(ROOT, args.out));
}

main();
