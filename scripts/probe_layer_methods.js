'use strict';
/** 打印 pcb_Layer 的全部方法名 + 关键方法的源码片段。 */
const out = { ok: false, methods: [] };
function methods(obj) {
  const s = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => s.add(n)); } catch (e) { /* */ }
  try { const p = Object.getPrototypeOf(obj || {}); if (p && p !== Object.prototype) Object.getOwnPropertyNames(p).forEach((n) => s.add(n)); } catch (e) { /* */ }
  return Array.from(s).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}
try {
  const api = eda.pcb_Layer;
  out.methods = methods(api);
  out.sigs = {};
  for (const n of out.methods) {
    if (/stack|phys|layer|pcbtype/i.test(n)) {
      try { out.sigs[n] = String(api[n]).slice(0, 400); } catch (e) { /* */ }
    }
  }
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e); }
return out;
