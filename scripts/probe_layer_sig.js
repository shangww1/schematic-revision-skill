'use strict';
/** 打印关键层 API 的函数签名/源码，帮助确定正确参数形状。 */
const out = { ok: false, fns: {} };
const names = ['setPcbType', 'addCustomLayer', 'modifyLayer', 'getStackup', 'getTheNumberOfCopperLayers'];
try {
  const api = eda.pcb_Layer;
  for (const n of names) {
    try {
      const f = api[n];
      out.fns[n] = { type: typeof f, len: f && f.length, src: f ? String(f).slice(0, 600) : null };
    } catch (e) { out.fns[n] = { err: String((e && e.message) || e) }; }
  }
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e); }
return out;
