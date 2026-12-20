'use strict';
/**
 * pcb_drc_client.js — 用真实客户端跑 PCB DRC（只读、不改盘）。
 *
 * `eda.pcb_Drc.checkDetailed({ includeGroups: true })` 返回 IPCB_DrcResult：
 *   { state, totalCount, failedItems, violations: IPCB_DrcViolation[], checkedAt, groups? }
 * state=incomplete / failedItems>0 表示结果不完整，不得当作「通过」。
 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function errOf(e) {
  return { name: (e && e.name) || 'Error', message: String((e && e.message) || e).slice(0, 400) };
}

async function ensurePcbOpen() {
  const info = { pcbCount: 0, pcbName: null, pcbUuid: null, tabId: null, ready: false, activated: false };
  try {
    if (eda.dmt_Project && eda.dmt_Project.waitForReady) await eda.dmt_Project.waitForReady();
  } catch (e) { /* ignore */ }
  let pcbs = null;
  for (let i = 0; i < 30 && !(Array.isArray(pcbs) && pcbs.length); i += 1) {
    try { pcbs = await eda.dmt_Pcb.getAllPcbsInfo(); } catch (e) { pcbs = null; }
    if (!(Array.isArray(pcbs) && pcbs.length)) await sleep(500);
  }
  info.pcbCount = Array.isArray(pcbs) ? pcbs.length : 0;
  if (!info.pcbCount) return info;
  const p = pcbs[0];
  info.pcbName = p.name;
  info.pcbUuid = p.uuid;
  try { info.tabId = await eda.dmt_EditorControl.openDocument(p.uuid); } catch (e) { info.openError = errOf(e); return info; }
  if (!info.tabId) return info;
  try { info.ready = await eda.dmt_EditorControl.waitForDocumentReady(info.tabId, 45000); } catch (e) { info.readyError = errOf(e); }
  if (info.ready) {
    try { info.activated = await eda.dmt_EditorControl.activateDocument(info.tabId); } catch (e) { info.activateError = errOf(e); }
  }
  return info;
}

const out = { probeAction: 'pcb_drc_client', generatedAt: new Date().toISOString() };
try {
  out.open = await ensurePcbOpen();
  if (!out.open.activated) {
    out.ok = false;
    out.error = 'pcb document not activated';
    return out;
  }
  await sleep(1200);
  let res = null;
  try {
    res = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
  } catch (e) {
    out.ok = false;
    out.error = String((e && e.message) || e).slice(0, 500);
    return out;
  }
  if (!res || typeof res !== 'object') {
    out.ok = false;
    out.error = 'checkDetailed returned no result';
    return out;
  }
  const viol = Array.isArray(res.violations) ? res.violations : [];
  const byRule = {};
  const byType = {};
  const byLayer = {};
  for (const v of viol) {
    const r = (v && v.ruleName) || (v && v.type) || 'unknown';
    byRule[r] = (byRule[r] || 0) + 1;
    const t = (v && v.errorType) || 'unknown';
    byType[t] = (byType[t] || 0) + 1;
    const l = (v && Array.isArray(v.layerIds) && v.layerIds.length) ? v.layerIds.join('+') : 'none';
    byLayer[l] = (byLayer[l] || 0) + 1;
  }
  // 非 No Connection 的违规不受 120 条截断影响（数量少、每条都是电气/网表问题，
  // 例如 Netlist Error / Import Changes 必须能看到明细）
  const slim = viol.filter((v, i) => i < 120 || (v && v.errorType !== 'No Connection')).map((v) => ({
    ruleName: v && v.ruleName,
    errorType: v && v.errorType,
    layerIds: v && v.layerIds,
    position: v && v.position,
    explanation: String((v && v.explanation) || '').slice(0, 200),
    minDistance: v && v.minDistance,
    clearance: v && v.clearance,
  }));
  out.ok = true;
  out.state = res.state || null;
  out.totalCount = typeof res.totalCount === 'number' ? res.totalCount : viol.length;
  out.failedItems = typeof res.failedItems === 'number' ? res.failedItems : null;
  out.checkedAt = res.checkedAt || null;
  out.groups = Array.isArray(res.groups) ? res.groups : null;
  out.violationCount = viol.length;
  out.byRule = byRule;
  out.byType = byType;
  out.byLayer = byLayer;
  out.violations = slim;
  // 「完整」只看检查本身是否跑完：failedItems>0 或 state==='incomplete' 才是不完整；
  // state==='failed' 只表示存在违规（本板为 placement-only，43 个网尚未铺铜 → 328 处 No Connection）。
  out.complete = res.state !== 'incomplete' && (res.failedItems || 0) === 0;
  return out;
} catch (e) {
  out.ok = false;
  out.error = String((e && e.stack) || e).slice(0, 800);
  return out;
}
