'use strict';
/**
 * probe_sch_png.js — 用真实客户端导出指定原理图页的 PNG（base64）。
 * args: { pageName: string }
 * 返回 { ok, pageName, name, size, mime, base64 }；由 Python 侧解码写盘。
 */
const a = __CLI__.args || {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { /* */ }
  let pages = null;
  for (let i = 0; i < 40 && !(Array.isArray(pages) && pages.length); i += 1) {
    try { pages = await eda.dmt_Schematic.getAllSchematicPagesInfo(); } catch (e) { pages = null; }
    if (!(Array.isArray(pages) && pages.length)) await sleep(750);
  }
  if (!Array.isArray(pages) || !pages.length) throw new Error('schematic pages unavailable');
  const p = pages.find((x) => x.name === a.pageName) || pages[0];
  const tab = await eda.dmt_EditorControl.openDocument(p.uuid);
  if (tab) { try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000); } catch (e) { /* */ } }
  await sleep(1500);
  const f = await eda.sch_ManufactureData.getPngFile(p.name || 'page');
  if (!f) throw new Error('getPngFile returned no file');
  const buf = new Uint8Array(await f.arrayBuffer());
  let bin = '';
  const CH = 0x8000;
  for (let i = 0; i < buf.length; i += CH) bin += String.fromCharCode.apply(null, buf.subarray(i, i + CH));
  return { ok: true, pageName: p.name, name: f.name || null, size: f.size || buf.length, mime: f.type || null, base64: btoa(bin) };
} catch (e) {
  return { ok: false, error: String((e && e.stack) || e).slice(0, 800) };
}
