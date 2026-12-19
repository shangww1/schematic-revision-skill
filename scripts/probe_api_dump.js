'use strict';
/**
 * probe_api_dump.js — 全量枚举 lceda-pro 编辑器命令空间（eda.*）的命名空间与方法名。
 *
 * 目的：确认客户端是否有「原理图矩形/文本」「导出图片/截图」「铺铜」类 API。
 * 只读：不修改工程、不写盘（由调用方把返回值写到 evidence）。
 *
 * 返回：{ ok, namespaces: {name: [methods...]}, hits: {rect, text, image, screenshot, pour, export...} }
 */
const out = { ok: false, namespaces: {}, hits: {} };

function methodsOf(obj) {
  const s = new Set();
  try { Object.getOwnPropertyNames(obj || {}).forEach((n) => s.add(n)); } catch (e) { /* */ }
  try {
    const p = Object.getPrototypeOf(obj || {});
    if (p && p !== Object.prototype) Object.getOwnPropertyNames(p).forEach((n) => s.add(n));
  } catch (e) { /* */ }
  return Array.from(s).filter((n) => n !== 'constructor' && n !== '__proto__').sort();
}

try {
  const nsList = methodsOf(eda).filter((n) => /^(sch|pcb|dmt|sys|lib|ui|misc)_/i.test(n));
  out.namespaces = {};
  for (const ns of nsList) {
    let o;
    try { o = eda[ns]; } catch (e) { o = null; }
    if (o && (typeof o === 'object' || typeof o === 'function')) {
      out.namespaces[ns] = methodsOf(o);
    }
  }
  // top-level helpers (non-namespaced)
  out.topLevel = methodsOf(eda).filter((n) => !/^(sch|pcb|dmt|sys|lib|ui|misc)_/i.test(n));

  const patterns = {
    rect: /rect/i,
    text: /text|annot|comment|note/i,
    image: /image|png|jpeg|jpg|svg|bitmap/i,
    screenshot: /screenshot|screen_capture|capture|snapshot/i,
    export: /export|save_as|toFile|toPdf|pdf|print/i,
    pour: /pour|copper_fill|copperfill|fill_region|polygon/i
  };
  for (const [tag, re] of Object.entries(patterns)) {
    const found = [];
    for (const [ns, ms] of Object.entries(out.namespaces)) {
      for (const m of ms) {
        if (re.test(m)) found.push(`${ns}.${m}`);
      }
    }
    out.hits[tag] = found.sort();
  }
  out.ok = true;
} catch (e) {
  out.error = String((e && e.stack) || e).slice(0, 1200);
}
return out;
