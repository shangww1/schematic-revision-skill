'use strict';
/**
 * P0-1b 探针：读取层数/叠层现状，并试探 setPcbType / addCustomLayer 的可用签名。
 *
 * args.mode:
 *   inspect  —— 只读：层数、叠层、物理叠层配置、全量方法名
 *   try6     —— 尝试把板子改成 6 层（多种参数形状，逐个 try/catch），成功则 save 并回报新状态
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const args = (typeof __CLI__ !== 'undefined' && __CLI__.args) || {};
const mode = args.mode || 'inspect';
const out = { ok: false, mode };

function errOf(e) {
  return { name: (e && e.name) || 'Error', message: String((e && e.message) || e).slice(0, 500), code: e && e.code };
}
function trunc(v, n) {
  const s = typeof v === 'string' ? v : JSON.stringify(v);
  if (s === undefined) return null;
  return s.length > n ? s.slice(0, n) + '…' : s;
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
  try { info.tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid); } catch (e) { info.openError = errOf(e); return info; }
  try { info.ready = await eda.dmt_EditorControl.waitForDocumentReady(info.tabId, 45000); } catch (e) { info.readyError = errOf(e); }
  return info;
}

async function snapshot() {
  const s = {};
  try { s.copperLayers = await eda.pcb_Layer.getTheNumberOfCopperLayers(); } catch (e) { s.copperLayersErr = errOf(e); }
  try { s.stackup = trunc(await eda.pcb_Layer.getStackup(), 2500); } catch (e) { s.stackupErr = errOf(e); }
  try { s.curStackName = await eda.pcb_Layer.getCurrentPhysicalStackingConfigurationName(); } catch (e) { s.curStackNameErr = errOf(e); }
  try { s.curStack = trunc(await eda.pcb_Layer.getCurrentPhysicalStackingConfiguration(), 2500); } catch (e) { s.curStackErr = errOf(e); }
  try { s.allStackNames = trunc(await eda.pcb_Layer.getAllPhysicalStackingConfigurations(), 1500); } catch (e) { s.allStackNamesErr = errOf(e); }
  try { s.defaultStackName = await eda.pcb_Layer.getDefaultPhysicalStackingConfigurationName(); } catch (e) { s.defaultStackNameErr = errOf(e); }
  try { s.curLayer = trunc(await eda.pcb_Layer.getCurrentLayer(), 400); } catch (e) { s.curLayerErr = errOf(e); }
  try {
    const arr = await eda.pcb_Layer.getAllLayers();
    s.layers = (Array.isArray(arr) ? arr : []).map((l) => ({ id: l && l.id, name: l && l.name, type: l && l.type, layerStatus: l && l.layerStatus }));
  } catch (e) { s.layersErr = errOf(e); }
  return s;
}

try {
  const api = eda.pcb_Layer;
  out.methods = Object.getOwnPropertyNames(api).sort();
  out.open = await ensurePcbOpen();
  out.before = await snapshot();

  if (mode === 'try6') {
    out.attempts = [];
    const shapes = [
      ['setPcbType(6)', () => api.setPcbType(6)],
      ['setPcbType({layerCount:6})', () => api.setPcbType({ layerCount: 6 })],
      ['setPcbType({type:6})', () => api.setPcbType({ type: 6 })],
      ['setPcbType("6")', () => api.setPcbType('6')],
      ['setPcbType({pcbType:6})', () => api.setPcbType({ pcbType: 6 })],
      ['addCustomLayer x4', async () => {
        const r = [];
        for (let i = 0; i < 4; i++) {
          r.push(await api.addCustomLayer({ name: 'Inner' + (i + 1), type: 'SIGNAL' }));
        }
        return r;
      }],
      ['addCustomLayer(name,type) x4', async () => {
        const r = [];
        for (let i = 0; i < 4; i++) r.push(await api.addCustomLayer('Inner' + (i + 1), 'SIGNAL'));
        return r;
      }]
    ];
    for (const [label, fn] of shapes) {
      const rec = { label };
      try {
        const v = await fn();
        rec.ok = true;
        rec.value = trunc(v, 600);
        const after = await api.getTheNumberOfCopperLayers();
        rec.copperAfter = after;
        if (after === 6) { rec.hit = true; break; }
      } catch (e) { rec.ok = false; rec.err = errOf(e); }
      out.attempts.push(rec);
    }
    try { out.saved = await eda.pcb_Document.save(); } catch (e) { out.saveErr = errOf(e); }
    await sleep(1500);
    out.after = await snapshot();
  }
  out.ok = true;
} catch (e) {
  out.error = errOf(e);
}
return out;
