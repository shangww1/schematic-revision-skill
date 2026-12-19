'use strict';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { ok: false };
try {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* */ }
  let pcbs = null;
  for (let i = 0; i < 20 && !(Array.isArray(pcbs) && pcbs.length); i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!Array.isArray(pcbs) || !pcbs.length) await sleep(500);
  }
  const tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
  await eda.dmt_EditorControl.waitForDocumentReady(tabId, 45000);
  const pads = await eda.pcb_PrimitivePad.getAll();
  out.count = pads.length;
  out.pad0 = JSON.parse(JSON.stringify(pads[0] && pads[0].pad));
  out.pad1 = JSON.parse(JSON.stringify(pads[1] && pads[1].pad));
  const shapes = {};
  for (const p of pads) {
    const k = JSON.stringify([p.pad && p.pad.padType, p.pad && p.pad.width, p.pad && p.pad.height]);
    shapes[k] = (shapes[k] || 0) + 1;
  }
  out.shapes = shapes;
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e).slice(0, 300); }
return out;
