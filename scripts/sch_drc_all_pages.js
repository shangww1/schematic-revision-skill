'use strict';
/**
 * sch_drc_all_pages.js — 用真实客户端逐页跑原理图 DRC（只读、不改盘）。
 *
 * 背景：客户端 CLI 没有 `drc/erc` 子命令，但编辑器 API 有 `SCH_Drc.check`：
 *   详细模式 check(strict=true, userInterface=false, includeVerboseError=true) 返回 ISCH_DrcError[]，
 *   布尔门禁 check(true,false,false)（strict 下 warning 也计不通过）。
 *   该检查作用于「当前激活的原理图页」，因此必须逐页 openDocument → 等文档就绪 → 等一致性屏障 → 检查。
 * 规则 key 见 doc api --class-name ISCH_DrcError：
 *   CHECKFLOATPIN / ATTRMATCHCODE / IRRREFDES / AUTOREFDES / REPEATREFDES / <引脚类型>-<引脚类型>。
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const out = { probeAction: 'sch_drc_all_pages', generatedAt: new Date().toISOString(), pages: [] };
try {
  try {
    if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady();
  } catch (e) { /* ignore */ }

  let pages = null;
  for (let i = 0; i < 40 && !(Array.isArray(pages) && pages.length); i += 1) {
    try { pages = await eda.dmt_Schematic.getAllSchematicPagesInfo(); } catch (e) { pages = null; }
    if (!(Array.isArray(pages) && pages.length)) await sleep(750);
  }
  if (!Array.isArray(pages) || !pages.length) throw new Error('schematic pages unavailable');

  for (const p of pages) {
    const rec = { page: p.name || null, uuid: p.uuid || null, checked: false, error: null, gate: null, counts: {}, total: 0, violations: [] };
    try {
      const tab = await eda.dmt_EditorControl.openDocument(p.uuid);
      if (tab) {
        try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000); } catch (e) { /* ignore */ }
      }
      try {
        if (eda.sch_Document && eda.sch_Document.waitForAllDocsConsistent) await eda.sch_Document.waitForAllDocsConsistent();
      } catch (e) { /* ignore */ }
      await sleep(800);

      let raw = null;
      try { raw = await eda.sch_Drc.check(true, false, true); } catch (e) { rec.error = String((e && e.message) || e); }
      try { rec.gate = await eda.sch_Drc.check(true, false, false); } catch (e) { /* keep null */ }

      const arr = Array.isArray(raw) ? raw : [];
      const counts = { fatalError: 0, error: 0, warn: 0 };
      const violations = [];
      for (const v of arr) {
        if (typeof v === 'string') {
          counts.error += 1;
          violations.push({ type: 'error', rule: null, net: null, message: v.slice(0, 300), primitives: [] });
          continue;
        }
        const type = (v && v.type) || 'error';
        counts[type] = (counts[type] || 0) + 1;
        violations.push({
          type,
          rule: (v && v.rule) || null,
          net: (v && v.net) || null,
          primitives: Array.isArray(v && v.primitives)
            ? v.primitives.map((q) => ({
              name: (q && q.name) || null,
              designator: (q && q.designator) || null,
              sheet: (q && q.sheet) || null,
              id: (q && q.primitiveId) || null,
            }))
            : [],
        });
      }
      rec.counts = counts;
      rec.total = arr.length;
      rec.violations = violations;
      rec.checked = rec.error === null;
    } catch (e) {
      rec.error = String((e && e.stack) || e).slice(0, 600);
    }
    out.pages.push(rec);
  }

  const totals = { fatalError: 0, error: 0, warn: 0, total: 0 };
  for (const pg of out.pages) {
    for (const k of ['fatalError', 'error', 'warn']) totals[k] += (pg.counts[k] || 0);
    totals.total += pg.total || 0;
  }
  out.totals = totals;
  const byRule = {};
  for (const pg of out.pages) {
    for (const v of pg.violations) {
      const k = v.rule || v.type || 'unknown';
      byRule[k] = (byRule[k] || 0) + 1;
    }
  }
  out.byRule = byRule;
  out.passed = out.pages.every((pg) => pg.checked && (pg.counts.fatalError || 0) === 0 && (pg.counts.error || 0) === 0);
  out.error = null;
  return out;
} catch (e) {
  out.error = String((e && e.stack) || e).slice(0, 800);
  out.passed = false;
  return out;
}
