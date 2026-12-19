# S1 实施报告 · 生成器能力与新板定义（2026-12-19）

> 依据：`probe_report.md`（P0 GO）；旧方案原稿 §2 S1。
> 交付：高阶板 `hs_bga` 生成器 + `examples/hs_bga/` 母本工程；pen_mb 及其证据/视频零改动。

## 1. 步骤完成情况

| 步骤 | 内容 | 结果 |
|---|---|---|
| S1-1 | `design.js` schema：`pcb.layers` / `stackup` / `respectBoardSize`、`nets[].diffPair/diffPositive/impedance/lengthGroup`、`expect.highspeed` 解析 + 校验 | 完成（`normalizeHighspeed` + `validateDesign` 新检查） |
| S1-2 | `pcb-preamble.js` 加 `makeMultilayer(lines, v)`（**未改 LINES**） | 完成 |
| S1-3 | `parts.js` 新增 `bgaPinNames()` / `bgaFootprint()` / `bgaSymbol()` | 完成 |
| S1-4 | `eprj3.js`：`buildFootprintDoc` 消费 `padType`/外扩；`pcbNetLine` + `ensurePcbNets` 写 `differentialName`/`isPositiveNet`/`equalLengthGroupName`；`ensurePcbDocument` 透传 layers/layerPhys | 完成 |
| S1-5 | `build.js`：`respectBoardSize` 开关（`declared size respected`） | 完成 |
| S1-6 | 新板生成器 `scripts/build_hs_bga_demo.js` → `examples/hs_bga/` | 完成 |
| S1-7 | 回归：`cases/` 104 passed / 25 skipped；pen_mb 重建一致 | 完成 |

## 2. 新板 `hs_bga` 事实（来自生成日志与实际文件）

- 原理图：**82 个元件 / 10 个 block / 3 页**（`POWER_USB`、`MCU_CLK`、`IO_MECH`）
- 显式导线 **392 段**、电源标志 **91 个**、net port **55 个**
- `validate: 0 errors, 0 warnings`；`lint 100/100`；`drc 100/100`（placed-only）
- `netcheck: OK — schematic ↔ PCB netlists match (328 pins)`
- 板框：**2800×2200 mil**（`declared size respected`）

### 2.1 层叠（6 层，1.6 mm）

- 启用铜层：`[(1,'Top Layer'),(2,'Bottom Layer'),(15,'Inner1'),(16,'Inner2'),(17,'Inner3'),(18,'Inner4')]`
- PCB 段 `LAYER_PHYS` 17 条：铜 1/2/15/16/17/18 + 介质 361/362/363/364/365 + 丝印/阻焊/钢网
- 叠层值（mil / Er）：`361: 13.5 / 4.3`、`362: 8 / 4.3`、`363: 8 / 4.3`、`364: 8 / 4.3`、`365: 16.434 / 4.5`，铜 1.37795；**总厚 62.99 mil = 1.6 mm**
- `RULE_TEMPLATE`: `JLCPCB Capability(6 Layers Board)`
- `AUTO_ROUTER.layers`: `[1, 15, 16, 17, 18, 2, 12]`

### 2.2 真实客户端复核（`s1_client_stackup.json`）

- `getTheNumberOfCopperLayers()` = **6**
- `getStackup()` 17 行，`totalThickness = 62.99 mil`，介质厚度/Er 与设计一致（客户端读取了我们写入的 LAYER_PHYS）

### 2.3 BGA 与 DFM

- U4 = STM32F446ZET6 `UFBGA144_P0P8`（12×12，pitch 31.5 mil，球径 15.7 mil）
- 焊盘统计：**144× ELLIPSE 15.7**（其余 73 个焊盘为其它器件）
- DFM：**25/25 success**；PCB17 BGA焊盘 `最小直径0.399mm / 到线∞`（标准 ≥0.2，标注为**多层板**）；SMT7 `最小0.800mm`（≥0.5）

### 2.4 高速声明（写入 NET 记录的字段）

- 差分对：`USB` → `USB_DP`(isPositiveNet=true) / `USB_DN`(false)，`differentialName='USB'`
- 等长组：`USB_HS`(USB_DP/USB_DN, ±5 mil)、`SDIO`(SD_CLK/CMD/D0..D3, ±20)、`QSPI`(CLK/CS/D0..D3, ±20)
- 共 14 条 NET 记录带 `differentialName` 或 `equalLengthGroupName`
- `expect.highspeed` 参考平面：`GND@layer15`、`3V3@layer18`

## 3. 源码改动清单（仅副本）

| 文件 | 改动 |
|---|---|
| `scripts/lib/design.js` | 头部注释 schema + `normalizeHighspeed()` + `validateDesign()` 新增 5 组校验 |
| `scripts/lib/pcb-preamble.js` | `makeMultilayer()` + `buildPcbPreamble()` 在 `layers>2` 时调用；导出 `makeMultilayer` |
| `scripts/lib/parts.js` | `BGA_ROW_LABELS`、`bgaPinNames`、`bgaFootprint`、`bgaSymbol`；导出 |
| `scripts/lib/eprj3.js` | `buildFootprintDoc`（S0 已改）之外新增：`pcbNetLine(net, ticket, meta)`、`ensurePcbNets(file, nets, netMeta)`、`ensurePcbDocument` 透传 layers/layerPhys |
| `scripts/build.js` | `ensurePcbDocument` 传 layers/layerPhys；`respectBoardSize`；NET 元数据 `hsMeta` 传入 `ensurePcbNets` |
| `scripts/build_hs_bga_demo.js` | **新增** 82 件板生成器 |
| `examples/hs_bga/` | **新增** 生成母本（7 文件，2.8 MB） |

## 4. 回归

- `pytest cases/ -q` → **104 passed, 25 skipped**（与改动前一致）
  - 期间发现 `test_no_secrets` 因 `evidence/hs_bga/p0/s01_layer_probe.md` 含个人路径被拒；已改为占位符 `<EDA_EXE>`，9 passed
- `build_pen_mb_demo.js` 重建 → 2 层、9 条 LAYER_PHYS、`JLCPCB Capability(Two Layers Board)`、0 条 NET 元数据 —— 与原始 pen_mb 一致（共享改动无副作用）

## 5. 与方案原稿的偏差说明（诚实记录）

1. 方案原稿提到 `node scripts/netlist.js --audit`：**该脚本在本副本中不存在**；等价校验是 build 内置 `netcheck`（已通过，328 pins match）。
2. BGA 球位表：**未**从 ST DS1069 抄录；`pinoutSource` 如实写为「演示用球位分配，非 DS1069 原表」。流片前须核对。
3. 方案原稿写「3 页原理图」——已达成（POWER_USB / MCU_CLK / IO_MECH）。
4. 方案原稿写「约 78 件」——实际 **82 件**（去耦 22 + 其余 60）。

## 6. 证据文件

| 文件 | 内容 |
|---|---|
| `s1_client_stackup.json` | 真实客户端读回的 6 层叠层（17 行、62.99 mil） |
| `s1_dfm_on_hs_bga.json` | 25 项 DFM 全量结果（含 BGA 两项） |
| `hs_bga_design.json` | 干跑输出的设计 JSON（可复现） |
| `../p0/*` | S0 探针报告与数据 |

## 7. 2026-12-19 S3 期间修订（TP 封装）

- 现象：真实客户端打开 `hs_bga` 并保存后，`TP1–TP4` 四个测试点元件的 `Footprint` 属性被清掉
  （共享的库模板 `TP0.5` 封装文档生成后被客户端重写时解绑）→ 离线焊盘数 328→324。
- 修复：生成器 `build_hs_bga_demo.js` 改为 inline 自绘测试点封装 `TP_0P5`（圆焊盘 19.685 mil），
  不再用库模板 `TP0.5`；重建 `examples/hs_bga/`（仍为 82 件 / 328 焊盘 / 43 网 / 3 页 / 6 层）。
- 复测：真实客户端保存后 Footprint 属性 104 条不变、焊盘 328 不变，TP1–TP4 均在几何中。
- 随之刷新：`hs_bga_design.json`、`s1_client_stackup.json`、`s1_dfm_on_hs_bga.json` 与 `../s2/*`
  （数值口径不变：6 铜层 / 62.99 mil / 144 球 / 43 网）。

## 8. 2026-12-19 二期修订：原理图模块分组框选 + 中文标注

- 生成器 `blocks` 的 `title` 改为「中文类型 + 英文代号」（如 `电源 POWER`），并补中文 `desc`；新增 `sheetNotes`（3 条页面注记）；
- 三页共 10 个模块框（原有机制，每块一个 RECT）、10 个中文标题、20 行中文说明、3 条页面注记；
- 证据：`../schematic/views/{POWER_USB,MCU_CLK,IO_MECH}.png`（真实 `lceda-pro` 渲染）、`../schematic/loop_report.json`（`moduleFrames`）、`../probes/api_dump.json`（API 枚举）；
- 布局变更带来的数字修改见 `../s3/s3_report.md` §8 与 `../s4/s4_report.md` §8。
