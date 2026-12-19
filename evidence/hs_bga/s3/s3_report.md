# S3 实施报告：高阶板 `hs_bga` PCB 阶段适配与真实闭环

> 日期：2026-12-19；对象：`examples/hs_bga/`（6 铜层 / 144 球 UFBGA / 82 件 / 43 网 / 328 焊盘）
> 证据：`evidence/hs_bga/pcb/{commit,rollback,m5}/`；测试：`cases/test_hs_bga_s3.py`、`pcb_cases/test_pcb_m5_mfg.py`
> 客户端：真实 `lceda-pro`（`<EDA_EXE>`）；全程只改工作副本，`examples/hs_bga` 母本只读。

---

## 1. 结论一览

| 步骤 | 验收项 | 结果 |
|---|---|---|
| **S3-1** 编排配置驱动 | 关键网/线宽/规则/超时/期望由 `rules/board-profile.hs_bga.json` 提供；状态机 17 状态 | ✅ COMMIT 16 态（无 ROLLBACK），ROLLBACK 17 态齐全 |
| **S3-2** BGA 扇出 | 144 球网格重建 + 内圈 6 关键球 dog-bone 短桩+过孔 | ✅ `fanout_plan.json`：8/8 关键网可逃逸；注入后布通率 **57.14% → 78.57%**（8/14 → 11/14） |
| **S3-3** 门禁升级 | P5 铜层数==6 且 U4 焊盘==144；P6 焊盘 328 不丢；P7 叠层摘要；P10 DFM BGA 项 | ✅ P5/P6/P10 全过；P7 强制回滚过 |
| **S3-4** M5 六层参数化 | 内层 Gerber `.G1..G4` + `InnerLayerN` 头解析；层数由 layers.json 派生 | ✅ L1–L4 全过，`layerCount=6`，内层 15–18 在 expected/present 集合内；负对照 17/17 |
| **S3-5** 规则配置化 | `rules/pcb-rules.hs_bga.json`（R1 高速网清单、R3 去耦配对、R4 空组、R5 阈值）；DFM 参数由规则文件 `board` 段驱动 | ✅ R5 pass（0 违例）；R3 24 条真实去耦距离告警（已知布局缺陷，见 §6） |
| **S3-6** 回滚护栏 | 内层 `use` 标志破坏 → 叠层摘要变 → P7 拦；字节级恢复后 sha+叠层摘要相等 → P7 过 | ✅ 真实强制回滚 `P7 passed=true`；离线用例 `test_p7_stackup_digest_and_inner_layer_damage` |
| **S3-7** 真实闭环 | `run_pcb_route(profile=board-profile.hs_bga.json)` | ✅ **`verdict=COMMIT`**，P5/P6/P10 全过（耗时 48.9 s） |

回归：`pytest cases/` → **125 passed / 25 skipped**（原 115 + S3 新增 10）。

---

## 2. 真实闭环 COMMIT 运行（`pcb/commit/`）

- 入口：`run_pcb_route(bridge, work_copy, None, evidence_dir=evidence/hs_bga/pcb/commit, profile=rules/board-profile.hs_bga.json)`
- 关键网（8）：`USB_DP, USB_DN, SD_CLK, SD_CMD, SD_D0, SD_D1, QSPI_CLK, QSPI_CS`（类 `HS_KEY`，8 mil，priority 60）
- 状态序列（16）：FANOUT → LOAD → PROPS → BEFORE → OPEN → GROUP → START → POLL → COMMIT → SAVE → VERIFY_DISK → REVIEW → POSTCHECK → EVAL → EVIDENCE → CLEANUP（均 ok）

| 判据 | 实测 |
|---|---|
| P5 | `jobState=completed, partial=false`；离线布通率 **11/14 = 78.57%**（未布通 `QSPI_CS` 1/2、`SD_D0` 1/3）；目标网全部 present；`copperLayers=6`、`U4 pads=144` |
| P6 | 焊盘级网表 digest **before==after**；焊盘 328→328（BGA 144）；DRC 总数 **44 → 36**（D004 43→35，D006 1→1；`blockingDelta={}`、`warnDelta={}`） |
| P10 | 25 项 DFM：error 2→1、violations 148→0；BGA 项 17：`success`，`最小直径0.399mm / 最小到线0.124mm`（≥0.09mm 多层沉金标准） |
| 落盘 | `disk_persistence.persisted=true, stable=true`；tracks 6→83；crossCheck 在线 89 线 vs 离线 83 段（口径差，只记录不作门） |
| 扇出注入 | 6 短桩（5 mil）+ 6 过孔（20/12 mil）；before 已含扇出铜（`tracks=6`） |

## 3. 强制回滚（`pcb/rollback/`）

- `verdict=ROLLBACK, forcedRollback=true`；P5/P6/P10 同样全过；`rollback.json`：`method=byte-level restore, sha_equal=true, semantic_equal=true`
- P7：`passed=true`；`fileShaBefore == fileShaAfter`；`stackupShaBefore == stackupShaAfter`（叠层摘要纳入比对）
- 另外 `eda_readback.json` 记恢复后另开会话读回的旁证（不作 P7 门）。

## 4. 过程中发现并修复的三个真实问题

| # | 问题 | 根因 | 修复 |
|---|---|---|---|
| 1 | 真实客户端保存后 TP1–TP4 焊盘丢失（328→324），P6 判不过 | 库模板 `TP0.5` 生成的 footprint 文档在客户端重写时被解绑，4 个测试点 `Footprint` 属性被清空 | `build_hs_bga_demo.js` 改 inline 自绘 `TP_0P5`（圆焊盘 19.685 mil）；重建母本并复测保存后仍 328 焊盘 / 104 条 Footprint 属性（S1 报告 §7） |
| 2 | BGA 区域 D001 间距告警 26 条（3.75mil 走线贴着球） | `drc.js` 对 ELLIPSE 圆焊盘仍按外接正方形算间距，系统性高估 ~3.2 mil | 圆焊盘（ELLIPSE 且宽高相等）的 track↔pad / via↔pad / pad↔pad 改按圆心距离−半径；布线后板 D001 0 条 |
| 3 | DFM 第 17 项把同网出线判成 BGA 焊盘到线 0.050mm 违规 | `dfm_check.js checkBgaPad` 未豁免同网走线（与 DRC D001 的 `a.net===b.net` 豁免不一致） | 同网 track 跳过该检查；修复后项 17 `success`（0.124mm） |

## 5. 与方案原稿的偏差（如实记录）

1. **布通率不是 100%**：8 关键网 14 段 required 中 11 段布通（78.57%），`QSPI_CS` 与 `SD_D0` 仍有 1 段未布通；P5 只要求 `rate>0` 且目标网 present。原计划"关键网缩 8 个"已采用，未再缩。
2. **BGA 焊盘入口线宽 3.75 mil**：EDA 自动布线器在 BGA 逃逸段使用 3.75 mil（0.095mm）—— 位于 JLC 6 层高级工艺 0.09mm 以内、但低于标准工艺 0.1mm。`rules/pcb-rules.hs_bga.json` 的 R5 `min_track_mil` 设为 3.75 并注明 `router-measured`；报告中如实列为**工艺折衷**，不是"任意 8 mil 走线"。
3. **R3 去耦距离 24 条 fail**：22 颗去耦电容到 U4 最近焊盘 157–512 mil，超过 200 mil 阈值（warn 级，不阻断门禁）；属 S1 布局遗留，需在 S4 或后续布局迭代改进。
4. **R1/R2 skip**：当前无铺铜（GND/3V3 平面未铺），环路面积与回流连续性无法判定；R4 无分流采样组（not-applicable）。
5. **R2 在规则文件中预留** GND@L2(Inner1) / 3V3@L5(Inner4) 叠层约定，但本轮未铺铜，未验证平面。

## 6. 代码改动清单

| 文件 | 改动 |
|---|---|
| `src/pcb_orchestrator.py` | 去 INA199 硬编码：`load_profile / resolve_key_nets / props_from_key_nets(layers,profile) / board_facts / bga_fanout_plan / _inject_fanout / board_dfm_config`；状态机加 FANOUT、POSTCHECK；`evaluate_p5/p6/p7/p10` 增可选 `facts/expect`、叠层摘要判据；进母本保护（拒绝向 `examples/` 注入）；默认 timeout 1800s / poll 5s |
| `scripts/pcb_bga_fanout_plan.js`（新） | 确定性 BGA 逃逸计划 + `--inject`（短桩 LINE + VIA 记录） |
| `scripts/pcb_pad_netlist.js` | 增 `stackupSha256`（启用铜层 + LAYER_PHYS 规范化摘要） |
| `scripts/lib/drc.js` | 圆焊盘按圆算间距 |
| `scripts/lib/dfm_check.js` | BGA 焊盘到线检查豁免同网 track |
| `src/pcb_mfg_validate.py` | 内层 Gerber 扩展名/头映射；L2 期望层含启用内层 SIGNAL；内层必需非空；负对照 +4（17 例） |
| `src/pcb_mfg.py` | `layerCount` 由在线 layers 派生 |
| `rules/board-profile.hs_bga.json`（新） | 关键网 8、fanout inject、expect（6 层 / 328 焊盘 / U4=144 / DFM 项 17）、timeout 1800s |
| `rules/pcb-rules.hs_bga.json`（新） | 6 层板规则：R1 high_dit 高速网、R3 去耦配对、R4 空、R5 3.94/3.75 |
| `scripts/build_hs_bga_demo.js` | TP 改 inline 自绘封装 `TP_0P5`；重建 `examples/hs_bga` 与 S1/S2 证据 |
| `cases/test_hs_bga_s3.py`（新） | 10 项 S3 验收测试 |
| `pcb_cases/test_pcb_m5_mfg.py` | 负对照计数 13→17，含 6 层基线/缺内层/内层空/内层头错 |

## 7. 遗留与建议

- 未布通 2 段（`QSPI_CS`、`SD_D0`）：可在 S4 优化扇出方向/关键网顺序或换更高优化档重试；当前证据如实保留。
- 去耦布局 24 条 R3 告警：建议把 C6–C27 移近 U4 四周（BGA 边缘 150–250 mil 内）后再跑一轮。
- 铺铜（GND/3V3 平面）未做：R1/R2 无法评估、P10 的 D006 恒为 1 条 warn；属 P1 增强项。

---

## 8. 2026-12-19 二期整改（原理图模块标注 + PCB 布局重排）

> 详细记录见 `evidence/hs_bga/s4/s4_report.md` §D；权威数字 `facts.json`。下面 §1–§7 为 S3 首次闭环记录（保留历史），以下为整改后的现状数字。

### 8.1 原理图模块分组框选与中文标注（真实客户端渲染 + 保存后保留）

- 三页共 **10 个模块框**（RECT，zIndex≥90）：`电源 POWER`、`USB 接口 USB`、`主控 MCU`、`时钟 CLOCK`、`QSPI 闪存 QSPI`、`去耦电容 DECOUP`、`SD 卡接口 SDIO`、`调试与交互 DEBUG`、`模拟采集 ADC`、`机械与测试点 MECH`；
- 每框左上为中文标题 + 英文代号（fontSize 14），标题下方为中文说明（fontSize 9，按框宽自动折行，共 19 行）；每页底部有 1 条「注：…」页面注记（fontSize 10，共 3 条）；
- 真实 `lceda-pro` 打开/保存/读回后这些 RECT/TEXT 记录均保留（`schematic/loop_report.json` 的 `moduleFrames`：frames=10 / titles=10 / descLines=20 / notes=3）；
- 真实客户端渲染截图：`schematic/views/POWER_USB.png`、`MCU_CLK.png`、`IO_MECH.png`（`sch_ManufactureData.getPngFile` 导出）。

### 8.2 PCB 布局重排（去耦环 + 信号就近）

| 指标 | 整改前（S3 首跑） | 整改后（二期） |
|---|---|---|
| 去耦 24 对到 U4 距离 | 157–512 mil，**24 条 >200**（R3 fail） | **39.9–198.8 mil，0 条 >200**（R3 pass）；中位 154.9 |
| 器件 bbox 重叠 | 0 | 0 |
| 焊盘到板框最小边距 | 120 mil | 110.2 mil（TP1） |
| 工艺器件就近：R3/R4 到 U4 最近焊盘 | ~1240 mil | **97 / 98 mil** |
| Y1 25MHz / Y2 32.768kHz 到 U4 | 702 / 577 mil | **232 / 177 mil** |
| 内置 DRC（build，placed-only） | 100/100 | 100/100 |
| 布局验算证据 | — | `pcb/layout_check.json` |

布局验算脚本：`node scripts/pcb_layout_check.js --pcb examples/hs_bga/pcb/PCB1.epcb2 --rules rules/pcb-rules.hs_bga.json`。

### 8.3 重排后的真实 PCB 闭环（新证据覆盖 `pcb/commit`、`pcb/rollback`、`pcb/m5`）

| 判据 | 实测（2026-12-19 22:18 运行） |
|---|---|
| P5 | `COMMIT`，关键网 8 网 14 段 required 布通 **11/14 = 78.57%**（`SD_D0` 2/3、`SD_D1` 1/3 未全通）；`copperLayers=6`、`U4=144`、`pads=328` |
| P6 | 网表 digest 相等；DRC 44 → 37（D004 43→36、D006 1→1）；阻断/告警均无新增 |
| P7 | 强制回滚 `ROLLBACK`，`P7 passed`，字节 sha256 / 语义 / 叠层摘要相等 |
| P10 | DFM error 2→1、violations 148→0；BGA 项 17 `success`（最小到线 0.125 mm） |
| R3 | **pass**（24 对全部 ≤200 mil） |
| 落盘 | `persisted=true`，tracks 6 → 97，vias 12 |
| M5 | L1–L4 **PASS**，`layerCount=6`，负对照 17/17 |

### 8.4 层约束（C1）实测结论（如实记录未达成项）

- 目标是禁止信号走 L15(GND 预留) / L18(3V3 预留)。三次真实试验：
  1. `engineConfig.layers=[{id:1},{id:16},{id:17},{id:2}]`（dir=null）：被客户端接受，但 **L18 仍被走了 2 段**（`SD_CLK`）→ 该字段只是允许层/方向提示，不是白名单；
  2. `dir:"ANY"`：被拒 `INVALID_PARAM`（只接受 `'H'`/`'V'`/null）→ `pcb_orchestrator.props_from_key_nets` 已改为 null；
  3. 把 L15/L18 的 `LAYER.layerType` 改为 `PLANE`（内电层）：真实客户端拒绝布线（`"top and bottom layer must be signal layers"`）。
- 结论：当前客户端引擎不支持"禁止某些信号层走线"；本轮 COMMIT 的层分布：L1 87 段 / L2 2 / L16 2 / L17 4 / **L18 2 段** / L15 0 段。**未达"L15/L18 零信号"目标，如实记录**。
- 等长/差分：重排后 `SD_CMD`、`QSPI_CLK`、`USB_DP`、`USB_DN` 等布通但等长容限（±5 / ±20 mil）未达标，仍如实标"未达"；详见 `s2/length_match.json` 与 `pcb/commit/route_rate_after.json`。
