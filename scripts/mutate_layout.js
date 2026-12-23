'use strict';
// POSITIVE change: move one real component by (dx,dy). Layout-only; netlist members must not change.
// get(id)/modify(id) only work when the component's page is ACTIVE.
//
// S1.3 (mode="move+reattach")：移动有引脚元件后，对每个脱线引脚画短 stub + 同网名 flag，
// 使其按网名重新并入原网络。args.reattach 缺省为空 → 现有安全载波（MH1）调用行为完全不变。
// 每项 reattach：{pin, net, tip:[x,y], end:[x,y], flagPos:[x,y]}；坐标由 S1.1 的
// scripts/analyze_u2_geometry.js（复用 lib/pins.js 权威热点）算出，stub 起点必须与移动后引脚热点重合。

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const a = __CLI__.args || {};
if (!a.ref) throw new Error('args.ref required');
const dx = Number(a.dx || 0);
const dy = Number(a.dy || 0);
const reattach = Array.isArray(a.reattach) ? a.reattach : [];

try { if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady(); } catch (e) {}
let pages = null;
for (let i = 0; i < 40 && !(Array.isArray(pages) && pages.length); i++) {
  try { pages = await eda.dmt_Schematic.getAllSchematicPagesInfo(); } catch (e) { pages = null; }
  if (!(Array.isArray(pages) && pages.length)) await sleep(750);
}
if (!Array.isArray(pages) || !pages.length) throw new Error('schematic pages unavailable');

let target = null;
let pageName = null;
for (const p of pages) {
  const tab = await eda.dmt_EditorControl.openDocument(p.uuid);
  const ready = await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
  if (!ready) throw new Error('document not ready: ' + p.name);
  await sleep(400);
  const local = await eda.sch_PrimitiveComponent.getAll();
  const hit = (Array.isArray(local) ? local : []).find((c) => {
    try {
      return c && String(c.getState_ComponentType()) === 'part'
        && String(c.getState_Designator()) === String(a.ref);
    } catch (e) { return false; }
  });
  if (hit) { target = hit; pageName = p.name; break; }
}
if (!target) throw new Error('target component not found on any active page: ' + a.ref);

const id = target.getState_PrimitiveId();
const before = { x: target.getState_X(), y: target.getState_Y() };
await eda.sch_PrimitiveComponent.modify(id, { x: before.x + dx, y: before.y + dy });
const afterObj = await eda.sch_PrimitiveComponent.get(id);
if (!afterObj) throw new Error('get() after modify returned nothing');
const after = { x: afterObj.getState_X(), y: afterObj.getState_Y() };
if (after.x !== before.x + dx || after.y !== before.y + dy) {
  throw new Error('layout modify did not take effect: ' + JSON.stringify({ before, after, dx, dy }));
}

const out = { ref: a.ref, id, page: pageName, before, after, dx, dy, reattached: [] };
if (reattach.length) {
  // 取 projectId / schematicName，与 lib/cli-lib.js 的 schsOf() 一致
  let schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  for (let i = 0; i < 40 && (!Array.isArray(schs) || !schs.length); i++) {
    await sleep(750);
    schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  }
  if (!Array.isArray(schs) || !schs.length) throw new Error('schematics unavailable for reattach');
  const projectId = schs[0].parentProjectUuid;
  const sch = schs.find((x) => x.name === a.schematicName) || schs[0];

  for (const r of reattach) {
    if (!r || !Array.isArray(r.tip) || !Array.isArray(r.end) || !r.net) {
      throw new Error('bad reattach item: ' + JSON.stringify(r));
    }
    const line = [[r.tip[0], r.tip[1]], [r.end[0], r.end[1]]];
    const wr = await eda.sch_SourcePrimitiveWire.add({
      projectId, schematicName: sch.name, pageName, line, net: r.net
    });
    const wireOk = !!(wr && wr.ok !== false);
    const wid = wr && wr.value && wr.value.primitiveId;
    // 隐藏导线自动显示的网名文本（保留 NET 属性，不产生可见文本）
    if (wid) {
      try {
        const attrs = await eda.sch_PrimitiveAttribute.getAll(wid);
        for (const at of attrs || []) {
          const key = typeof at.getState_Key === 'function' ? at.getState_Key() : at.key;
          const val = typeof at.getState_Value === 'function' ? at.getState_Value() : at.value;
          if (key !== 'Name' && key !== 'NET' && val !== r.net) continue;
          const aid = at.primitiveId || at.id;
          if (aid) await eda.sch_PrimitiveAttribute.modify(aid, { valueVisible: false });
        }
      } catch (e) { /* label visibility is cosmetic */ }
    }
    const fp = r.flagPos || r.end;
    const fr = await eda.sch_SourcePrimitiveComponent.addNetFlag({
      projectId, schematicName: sch.name, pageName,
      type: 'Power', net: r.net, x: fp[0], y: fp[1], rotation: 0
    });
    const flagOk = !!(fr && fr.ok !== false);
    out.reattached.push({
      pin: r.pin, net: r.net, tip: r.tip, end: r.end, flagPos: fp,
      wireOk, flagOk, wireId: wid || null,
      flagId: fr && fr.value && fr.value.primitiveId || null
    });
    if (!wireOk || !flagOk) {
      throw new Error('reattach primitive failed: ' + JSON.stringify(out.reattached[out.reattached.length - 1]));
    }
  }
}
return out;
