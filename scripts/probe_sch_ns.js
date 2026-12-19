'use strict';
const out = { ok: false };
function methods(obj) {
  const s = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => s.add(n)); } catch (e) { /* */ }
  try { const p = Object.getPrototypeOf(obj || {}); if (p && p !== Object.prototype) Object.getOwnPropertyNames(p).forEach((n) => s.add(n)); } catch (e) { /* */ }
  return Array.from(s).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}
try {
  const all = methods(eda).filter((k) => /^sch_/i.test(k));
  out.schNamespaces = all;
  out.junction = {};
  for (const ns of all) {
    const o = eda[ns];
    if (o && typeof o === 'object') {
      const m = methods(o);
      const hit = m.filter((x) => /junction|wire|netlabel|dot|node|line/i.test(x));
      if (hit.length) out.junction[ns] = hit.slice(0, 30);
    }
  }
  out.ok = true;
} catch (e) { out.error = String((e && e.message) || e).slice(0, 300); }
return out;
