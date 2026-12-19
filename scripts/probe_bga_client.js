'use strict';
/** P0-2 客户端侧确认：打开工程，统计 PAD 数量与尺寸（确认 BGA 焊盘被正确加载）。 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { ok: false };
function errOf(e) { return String((e && e.message) || e).slice(0, 300); }
function methods(obj) {
  const s = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => s.add(n)); } catch (e) { /* */ }
  try { const p = Object.getPrototypeOf(obj || {}); if (p && p !== Object.prototype) Object.getOwnPropertyNames(p).forEach((n) => s.add(n)); } catch (e) { /* */ }
  return Array.from(s).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}
try {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* */ }
  let pcbs = null;
  for (let i = 0; i < 20 && !(Array.isArray(pcbs) && pcbs.length); i++) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!(Array.isArray(pcbs) && pcbs.length)) await sleep(500);
  }
  out.pcbCount = Array.isArray(pcbs) ? pcbs.length : 0;
  if (!out.pcbCount) { out.ok = true; return out; }
  const tabId = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
  out.ready = await eda.dmt_EditorControl.waitForDocumentReady(tabId, 45000);
  const padApi = eda.pcb_PrimitivePad;
  out.padMethods = methods(padApi).slice(0, 40);
  let pads = null;
  for (const fn of ['getAll', 'getAllPads', 'getPads']) {
    if (pads) break;
    if (typeof padApi[fn] === 'function') {
      try { pads = await padApi[fn](); out.padFn = fn; } catch (e) { out['err_' + fn] = errOf(e); }
    }
  }
  if (Array.isArray(pads)) {
    out.padCount = pads.length;
    const dims = pads.map((p) => {
      const b = p && (p.defaultPad || p);
      return [Number(b && b.width) || 0, Number(b && b.height) || 0];
    });
    const uniq = {};
    for (const d of dims) { const k = d[0] + 'x' + d[1]; uniq[k] = (uniq[k] || 0) + 1; }
    out.dimHistogram = uniq;
    out.padTypeHistogram = (() => {
      const h = {};
      for (const p of pads) { const t = String((p && p.defaultPad && p.defaultPad.padType) || (p && p.padType) || ''); h[t] = (h[t] || 0) + 1; }
      return h;
    })();
  } else {
    out.padNote = 'no pads array; methods: ' + out.padMethods.join(',');
  }
  out.ok = true;
} catch (e) { out.error = errOf(e); }
return out;
