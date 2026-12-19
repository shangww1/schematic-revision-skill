'use strict';
/** 列出 eda 命名空间下所有 pcb_* 命名空间，以及每个命名空间的方法名（含原型链）。 */
const out = { ok: false, namespaces: {} };
function methods(obj) {
  const s = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => s.add(n)); } catch (e) { /* */ }
  try {
    const p = Object.getPrototypeOf(obj || {});
    if (p && p !== Object.prototype) Object.getOwnPropertyNames(p).forEach((n) => s.add(n));
  } catch (e) { /* */ }
  return Array.from(s).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}
try {
  const all = methods(eda).filter((k) => /^pcb_/i.test(k));
  out.pcbNamespaces = all;
  for (const ns of all) {
    if (ns === 'pcb_Layer') continue;
    const o = eda[ns];
    if (o && typeof o === 'object') {
      const m = methods(o);
      if (m.length) out.namespaces[ns] = m.filter((x) => /layer|stack|rule|board|type|count|size|config|setting/i.test(x));
    }
  }
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e); }
return out;
