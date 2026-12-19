'use strict';
/** 打印 pcb_PrimitivePad.getAll() 返回对象的字段结构（用于确认 BGA 焊盘尺寸/形状被正确读回）。 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { ok: false };
async function ensurePcbOpen() {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* */ }
  let pcbs = null;
  for (let i = 0; i < 20 && !(Array.isArray(pcbs) && pcbs.length); i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!Array.isArray(pcbs) || !pcbs.length) await sleep(500);
  }
  const tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
  await eda.dmt_EditorControl.waitForDocumentReady(tabId, 45000);
}
try {
  await ensurePcbOpen();
  const pads = await eda.pcb_PrimitivePad.getAll();
  out.count = pads.length;
  const p0 = pads[0] || {};
  out.sampleKeys = Object.keys(p0);
  out.sample = JSON.parse(JSON.stringify(p0, (k, v) => (typeof v === 'object' && v !== null && k !== '' && k !== 'defaultPad' && k !== 'specialPad' ? '[obj]' : v)));
  const vals = {};
  for (const p of pads) {
    const s = JSON.stringify(p);
    if (s.length > 1200) continue;
    const key = (p.defaultPad && p.defaultPad.padType) || (p.padType) || (p.pad && p.pad.padType) || 'unknown';
    vals[key] = (vals[key] || 0) + 1;
  }
  out.typeHist = vals;
  // collect any numeric dimensions seen
  const dims = new Set();
  for (const p of pads.slice(0, 200)) {
    for (const k of ['width', 'height', 'w', 'h', 'padWidth', 'padHeight']) {
      if (typeof p[k] === 'number') dims.add(k + '=' + p[k]);
    }
    if (p.defaultPad) for (const k of ['width', 'height']) if (typeof p.defaultPad[k] === 'number') dims.add('defaultPad.' + k + '=' + p.defaultPad[k]);
  }
  out.dimsSeen = Array.from(dims).slice(0, 20);
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e).slice(0, 300); }
return out;
