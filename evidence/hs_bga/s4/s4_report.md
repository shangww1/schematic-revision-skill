# S4 实施报告：证据、测试与文档收尾

> 日期：2026-12-19；对象：`hs_bga` 高阶板（6 铜层 / 144 球 UFBGA / 82 元件 / 43 网 / 328 引脚）。
> 依赖：S3 已完成（真实 PCB 闭环 COMMIT + 回滚 + M5 六层）；pen_mb 母本/证据/B01–B14 视频冻结。
> 产出：`evidence/hs_bga/`（含 `schematic/` 真实闭环、`facts.json`、`MANIFEST.sha256.json`、`s4/`）、新增测试与守卫、四份文档双口径、全量回归与冻结校验。

## 1. 步骤完成情况

| 步骤 | 内容 | 结果 |
|---|---|---|
| **S4-1** 证据目录落地 | `evidence/hs_bga/` 索引 `README.md` + 权威事实 `facts.json` + 全树哈希 `MANIFEST.sha256.json`（脚本可复核，138 项）；新增 `schematic/` 真实 CLI 原理图闭环证据；`cost/` 说明（S6 尚未开始） | ✅ `python scripts/hs_bga_evidence_manifest.py --verify` 通过（138 文件 sha256/大小一致） |
| **S4-2** 测试与守卫 | 新增 `cases/test_hs_bga_loop.py`（离线 4 + 真实门 1）、`cases/test_multilayer_preamble.py`（5）、`pcb_cases/test_mfg_6layer.py`（5）；扩展 `cases/test_numbers_consistency.py`（+3：facts 冻结与证据一致、双口径隔离、历史样例标注） | ✅ 全部通过；pen_mb 的 `(24,16,77)` 断言原样保留 |
| **S4-3** 文档双口径 | `README.md` / `ACCEPTANCE.md` / `skills/SKILL.md` / `evidence/README.md` 各加「口径 A」与「口径 B」两节；`evidence/cross_model.md`、`evidence/VIDEO_SCRIPT_G18.md` 开头标「历史样例」 | ✅ 守卫测试无串用；`78 件` 旧草案数已清零（实际 **82 件**） |
| **S4-4** 全量回归 | 完整 `cases/` + `pcb_cases/`；冻结项校验 `scripts/check_frozen.py` → `s4/frozen_check.json` | ✅ `cases/` **137 passed / 26 skipped**；`pcb_cases/` **137 passed / 17 skipped**；冻结校验 **PASS** |

## 2. S4-1 证据目录（`evidence/hs_bga/`）

- 索引：`README.md`（阶段↔目录映射、权威数字、证据清单、重跑命令、诚实边界）。
- 权威事实：`facts.json`（对外「口径 B」数字唯一来源，守卫测试逐项核对）。
- 哈希清单：`MANIFEST.sha256.json`（`schema=hs-bga-evidence-manifest/1`，覆盖除自身与两份运行记录（`s4/regression_report.json`、`s4/frozen_check.json`）外的全部证据文件：sha256 / size / mtime；共 138 项）。
- **`schematic/` 真实 CLI 闭环**（2026-12-19，真实 `lceda-pro`）：
  - 3 页原理图 `IO_MECH` / `MCU_CLK` / `POWER_USB`；真实导出 **82 元件 / 43 网 / 328 引脚**；
  - before 与保存后 readback 网表 canonical hash 相等（`0005c965…`）；
  - 结构校验 before/after 均 `0 errors / 0 warnings`；
  - 保存后 PCB 侧焊盘 **328**（`TP1–TP4` 不再丢失）、`Footprint` 属性 **104** 条、`padType=TEST` 0 条；
  - 会话正常关闭且无 alive 泄漏；日志已脱敏（`<REPO>` 占位符）。
- `cost/README.md`：说明 S6 成本模型产出位置与"单价必须标注假设"红线（当前无任何成本数字）。
- 目录映射偏差：计划草案的 `pcb/S0|M2|M4|M5|M6/` 实际按实施阶段落盘为 `p0/`、`s1/`、`s2/`、`pcb/{commit,rollback,m5}/`（详见 `evidence/hs_bga/README.md` §1），不重复搬运大文件。

## 3. S4-2 新增测试与守卫

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `cases/test_hs_bga_loop.py` | 5（离线 4 + 真实门 1） | 设计事实 82/328/144/3 页/6 层；6 层叠层摘要与 DRC；MANIFEST 全树校验；facts ↔ 证据一致；`RUN_REAL_CLI=1` 时真实 CLI 闭环并落证 `schematic/` |
| `cases/test_multilayer_preamble.py` | 5 | `makeMultilayer` 导出与 2 层不变；6 层 LAYER 15–18 / 模板 / AUTO_ROUTER 层表 / 17 条 LAYER_PHYS；叠层覆盖与 4 层；非法层数原样返回；`examples/hs_bga` 实际生成物一致性 |
| `pcb_cases/test_mfg_6layer.py` | 5 | 6 层合法夹具 PASS 且 `layerCount=6`；特殊非铜层不误判；`.G1..G4` 扩展名与 `InnerLayerN` 头映射；6 层负对照（缺/空/头错/禁用后仍出层）；禁用内层 → 层数收缩；真实 `m5/manufacture/gerber.zip` 独立重解析重算 L2 |
| `cases/test_numbers_consistency.py`（扩展） | +3 | `facts.json` 冻结并与 schematic/pcb/m5 证据一致；四份文档口径 A/B 必含词与禁串词；历史样例标注且 176 / 759→763 原数保留 |

兼容性修正（针对 S2/S3 已变更的契约，不弱化语义）：
- `pcb_cases/test_pcb_m2_translate.py`：`declared_only` 行不要求 `present=True`（旧 M2 夹具无高速声明字段，S2-3 已把新字段归 `declared_only`）。
- `pcb_cases/test_pcb_m4_offline.py::test_run_pcb_route_dry_run`：默认关键网不再硬编码 INA199，改为显式传 `key_nets` 验证原期望，并新增"无 profile 时通用兜底 8 网"断言。

## 4. S4-3 文档双口径

- 四份文档（`README.md`、`ACCEPTANCE.md`、`skills/SKILL.md`、`evidence/README.md`）统一新增：
  - **口径 A：原理图段 · pen_mb（24 元件 / 16 网络 / 77 绑定端）** —— 证据 `evidence/real_loop_report.json`；视频 B01–B08（冻结）。
  - **口径 B：高阶板 · hs_bga（82 元件 / 43 网 / 328 引脚，6 铜层 / 144 球 BGA）** —— 证据 `evidence/hs_bga/`；真实闭环 `COMMIT` / 78.57% / 回滚 P7 / M5 PASS；视频 B15–B21（S5 计划）。
- 守卫规则：口径 A 段不得出现 `hs_bga` / `82 元件` / `328` / `144` / `B15`；口径 B 段不得出现 `pen_mb` / `24 元件` / `16 网` / `77 端` / `B01`。
- 历史样例：`evidence/cross_model.md` 与 `evidence/VIDEO_SCRIPT_G18.md` 开头加历史样例说明，原 176 / 759→763 数字保留不改写。

## 5. S4-4 全量回归与冻结校验

回归（`s4/regression_report.json`，离线默认门；真实 EDA/LLM 门按环境变量 skip，未用离线结果冒充）：

| 套件 | 结果 | 说明 |
|---|---|---|
| `cases/` | **137 passed, 26 skipped**（exit 0） | 真实 CLI/LLM 门按环境变量 skip；`test_real_cli_schematic_loop` 已单独以 `RUN_REAL_CLI=1` 实跑通过 |
| `pcb_cases/` | **137 passed, 17 skipped**（exit 0） | 补齐 `.work` 离线夹具后全绿（原环境缺口已修复） |

冻结校验（`s4/frozen_check.json`，`python scripts/check_frozen.py` 可复现）：**PASS**
- `git diff 22b3da4 -- examples/pen_mb + pen_mb 关键证据` 为空（`gitDiffEmpty=true`）；
- `examples/pen_mb` 5 个文件，树摘要 `42eef65c…`；`netlistStats` 仍为 24 / 16 / 77（三组一致）；
- B01–B14 视频 14 段齐全、sha256 入档、mtime 全部早于冻结截止（2026-12-19 15:47:02）；
- 原仓库 `../schematic-revision-skill/` 保持只读（记录 HEAD `8014053…` 快照，未写入）。

## 6. 过程中发现并修复的问题

| # | 问题 | 根因 | 修复 |
|---|---|---|---|
| 1 | `cases/test_redact.py` 报已跟踪证据含个人路径；`git log -S` 命中 S3 提交 | `fanout_plan.json` 的 `pcb` 字段写了工作副本绝对路径 | `scripts/pcb_bga_fanout_plan.js` 输出相对路径/文件名；脱敏 commit/rollback 两条 `fanout_plan.json` 并重建两目录 MANIFEST；改写 S3 提交（本地未推送）使历史不再含该路径；`test_redact` 4/4 通过 |
| 2 | 本地 `pcb_cases/` 大面积失败（29 failed + 28 errors） | 副本未带 `.work/probe-persist/pcb/PCB2.epcb2` 与 `.work/m3/ina199_after` 等离线夹具 | 从原仓库**只读复制**到本地 `.work/`（gitignore，不入库）；补齐后仅余 2 条过期断言（见 S4-2 兼容性修正） |
| 3 | 测试回读 `nl["stackupSha256"]` KeyError | `pad_netlist` 返回键为 `stackup_sha256`（snake_case） | 测试改用实际键名；另发现真实 PCB 的 LAYER 记录把 `layerId` 放在 `head.id`，测试解析器兼容两种形态 |

## 7. 偏差与遗留

1. **S4 草案目录名与实施不同**：见 §2；已用索引文件映射，未搬动 S0–S3 大文件。
2. **规模数字**：草案写"约 78 件"，实际 **82 元件**（S1 已如实记录并在 §S4-3 守卫中禁用 `78 件`）。
3. **真实门未在默认回归中执行**：`RUN_REAL_CLI`/`RUN_REAL_CLI_PCB` 类用例默认 skip（26 / 17 条）；hs_bga 真实原理图闭环已单独留证，S3 的真实 PCB 闭环/M5 证据保持不变。
4. **S5（B15–B21 视频）与 S6（成本模型）尚未开始**：`evidence/hs_bga/cost/` 仅有说明，无任何成本数字。
5. 既有诚实边界（S3 延续）：无自动铺铜（R1/R2 skip，高速五报告 `declared only`）；关键网布通率 78.57% 非全板；BGA 入口 3.75 mil 工艺折衷；R3 去耦告警 24 条；M5 未下单打板。
