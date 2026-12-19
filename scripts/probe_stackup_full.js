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
  out.copper = await eda.pcb_Layer.getTheNumberOfCopperLayers();
  const s = await eda.pcb_Layer.getStackup();
  const d = (typeof s === 'string') ? JSON.parse(s) : s;
  out.total = d.totalThickness;
  out.unit = d.unit;
  out.rows = (d.layers || []).map((l) => ({
    id: l.layerId, name: l.layerName, type: l.layerType, kind: l.kind,
    material: l.material, thickness: l.thickness, er: l.permittivity, z: l.zIndex
  }));
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e).slice(0, 300); }
return out;
