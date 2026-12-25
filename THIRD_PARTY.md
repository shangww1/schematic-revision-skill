# 第三方代码说明（vendored）

## `scripts/validate.js` + `scripts/lib/`

- **来源**：`easyeda-eprj3-skill`（作者：easyeda-eprj3-skill contributors）
- **许可**：MIT，全文见 `scripts/lib/LICENSE`
- **用途**：对 `.eprj3` 目录工程做**格式结构校验**（index 结构、容器记录、sheet 引用一致性、
  PCB 前导与 PAD_NET 引用等）。
- **为何随仓库分发**：该脚本原本只存在于个人 skill 安装目录（绝对路径），
  第三方克隆本仓库后无法复现结构校验门禁（P0-4）。因此按 MIT 条款原样收录，未做修改。
- **调用方式**：`node scripts/validate.js --dir <工程目录> --json`
- **边界**：它只做格式校验，**不是电气等价证明**；电气等价由真实 CLI 导出网表 + `netlist_diff` 判定。

## `scripts/build.js` + `templates/`（原样 vendored）

- **来源**：`easyeda-eprj3-skill` v2.2.7（<https://github.com/easyeda/easyeda-eprj3-skill>），MIT，全文见 `scripts/lib/LICENSE`
- **用途**：M3 案例板离线生成（`scripts/build_ina199_demo.js` 调用 `scripts/build.js` 从 design.json 生成 `.eprj3` 工程：原理图布局/连线 + PCB 摆放；**只摆放，不布线不铺铜**）。
- **为何随仓库分发**：第三方复现 M3（`pytest pcb_cases/test_pcb_m3_board.py`）需要离线造板，而本机 skill 目录是个人路径；原样收录使造板脚本不依赖个人环境。`scripts/lib/*` 早已按同许可 vendored（见上节）。
- **边界**：`--layout skill` 路径纯离线；`--layout client` 需 EDA 客户端，本项目不使用。`template/library` 只含无源/电源符号与 9 个常用封装预设（C0402/C0603/L0402/L0603/LED0603/R0402/R0603/SMA/TP0.5）；IC 符号/封装在 `scripts/build_ina199_demo.js` 里用 inline spec 定义（管脚来源见脚本注释与 `evidence/pcb/M3_FINDINGS.md`）。

## `rules/jlc-dfm-standards.json`（阈值表移植）

- **来源**：`easyeda/eext-jlc-order-dfm-checker`（嘉立创 EDA 官方开源 DFM 扩展）
  <https://github.com/easyeda/eext-jlc-order-dfm-checker>
  - 版本 `1.0.5`，commit `a384a0f42dcd9a2305ca348106b9cf03fba3ae67`，文件 `src/dfm/standards.ts`、`src/dfm/types.ts`（`SHARED_DFM_STANDARDS`）、`src/dfm/geometry.ts` 与 `src/index.ts` 几何 helper
- **许可**：Apache-2.0（保留出处与许可声明，未改数值）
- **用途**：`scripts/lib/dfm_check.js` 的工艺阈值与判定分段（板材 / 层数 / 尺寸 / 铜厚 / 线宽线距 / 过孔 / 槽孔 / SMT 等）直接取自该表；
  `resolveMinTrace` / `resolveOuterCopper` / `resolveViaSpec` / `resolveSlotWithCopper` / `normalizeEiaPackage` / `isPackageSmaller` 为原 TS 函数的等价 JS 实现；
  2026-12-15 补丁（M1 补丁）移植的 `pointToLineSegmentDistance` / `segmentToSegmentDistance` / `segmentToBoxDistance` / `padRectToSegClearanceMil` / `padOvalToSegClearanceMil` 等几何 helper 取自同仓库 `src/dfm/geometry.ts` 与 `src/index.ts`。
- **边界**：只移植了**阈值表**与**判定语义**；检查取数改为离线解析 `.epcb2`（原扩展是在线调 `eda.pcb_*`）。
  25/25 项已移植（M1 初版 18 项 + 2026-12-15 补丁 7 项），`evidence/pcb/M1/dfm_before.json` 无 skip。

## 公开资料启发（仅思路参考，无代码/数据/权重复制）

以下项目/页面仅通过公开 README、文档或发布页**阅读其做法与结论**，用于本轮方案设计（规格门、typed actions、附加几何检查、多模型口径、小基准设计等）。**本仓库没有克隆、下载、复制或改写其中任何代码、数据、权重或实现细节**；仓库内不存在来自这些项目的文件。

| 来源 | 性质 | 借鉴到本项目的思路（仅思路） |
|---|---|---|
| `zhoushoujianwork/easyeda-agent`（GitHub 公开 README） | 开源项目（仅读 README） | typed actions、写前校验/写后回读、官方 DRC 之外的碎线/斜线/穿器件检查（→ 阶段 3） |
| `claynicholson/copper-kicad-mcp`（GitHub 公开 README） | 开源项目（仅读 README） | 按网名连接引脚而非按坐标（→ 阶段 1 移动后重连） |
| `copperheadhq/copperhead`（GitHub 公开 README） | 开源项目（仅读 README） | spec-gated + verification-gated、决策日志、失败回滚（→ 阶段 2） |
| `gjjjjjjjjjy/easyboard`（GitHub 公开 README） | 开源项目（仅读 README） | 规格单一真相源、每步运行记录、跨轮 findings（→ 阶段 2/3） |
| `MiniMax-AI/Chip-First-Exam`（GitHub 公开 README + 发布页） | 官方开源基准（仅读 README） | 公开题 + 隐藏检查 + 离线沙箱 + 确定性判分 + 防污染 canary + 双许可（→ 阶段 5 可选小基准） |
| `minimax.io/blog/m4` 与 MiniMax 10x Team 官方发布页 | 官方发布页（仅读） | 结构化接口而非视觉点击、生成后强制回读、可验证奖励、评测口径（→ 阶段 1/2 回读与判分） |
| OpenAI 官方工程文章与 BenchCAD 2.0 介绍页 | 官方页面（仅读） | "生成越廉价，验证越值钱"、程序化判分基准（→ 阶段 2/4 证据口径） |
| `Oarf203/Reda`（GitHub 公开页面） | 仅读公开 README/docs | 仅作对比参考；其 CABA/忙碌海狸草案经评审**不进入本项目路径**（仅只读浏览公开页面，未克隆） |

> 记录时间：2026-12-22。若后续新增任何参考来源，须在此登记并写明"仅思路"或"vendored（附许可原文）"。
>
> 阶段 5 补充（2026-12-25）：`eval/` 的 canary 与双许可（CC BY 4.0 + MIT）**仅为结构思路借鉴**，`eval/` 全部题面/判分代码/快照派生文件与 canary 字符串（`eval/canary.txt`）均为本项目原创生成，未复制 `Chip-First-Exam` 或任何第三方的代码、题目、数据、canary 或许可证文件。

## 不属于第三方代码的部分

`src/`、`cases/`、`eval/`、`evidence/`、`skills/`、`README.md`、`ACCEPTANCE.md` 均为本项目原创实现。
