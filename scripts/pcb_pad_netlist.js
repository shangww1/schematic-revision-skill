'use strict';
/**
 * 焊盘级网表 + 语义指纹 CLI（离线，M4/S2，P6/P7 取证用）。
 *
 * 用法：
 *   node scripts/pcb_pad_netlist.js --pcb <path.epcb2> [--out <json>]
 *
 * 输出（stdout 与 --out 同）：
 *   { schema:'pcb-pad-netlist/1', pcb, pcbSha256, generatedAt,
 *     counts:{pads,nets,tracks,vias}, nets:{<net>:<padCount>},
 *     digest:'<sha256 of sorted (ref,num,net,layer) items>',
 *     items:[{ref,num,net,layer}, ...],
 *     semantic:{schema:'pcb-semantic-fp/1', sha256, counts, parts},
 *     tier:'offline-parse' }
 *
 * 只读；不改动 .epcb2。
 */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const drc = require('./lib/drc');
const netlistLib = require('./lib/pcb_pad_netlist');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
}

const pcbPath = arg('pcb');
const outPath = arg('out', '');

if (!pcbPath) {
  console.error('usage: node scripts/pcb_pad_netlist.js --pcb <path.epcb2> [--out <json>]');
  process.exit(2);
}

/**
 * 叠层摘要（S3-3 P7）：启用铜层列表 + LAYER_PHYS 叠层行（顺序、厚度、介电常数）的规范化 sha256。
 * 语义指纹只覆盖几何/网表；叠层（层数/厚度/Er）是另一维度的改版面，回滚比对须单独覆盖。
 */
function stackupDigest(filePath) {
  const text = fs.readFileSync(filePath, 'utf8');
  const copper = [];
  const phys = [];
  for (const line of text.split(/\r?\n/)) {
    const i = line.indexOf('||');
    if (i < 0) continue;
    let head; let body;
    try {
      head = JSON.parse(line.slice(0, i));
      body = JSON.parse(line.slice(i + 2).replace(/\|\s*$/, ''));
    } catch (e) { continue; }
    if (!body || !head) continue;
    if (head.type === 'LAYER' && ['TOP', 'BOTTOM', 'SIGNAL'].indexOf(body.layerType) >= 0 && body.use === true) {
      copper.push({ id: body.layerId, name: body.layerName, type: body.layerType });
    } else if (head.type === 'LAYER_PHYS') {
      let lid = null;
      try { const arr = JSON.parse(head.id); lid = arr && arr[1] !== undefined ? arr[1] : null; } catch (e) { lid = null; }
      phys.push({
        layerId: lid,
        thickness: body.thickness === undefined ? null : body.thickness,
        material: body.material === undefined ? null : body.material,
        permittivity: body.permittivity === undefined ? null : body.permittivity,
        zIndex: body.zIndex === undefined ? null : body.zIndex
      });
    }
  }
  copper.sort((a, b) => a.id - b.id);
  phys.sort((a, b) => ((a.zIndex || 0) - (b.zIndex || 0)) || ((a.layerId || 0) - (b.layerId || 0)));
  const canonical = JSON.stringify({ copper, phys });
  return {
    copper, phys,
    sha256: crypto.createHash('sha256').update(canonical).digest('hex')
  };
}

const geo = drc.pcbGeometry(pcbPath);
const nl = netlistLib.computePadNetlist(geo);
const fp = netlistLib.semanticFingerprint(geo);
const stackup = stackupDigest(pcbPath);

const result = {
  schema: 'pcb-pad-netlist/1',
  pcb: path.basename(pcbPath),
  pcbSha256: crypto.createHash('sha256').update(fs.readFileSync(pcbPath)).digest('hex'),
  generatedAt: new Date().toISOString(),
  counts: {
    pads: nl.pads,
    nets: Object.keys(nl.nets).length,
    tracks: (geo.tracks || []).length,
    vias: (geo.vias || []).length
  },
  nets: nl.nets,
  digest: nl.digest,
  items: nl.items,
  semantic: fp,
  stackup: { copper: stackup.copper, phys: stackup.phys },
  stackupSha256: stackup.sha256,
  tier: 'offline-parse'
};

const text = JSON.stringify(result, null, 2) + '\n';
if (outPath) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, text, 'utf8');
}
process.stdout.write(text);
