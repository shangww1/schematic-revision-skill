'use strict';
/**
 * P0-1c 单调用探针：每次只调一个 API，便于定位哪个调用会挂起。
 * args: { op: 'setPcbType'|'addCustomLayer'|'modifyLayer'|'getStackup', arg: any }
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const A = (typeof __CLI__ !== 'undefined' && __CLI__.args) || {};
const op = A.op || 'getStackup';
const out = { ok: false, op, arg: A.arg };

function errOf(e) { return { name: (e && e.name) || 'Error', message: String((e && e.message) || e).slice(0, 400) }; }
function trunc(v, n) { const s = typeof v === 'string' ? v : JSON.stringify(v); return s === undefined ? null : (s.length > n ? s.slice(0, n) : s); }

async function ensurePcbOpen() {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* */ }
  let pcbs = null;
  for (let i = 0; i < 20 && !(Array.isArray(pcbs) && pcbs.length); i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!(Array.isArray(pcbs) && pcbs.length)) await sleep(500);
  }
  if (!pcbs || !pcbs.length) return { pcbCount: 0 };
  const tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
  const ready = await eda.dmt_EditorControl.waitForDocumentReady(tabId, 45000);
  return { pcbCount: pcbs.length, tabId, ready };
}

try {
  out.open = await ensurePcbOpen();
  out.before = await eda.pcb_Layer.getTheNumberOfCopperLayers();
  const api = eda.pcb_Layer;
  if (op === 'getStackup') {
    out.stackup = trunc(await api.getStackup(), 1500);
  } else if (op === 'setPcbType') {
    out.ret = trunc(await api.setPcbType(A.arg), 400);
  } else if (op === 'addCustomLayer') {
    out.ret = trunc(await api.addCustomLayer(A.arg), 400);
  } else if (op === 'modifyLayer') {
    out.ret = trunc(await api.modifyLayer(A.arg), 400);
  } else {
    out.note = 'unknown op';
  }
  out.after = await api.getTheNumberOfCopperLayers();
  try { out.saved = await eda.pcb_Document.save(); } catch (e) { out.saveErr = errOf(e); }
  out.ok = true;
} catch (e) {
  out.error = errOf(e);
  try { out.after = await eda.pcb_Layer.getTheNumberOfCopperLayers(); } catch (e2) { /* ignore */ }
}
return out;
