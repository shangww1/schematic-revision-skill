# `hs_bga` 高阶板证据索引（口径 B）

> 本目录只放**真实生成/真实 EDA 跑出**的证据，禁止手工伪造。
> 全树哈希清单：`MANIFEST.sha256.json`（`python scripts/hs_bga_evidence_manifest.py --verify` 可复核）；
> 权威事实表：`facts.json`（对外文档「口径 B」数字须与它一致，`cases/test_numbers_consistency.py` 守卫）。
> 冻结的 `pen_mb` 证据与 B01–B14 视频不在此目录、未被修改（冻结校验见 `s4/frozen_check.json`）。

## 1. 与计划草案的目录映射（如实记录偏差）

计划草案写的是 `schematic/`、`pcb/S0|M2|M4|M5|M6/`、`cost/`；实际按实施阶段落盘为：

| 阶段 | 实际目录 | 内容（对应计划条目） |
|---|---|---|
| S0 可行性探针 | `p0/` | 6 层探针、144 球 BGA 探针、JUNCTION 探针、GO/NO-GO 报告（计划 `pcb/S0`） |
| S1 生成器与新板 | `s1/` | 设计 JSON、客户端叠层读回、DFM 25 项、S1 报告 |
| S2 高速能力 | `s2/` | 阻抗/差分/等长/参考平面/串扰五份报告 + 约束样本 + S2 报告（计划 `pcb/M2` 的约束与度量） |
| S3 PCB 闭环 | `pcb/commit/`、`pcb/rollback/`、`pcb/m5/` | 真实自动布线 COMMIT 证据、强制回滚 P7 证据、M5 六层制造一致性（计划 `pcb/M4`、`M5`） |
| S4 原理图闭环 | `schematic/` | 真实 `lceda-pro` 打开/导出/校验/保存/读回闭环（81 件 / 328 引脚 / 45 网 / 3 页） |
| S4 收尾 | `s4/` | 全量回归报告、冻结校验、S4 报告 |
| S6 成本模型 | `cost/` | `cost_model.json` + `cost_report.md`（AI 直接成本 `C_llm + C_compute`，单价标注为假设） |
| 阶段 4 样片 | `s5/` | B15–B21 分镜（`storyboard.md`）、口播/字幕文案（`copy.json`）、数字映射（`facts_field_map.json`）、静态证据页（`pages/B15..B21.html`）、抽帧核对（`frame_check.json`）；mp4 成品在仓库外 `录制素材/hs_bga/`（`.gitignore` 忽略，不入库） |

## 2. 权威数字（`facts.json` 摘要）

- 设计：**81 元件 / 328 引脚 / 3 页**（`POWER_USB`、`MCU_CLK`、`IO_MECH`）/ 板框 2800×2200 mil / **6 铜层**
- BGA：`U4` STM32F446ZEJ6 UFBGA144（10×10 mm / 0.8 mm，ST 官方球位，88 个未用球 NC），**144 球**（12×12，pitch 31.5 mil，球径 15.7 mil，ELLIPSE）；`U5` 为真实 USBLC6-2SC6（SOT-23-6）
- 叠层：6 层 1.6 mm（总厚 **62.99 mil**），`LAYER_PHYS` 17 条，`AUTO_ROUTER.layers=[1,15,16,17,18,2,12]`
- 真实网表（`schematic/loop_report.json`）：**81 元件 / 45 网 / 328 引脚**，before 与 readback 哈希相等
- 高速声明（`s2/summary.json`）：12 单端阻抗目标 / 2 差分对（USB、USB_CONN）/ 3 等长组 / 2 参考平面 / 0 串扰对；档位 **`declared only`**（无铺铜）
- PCB 真实闭环（`pcb/commit/pcb_run_report.json`）：**`verdict=COMMIT`**，P5 布通率 **11/14 = 78.57%**（余 `SD_D0`、`SD_D1` 部分段），P6 网表 digest 相等且 DRC 46→38（D004 45→37、D006 1→1），P10 DFM error 2→1（BGA 项 success），落盘 `persisted=true`；审查器 R3 去耦 **pass（0 违例）**
- 布局与原理图标注（2026-12-20 真实器件/球位批次）：去耦 20 对（C6–C23 3V3 / C32 / C33）到 U4 最近焊盘 **39–196.4 mil**，全部 ≤200，告警 0；0 个器件重叠；最小焊盘边距 110.2 mil；原理图 3 页 **10 个模块框 / 10 个中文标题 / 19 行中文说明 / 3 条页面注记**（真实客户端截图 `schematic/views/{POWER_USB,MCU_CLK,IO_MECH}.png`）；重合度量 `scripts/sch_layout_metrics.py`：TT/TB/TW/WB/BB/PT/PX/LA/LO/越框 全 0，可见电源文本标签 0
- 回滚（`pcb/rollback/pcb_run_report.json`）：**`verdict=ROLLBACK`**、`P7 passed=true`，字节 sha256 / 语义指纹 / 叠层摘要均回到 before
- 制造一致性（`pcb/m5/`）：L1–L4 **PASS**，`layerCount=6`，内层 15–18 有 Gerber 且非空；负对照 **17/17**
- 附加几何检查（`pcb/extra_checks.json`，阶段 3，**warn-only、不参与 P6 门**）：碎线 0 / 长斜线 0 / 盘中孔 0 / 板边距 0；穿器件 7、T 分叉 5（仅告警，如实记录）

## 3. 证据清单

| 文件 | 含义 |
|---|---|
| `facts.json` | 权威事实表（数字单一来源） |
| `p0/probe_report.md` | S0 探针 + GO/NO-GO 门（6 层可行、144 球可行、JUNCTION 降级为导线+标签） |
| `p0/s01_*.json`、`s02_*.json`、`s03_junction_probe.md` | 三项探针原始数据 |
| `s1/hs_bga_design.json` | 生成器干跑设计 JSON（81 件 / 3 页 / 6 层） |
| `s1/s1_client_stackup.json` | 真实客户端 `getTheNumberOfCopperLayers()=6`、`getStackup()` 17 行总厚 62.99 mil |
| `s1/s1_dfm_on_hs_bga.json` | 25 项 DFM 全量结果（BGA 两项 success） |
| `s1/s1_report.md` | S1 报告（含 §7 TP 封装修订记录） |
| `s2/{impedance_report,diff_pair_report,length_match,reference_plane,crosstalk}.json` | 五份高速度量报告（`declared only`） |
| `s2/constraints_sample.json`、`translation_sample.json`、`summary.json`、`s2_report.md` | 约束样本 / 翻译样本 / 汇总 / S2 报告 |
| `s3/s3_report.md` | S3 报告（流程、偏差、遗留） |
| `schematic/loop_report.json` | **真实 CLI** 原理图闭环总报告（3 页、81 件、328 引脚、45 网、哈希相等、结构 0/0、会话已关闭） |
| `schematic/netlist_before.json`、`netlist_readback.json` | 真实导出的 before / 保存后读回网表（节点/网络为 EDA 原文） |
| `schematic/save_probe.json`、`schematic/logs/` | 保存探针与逐次 CLI 调用日志（已脱敏，`<REPO>` 占位符） |
| `pcb/commit/` | 真实自动布线 COMMIT 全量证据（`pcb_run_report.json`、`fanout_plan.json`、`before/after.epcb2.gz`、`netlist_*`、`drc_*`、`dfm_*`、`review_*`、`disk_persistence.json`、`MANIFEST.sha256.json`、`logs/`） |
| `pcb/rollback/` | 强制回滚取证（`verdict=ROLLBACK`、`rollback.json`、`P7` 叠层摘要、`pcb_run_report.json`、`MANIFEST.sha256.json`） |
| `pcb/m5/` | 制造数据导出（`manufacture/gerber.zip` 等）与 L1–L4 校验、17 例负对照、`MANIFEST.sha256.json` |
| `s4/regression_report.json` | `cases/` + `pcb_cases/` 全量回归结果 |
| `s4/frozen_check.json` | `pen_mb` 母本/证据与 B01–B14 视频冻结校验（sha256 / mtime） |
| `s4/s4_report.md` | S4 报告（含 2026-12-19 原理图标注 + PCB 重排整改记录） |
| `schematic/views/POWER_USB.png` 等 3 张 | 真实 `lceda-pro` 渲染的三页原理图（含模块框 + 中文标题/说明 + 页面注记） |
| `pcb/layout_check.json` | 新布局量化检查（重叠、边距、去耦距离、关键器件到 U4 距离） |
| `pcb/extra_checks.json` | 阶段 3 附加几何检查（碎线/长斜线/T 分叉/穿器件/盘中孔/板边距；阈值取 board-profile 的 extra_checks；warn-only，不参与 P6 门） |
| `s5/storyboard.md`、`s5/copy.json`、`s5/facts_field_map.json` | 阶段 4 分镜稿（数字读自 `facts.json`，每段数字 token 可回到 facts 字段）、口播/字幕文案（与代码分离，改文案只改此 JSON）、分镜→facts 字段映射 |
| `s5/frame_check.json` | 7 段样片录制记录（mp4 相对文件名、时长、1920×1280、三帧抽帧核对；不含本机绝对路径） |
| `s5/pages/B15..B21.html` | 深底静态证据页（步骤自动高亮 + 底部字幕条 + 页脚话题标签 `#嘉立创EDA AI生态热身赛`）；由 `scripts/s5_build_pages.py` 确定性生成，`--check` 可复核（不入 MANIFEST） |
| `probes/api_dump.json` | 客户端 `eda.*` 全量 API 枚举（确认存在 `sch_PrimitiveRectangle/Text.create`、`sch_ManufactureData.getPngFile`） |
| `cost/cost_model.json`、`cost/cost_report.md` | S6 成本模型：实测算力 136.27 s、LLM 0 次；基准/高假设两档 + 敏感性分析（单价为假设，非报价） |

## 4. 重跑方式

```bash
# 全树哈希校验（只读）
python scripts/hs_bga_evidence_manifest.py --verify

# 离线证据 / 事实（无需 EDA）
pytest cases/test_hs_bga_loop.py cases/test_hs_bga_s3.py cases/test_hs_bga_highspeed.py -q
node scripts/highspeed_report.js --pcb examples/hs_bga/pcb/PCB1.epcb2 \
     --design evidence/hs_bga/s1/hs_bga_design.json --out evidence/hs_bga/s2

# 阶段 4 B15–B21 样片（先生成静态页，再 Chrome kiosk + ffmpeg 抓帧；输出 录制素材/hs_bga/）
python scripts/s5_build_pages.py            # 生成 storyboard / copy / facts_field_map / pages/*.html
python scripts/s5_build_pages.py --check    # 确定性复核
python scripts/s5_record.py --only B17      # 单段重录（全部 7 段省略 --only）

# 真实 CLI 原理图闭环（会重写 schematic/ 证据）
RUN_REAL_CLI=1 LCEDA_PRO_EXE="<EDA_EXE>" pytest cases/test_hs_bga_loop.py::test_real_cli_schematic_loop -q

# 真实 PCB 闭环（COMMIT / 回滚）与 M5（重跑会覆盖 pcb/ 证据）
python -c "..."  # 入口：src/pcb_orchestrator.run_pcb_route(profile='rules/board-profile.hs_bga.json')
RUN_REAL_CLI_PCB=1 pytest pcb_cases/test_pcb_m5_mfg.py -q
```

## 5. 诚实边界（未声称的能力）

- 自动铺铜（GND/3V3 平面）未落地：R1/R2 为 skip，P10 的 D006 恒为 1 条 warn；高速五报告为 `declared only`。
- 关键网布通率 **78.57%**（不是全板 100%）；`SD_D0` 2/3、`SD_D1` 1/3 未全通；P5 只要求 `rate>0` 且目标网 present。
- BGA 入口缩颈线宽 3.75 mil（0.095 mm）属工艺折衷，R5 阈值如实标 `router-measured`。
- 层约束未能在引擎层生效：`engineConfig.layers[].dir` 仅接受 H/V/null（`ANY` 被拒），三层列表只是方向提示而非白名单；`LAYER.layerType=PLANE` 被布线器拒绝（"top and bottom layer must be signal layers"）；因此布线仍可能用到 L18（本轮 2 段），L15 本轮未用（0 段）；见 `s4/s4_report.md` §D。
- M5 未实际下单/打板；L3 只比孔数+孔径，不逐孔比坐标。
- 视频 B15–B21 已出**工具样片**（静态证据页 + Chrome kiosk 抓帧，数字读自 `facts.json`，非实时操作录屏；7 段 mp4 存 `录制素材/hs_bga/`，不入库；分镜与抽帧核对见 `s5/storyboard.md`、`s5/frame_check.json`）；`cost/` 属 S6（已生成 `cost_model.json` / `cost_report.md`：AI 直接成本口径，基准 ¥0.114 / 高假设 ¥1.136，不含 EDA 授权与人工工时）。
