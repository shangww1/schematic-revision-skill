# P0 可行性探针报告 · GO/NO-GO 门（2026-12-19）

> 结论：**GO**（三项探针全部通过或可按降级路径无阻断落地）→ 可进入 S1 生成器与新板实现。
> 探针全部在临时副本（`C:/reccap4/...`）执行，**母本 `examples/pen_mb` 未改动**。

## 1. 总表

| 探针 | 内容 | 结果 | 结论 |
|---|---|---|---|
| S0-1 | 6 层：`eda.pcb_Layer.setTheNumberOfCopperLayers(6)` | 2→6 成功、save 持久化、重开仍 6、DRC 可跑 | **GO**（6 层可行，不降级 4 层） |
| S0-2 | 144 球 BGA 封装（12×12、0.8mm pitch、球径 0.4mm、ELLIPSE） | 144 PAD 全 ELLIPSE；DFM PCB17/SMT7 success；客户端读回 144 pad | **GO**（144 球可行，不降级 64 球） |
| S0-3 | JUNCTION 节点圆点记录 | 官方格式无 junction 原语；客户端无 API | **降级采纳**：不写圆点记录，沿用"显式导线 + 网络标签 + 端点重合" |
| S0-4 | 本报告（GO/NO-GO） | — | **GO** |

## 2. 参数锁定表（S1 起以此为准）

| 参数 | 锁定值 | 依据 |
|---|---|---|
| 板子关系 | 新增 `hs_bga`，与 `pen_mb` 并存；pen_mb 证据/视频冻结 | 用户已定（2026-12-19） |
| 铜层数 | **6** | S0-1 GO |
| 层 ID 顺序 | **`[1,15,16,17,18,2]`**（Top, Inner1..4, Bottom）+ Multi 12 | S0-1 实测 |
| 启用内层 | LAYER 15/16/17/18 `use=true, show=true` | S0-1 实测 diff |
| 叠层物理记录 | **客户端 API 不会补**，须 S1-2 `makeMultilayer()` 自写 `LAYER_PHYS`（内层铜 + 介质）、改 `RULE_TEMPLATE` 名称、改 `AUTO_ROUTER.layers` | S0-1 实测 |
| BGA 封装 | 12×12 = **144 球**，pitch **31.5 mil**，球径 **15.7 mil**，`padType:'ELLIPSE'`，footprint 名称含 `BGA`（如 `UFBGA144`） | S0-2 GO |
| 焊盘外扩/阻焊字段 | `buildFootprintDoc` 已支持 `padType` + `topSolderExpansion` 等透传（现已改） | S0-2 已打补丁 |
| 原理图连接 | 显式导线 + NET 标签 + 位号/引脚标注；**不做 JUNCTION 圆点** | S0-3 |
| 板框 | 目标 2800×2200 mil；须在 S1-5 加 `respectBoardSize`（当前 build.js 忽略声明尺寸） | 方案原稿 §1 |
| 降级口径 | **无降级**（6 层与 144 球均实测通过） | 本报告 |

## 3. 已完成的仓库内改动（S0 期间）

| 文件 | 改动 | 性质 |
|---|---|---|
| `scripts/lib/eprj3.js` | `buildFootprintDoc()`：SMD 焊盘支持 `padType:'ELLIPSE'`；透传 `topSolderExpansion`/`bottomSolderExpansion`/`topPasteExpansion`/`bottomPasteExpansion`（默认行为不变） | 最小补丁（S0-2 需要） |
| `evidence/hs_bga/p0/*` | 新增探针证据与报告 | 新增（未跟踪） |
| `scripts/probe_*.js`（13 个） | 探针脚本 | 新增（未跟踪）；执行后续 S1/S3 可复用 |

**未改动**：`examples/pen_mb/**`、`evidence/` 既有文件、`录制素材/**`、原仓库 `schematic-revision-skill/**`。

## 4. 下一步（S1 起点提示）

1. **S1-1** `design.js`：新增 `pcbSpec.layers/stackup/respectBoardSize`、`nets[].diffPair/lengthGroup/impedance`、`expect.highspeed`。
2. **S1-2** `pcb-preamble.js`：`buildPcbPreamble()` 后加 `makeMultilayer(lines, v)`（**不改 LINES**）：
   - LAYER 15–18 `use/show=true`
   - 补 `LAYER_PHYS`：内层铜（1.379 mil）+ 介质（0.394 mm / Er 3.3 / 或按目标叠层）条目
   - `RULE_TEMPLATE` 名称改（如 `JLCPCB Capability(6 Layers Board)`）
   - `AUTO_ROUTER.layers` → `[1,15,16,17,18,2,12]`
3. **S1-3/S1-4** `parts.js` 增 `bgaFootprint()/bgaSymbol()`；`eprj3.js` NET 记录写 `differentialName`/`equalLengthGroupName`；`ensurePcbDocument` 透传 layers/stackup。
4. **S1-5** `build.js` 加 `respectBoardSize`。
5. **S1-6** 新生成器 `scripts/build_hs_bga_demo.js`（STM32F446ZET6 UFBGA144 + 78 件 + 3 页 + 6 层叠层）。
6. **S1-7** 回归：pen_mb 104 passed / 25 skipped 不退步。

## 5. 证据文件

| 文件 | 说明 |
|---|---|
| `s01_set_layers_6.json` / `s01_drc_on_6layer.json` / `s01_layer_probe.md` | S0-1 |
| `s02_bga_probe_design.json` / `s02_dfm_on_bga_probe.json` / `s02_bga_dfm_items.json` / `s02_bga_probe.md` | S0-2 |
| `s03_junction_probe.md` | S0-3 |
| `probe_report.md` | S0-4 本报告 |
