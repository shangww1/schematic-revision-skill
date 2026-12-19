# S0-3 · JUNCTION 节点圆点探针结论（无独立记录 → 采用降级：端点重合 + 网络标签）

- 探针时间：2026-12-19

## 1. 检索范围

1. 官方示例工程（`~/.workbuddy/skills/easyeda-eprj3-skill/examples/**/*.esch2`）：**0 命中** `JUNCTION`；原理图记录类型统计只有 `ATTR / LINE / ELE_PLACEHOLDER / LAYER / FILL / POLY / COMPONENT / WIRE / PIN / PAD / DOCHEAD / META / CANVAS / PART / RECT / TEXT / ACTIVE_LAYER / TABLE / ELLIPSE / CIRCLE / OBJ / NET / BLOB`。
2. 副本仓库 `grep -rl JUNCTION`：**0 命中**（`sch-route.js:215-217` 仅注释说明 T 形接触按端点连通判定）。
3. EasyEDA Pro 官方格式文档 type index（`prodocs.easyeda.com/en/format/types-index/`）中 **无 junction 原语**：SCH_PAGE 侧只有 `TWire`（Wire group）、`TSchLine`（Line segment）、`TSchAttr`（含 NET 网络标签）等；无 "junction dot" 类。
4. 客户端 API：`eda.sch_*` 命名空间（实测枚举）里**无 junction 相关方法**；仅有 `sch_PrimitiveAttribute.createNetLabel`（网络标签）与 `sch_PrimitiveWire`（导线）。

## 2. 结论

- EasyEDA Pro 原理图**不存储**独立的"节点圆点"记录；圆点由客户端按导线几何（T 形/十字相交）自动渲染。
- 因此**不需要**也不应手写 `JUNCTION` 记录；`sch-route.js` 现有的"端点重合 + 显式导线 + NET 标签"策略即为等价方案。

## 3. 对 S1 的指示

- 原理图规范性依靠：**显式导线（WIRE+LINE）+ 网络标签（ATTR NET）+ 位号/引脚名标注 + 电源标志/Netport**（现状已有，见 `eprj3.js wireBlock :1254-1273`、`sch-route.js`）。
- 如需在客户端补网络标签，可用 `sch_PrimitiveAttribute.createNetLabel`（发现项，供 S1/S3 备选）。

## 4. 结论

**S0-3 = 降级采纳（无独立 JUNCTION 记录）**，不阻断主线。
