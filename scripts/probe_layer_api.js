'use strict';
/**
 * P0-1 探针：枚举客户端的层管理 API 面，判断 6 层是"客户端原生能力"还是"文件级改造"。
 *
 * 只读：不写盘、不改工程。返回 { ok, edaKeys, pcbLayerMethods, candidates, layers }。
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { ok: false };

function names(obj) {
  const set = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => set.add(n)); } catch (e) { /* ignore */ }
  try {
    const proto = Object.getPrototypeOf(obj);
    if (proto && proto !== Object.prototype) Object.getOwnPropertyNames(proto).forEach((n) => set.add(n));
  } catch (e) { /* ignore */ }
  return Array.from(set).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}

async function ensurePcbOpen() {
  const info = { pcbCount: 0, tabId: null, ready: false };
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* ignore */ }
  let pcbs = null;
  for (let i = 0; i < 20 && !(Array.isArray(pcbs) && pcbs.length); i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!(Array.isArray(pcbs) && pcbs.length)) await sleep(500);
  }
  info.pcbCount = Array.isArray(pcbs) ? pcbs.length : 0;
  if (!info.pcbCount) return info;
  info.pcbName = pcbs[0].name;
  try { info.tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid); } catch (e) { info.openError = String((e && e.message) || e); return info; }
  try { info.ready = await eda.dmt_EditorControl.waitForDocumentReady(info.tabId, 45000); } catch (e) { info.readyError = String((e && e.message) || e); }
  return info;
}

try {
  out.edaKeys = names(eda).filter((k) => /layer|stack|rule|design|board/i.test(k));
  const api = eda.pcb_Layer;
  out.pcbLayerMethods = names(api);
  const cand = [
    'getAllLayers', 'addLayer', 'removeLayer', 'setLayerCount', 'updateLayer',
    'setLayerVisible', 'getLayerStack', 'setLayerStack', 'addInnerLayer',
    'getLayerById', 'setLayerName', 'getLayerPhys', 'setLayerPhys'
  ];
  out.candidates = {};
  for (const c of cand) out.candidates[c] = typeof (api && api[c]);

  out.open = await ensurePcbOpen();
  try {
    const arr = await eda.pcb_Layer.getAllLayers();
    out.layers = (Array.isArray(arr) ? arr : []).map((l) => ({
      id: l && l.id, name: l && l.name, type: l && l.type, layerStatus: l && l.layerStatus
    }));
    out.copperCount = out.layers.filter((l) => ['TOP', 'BOTTOM', 'SIGNAL'].indexOf(String(l.type)) >= 0 && l.layerStatus === 1).length;
  } catch (e) { out.layersError = String((e && e.message) || e); }
  out.ok = true;
} catch (e) {
  out.error = String((e && e.message) || e);
}
return out;
