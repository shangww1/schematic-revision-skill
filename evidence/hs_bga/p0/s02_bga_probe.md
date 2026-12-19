# S0-2 · BGA 封装可行性探针结论（GO）

- 探针时间：2026-12-19
- 对象：临时工程 `C:/reccap4/bga_probe/out`（`scripts/build.js --design ... --allow-erc` 生成，**不属于母本、不入库**）
- 设计：12×12 = **144 球** UFBGA，pitch **31.5 mil（0.8 mm）**，球径 **15.7 mil（0.4 mm）**，footprint 名称 `UFBGA144`（含 "BGA"）

## 1. 代码改动（最小、向后兼容）

`scripts/lib/eprj3.js` → `buildFootprintDoc()`（约 `:724-752`）：

- SMD 焊盘可通过 `p.padType === 'ELLIPSE'` 生成圆形焊盘（此前 SMD 固定 `RECT`，由 `hole` 决定是否用 `ELLIPSE`）；
- 透传 `topSolderExpansion` / `bottomSolderExpansion` / `topPasteExpansion` / `bottomPasteExpansion`（原为硬编码 `null`）。
- 默认行为保持：未指定 `padType` 的非通孔焊盘仍为 `RECT`，既有板子输出不变。

## 2. 文件侧结果

| 项 | 值 |
|---|---|
| 生成工程 | `bga_probe.eprj3`，PCB `PCB1.epcb2` |
| FOOTPRINT 文档 META 标题 | `UFBGA144`（DFM 用 `/BGA/i` 识别） |
| PAD 记录数 | **144** |
| 焊盘形状统计 | `ELLIPSE` × 144 |
| 首颗焊盘 | `A1`，`defaultPad={padType:'ELLIPSE', width:15.7, height:15.7}`，坐标 `(-173.25, 173.25)` |

## 3. 离线 DFM 识别（`scripts/dfm_check.js --standards rules/jlc-dfm-standards.json`）

- 25 项全 `success`（25/25）。
- **PCB17 BGA 焊盘**：`最小直径0.399mm / 最小到线∞`，标准 `≥0.2mm`，`success`，0 违规。
- **SMT7 BGA 球径间距**：`最小0.800mm`，标准 `≥0.5mm`，`success`，0 违规。
- 未见"焊盘丢失 / 尺寸回退 20 mil"。

## 4. 真实 EDA 客户端侧确认

- `open_project` 成功（`pcbCount=1`，`ready=true`）；
- `eda.pcb_PrimitivePad.getAll()` 返回 **144** 个 pad；
- 样本 `pad` 字段：`['ELLIPSE', 15.7, 15.7]`（形状+宽+高），无退化。

## 5. 结论

**S0-2 = GO（144 球 BGA 封装可被客户端与 DFM 正确识别）**，无需降级 64 球。

## 6. 证据文件

| 文件 | 内容 |
|---|---|
| `s02_bga_probe_design.json` | 探针设计 JSON（144 球阵列） |
| `s02_dfm_on_bga_probe.json` | 25 项 DFM 全量结果 |
| `s02_bga_dfm_items.json` | 抽出的 PCB17 / SMT7 两项 BGA 结果 |
| 探针脚本 | `scripts/probe_bga_client.js`、`probe_bga_padstruct.js`、`probe_bga_padstruct2.js` |
