'use strict';
/**
 * probe_sch_primitive.js — 实测真实客户端能否在原理图上「创建矩形/文本」。
 *
 * 只做只增探测：在指定页创建 1 个矩形 + 1 条中文文本，读回 getAll()，再由调用方保存/检查落盘。
 * args: { pageIndex?: number, x1, y1, w, h, textX, textY, text }
 */
const a = __CLI__.args || {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const out = { ok: false, steps: [] };
const step = (name, v) => { out.steps.push({ name, v }); };
try {
  try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) { step('waitProjectErr', String(e)); }
  let pages = null;
  for (let i = 0; i < 40 && !(Array.isArray(pages) && pages.length); i += 1) {
    try { pages = await eda.dmt_Schematic.getAllSchematicPagesInfo(); } catch (e) { pages = null; }
    if (!(Array.isArray(pages) && pages.length)) await sleep(750);
  }
  if (!Array.isArray(pages) || !pages.length) throw new Error('schematic pages unavailable');
  step('pages', pages.map((p) => ({ name: p.name, uuid: p.uuid })));
  const p = pages[Number(a.pageIndex || 0)];
  if (!p) throw new Error('no schematic page');
  const tab = await eda.dmt_EditorControl.openDocument(p.uuid);
  if (tab) { try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000); } catch (e) { step('waitErr', String(e)); } }
  await sleep(1200);

  // 当前页已有文本（确认 API 可读）
  let before = null;
  try {
    const all = await eda.sch_PrimitiveText.getAll();
    before = Array.isArray(all) ? all.length : (all ? Object.keys(all).length : null);
    step('textBefore', { type: typeof all, count: before, sample: Array.isArray(all) ? all.slice(0, 1) : all });
  } catch (e) { step('getAllTextErr', String(e)); }

  // 读一个既有文本的 state 以了解字段命名
  try {
    const all = await eda.sch_PrimitiveText.getAll();
    if (Array.isArray(all) && all.length) {
      let st = null;
      try { st = typeof all[0].getState_Content === 'function' ? all[0].getState_Content() : null; } catch (e) { st = 'stateErr:' + e; }
      step('firstTextState', { keys: Object.keys(all[0]), content: st });
    }
  } catch (e) { step('firstTextStateErr', String(e)); }

  // 创建矩形（topLeftX, topLeftY, width, height, cornerRadius, rotation, color, fillColor, lineWidth, lineType, fillStyle）
  let rect = null;
  try {
    rect = await eda.sch_PrimitiveRectangle.create(
      Number(a.x1), Number(a.y1), Number(a.w), Number(a.h),
      0, 0, '#1f5fbf', null, 2, null, null
    );
    step('rectCreate', rect ? { type: typeof rect, keys: Object.keys(rect), id: rect.getState_PrimitiveId ? rect.getState_PrimitiveId() : null } : null);
  } catch (e) { step('rectCreateErr', String(e)); }

  // 创建中文文本（x, y, content, rotation, textColor, fontName, fontSize, bold, italic, underLine, alignMode）
  let text = null;
  try {
    text = await eda.sch_PrimitiveText.create(
      Number(a.textX), Number(a.textY), String(a.text || '测试中文 TEST'), 0, '#111111', null, 10, false, false, false, null
    );
    step('textCreate', text ? { type: typeof text, keys: Object.keys(text), id: text.getState_PrimitiveId ? text.getState_PrimitiveId() : null } : null);
  } catch (e) { step('textCreateErr', String(e)); }

  await sleep(600);
  try {
    const all = await eda.sch_PrimitiveText.getAll();
    step('textAfter', { count: Array.isArray(all) ? all.length : null });
  } catch (e) { step('textAfterErr', String(e)); }
  try {
    const allR = await eda.sch_PrimitiveRectangle.getAll();
    step('rectAfter', { count: Array.isArray(allR) ? allR.length : null });
  } catch (e) { step('rectAfterErr', String(e)); }

  out.ok = true;
} catch (e) {
  out.error = String((e && e.stack) || e).slice(0, 1200);
}
return out;
