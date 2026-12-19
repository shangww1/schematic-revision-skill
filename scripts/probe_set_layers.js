'use strict';
/**
 * P0-1d 探针：调用 setTheNumberOfCopperLayers(N) 改层数，保存后读回叠层。
 * args: { n: 6 }
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const A = (typeof __CLI__ !== 'undefined' && __CLI__.args) || {};
const n = Number(A.n || 6);
const out = { ok: false, n };

function errOf(e) { return { name: (e && e.name) || 'Error', message: String((e && e.message) || e).slice(0, 400) }; }
function trunc(v, k) { const s = typeof v === 'string' ? v : JSON.stringify(v); return s === undefined ? null : (s.length > k ? s.slice(0, k) : s); }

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
  const api = eda.pcb_Layer;
  out.sig = String(api.setTheNumberOfCopperLayers).slice(0, 400);
  out.open = await ensurePcbOpen();
  out.before = await api.getTheNumberOfCopperLayers();
  let ret;
  try { ret = await api.setTheNumberOfCopperLayers(n); out.ret = trunc(ret, 300); }
  catch (e) { out.callErr = errOf(e); }
  await sleep(800);
  out.after = await api.getTheNumberOfCopperLayers();
  try { out.stackupAfter = trunc(await api.getStackup(), 2500); } catch (e) { out.stackErr = errOf(e); }
  try { out.saved = await eda.pcb_Document.save(); } catch (e) { out.saveErr = errOf(e); }
  await sleep(500);
  try {
    const arr = await api.getAllLayers();
    out.layers = (Array.isArray(arr) ? arr : []).map((l) => ({ id: l && l.id, name: l && l.name, type: l && l.type, layerStatus: l && l.layerStatus }))
      .filter((l) => ['TOP', 'BOTTOM', 'SIGNAL'].indexOf(String(l.type)) >= 0 && l.layerStatus === 1);
  } catch (e) { out.layersErr = errOf(e); }
  out.ok = true;
} catch (e) { out.error = errOf(e); }
return out;
