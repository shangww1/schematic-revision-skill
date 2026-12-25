# 原理图工程改版 Agent：电气等价改版与 ECO 变更记录

> 参赛话题：`#嘉立创EDA AI生态热身赛`

## 一句话

面向已有原理图工程的两种改版场景，全程输出可逐项核验的证据链：

- **Mode A 电气等价改版（安全网）**：用自然语言提出布局改版意图（如"把 I²C 相关器件聚拢，其它别动"），Agent 只改布局/走线/标注，改版前后网表成员级 diff=0——杜绝"改版改坏电气"。**两种布局模式（均已真实闭环）**：① `safe-carrier`（默认，canonical 证据 `evidence/real_loop_report.json`）：移动 0 引脚图元 `MH1`（安装孔），验证"改了布局、网表不变"的护栏；② `move+reattach`（S1.5 / G19，证据 `evidence/mode_a_reattach/s1_5/`）：**真正移动 scope 内的 `U2`**（`1580,350 → 1500,350`，dx=-80）并对 8 个引脚各画 40 mil 短 stub + 同网名 flag 重连，before / after / readback 均为 16 网 / 77 端、`equivalent=true`、`pinLanding.orphan=[]`。**范围如实声明：只真搬了 U2 一个器件，不等于"已完成 I²C 全部聚拢"**（见「已知限制」）。
- **Mode B 受控电气变更（ECO）**：针对降本替料等需求（如"100nF 换 1µF"），LLM 只编译换型契约骨架（**禁止输出引脚编号**），引脚映射由代码按真实库引脚名自动求解并与实测网表核验，经 `sch_SourcePrimitiveComponent.replace` 同站替换（保持位号与 Unique ID），输出完整 **ECO 变更记录**并联动 BOM，逐项可核验。本轮已实现并通过真实闭环（G10–G12），案例为 `pen_mb` 板上的 `C3` 100nF→1µF 同封装 0603 替料（`CL10A105KB8NNNC` / C15849）。

## 真实工程与真实联调

- 历史基线（脱敏 fixture，仅单元测试）：ESP32-C3FH4 / 双 MPU-6050 / ADS1115 的脱敏样例，**只用于单元测试，不构成真实 EDA 联调证据**；其规模数字不参与对外口径（真实工程数字见下一条）。
- **本轮真实联调工程**：本仓库原创的「书写诊断笔主控板」`pen_mb.eprj3`（1 个原理图页，`examples/pen_mb/`，由 `scripts/build_pen_mb_demo.js` 生成：ESP32-S3 主控模块插座 + 双 MPU-6050 冗余 + AMS1117-3.3 电源 + 自绘 inline 符号/封装，非第三方示例）。母本真实导出 **24 元件 / 16 网络 / 77 绑定端**。每轮运行从只读母本（`EPRJ3_PRISTINE_DIR`）重置到独立工作目录，不改原件。
- 数字口径唯一来源：`evidence/real_loop_report.json` 的 `netlistStats`（含 before / afterLayout / readback 三组）。本 README 不手写这些数字以外的新口径。

> 本项目同时包含两块板：`pen_mb` 原理图段（口径 A）与 `hs_bga` 高阶板（口径 B）。
> 两套数字各有独立证据源，**禁止相加、换算或跨小节引用**；串用会被 `cases/test_numbers_consistency.py` 守卫拦下。

## 口径 A：原理图段 · pen_mb（24 元件 / 16 网络 / 77 绑定端）

- 唯一数字源：`evidence/real_loop_report.json` 的 `netlistStats`；母本 `examples/pen_mb/`（1 页）为 **24 元件 / 16 网络 / 77 绑定端**，before / afterLayout / readback 三组均为 **16 网 / 77 端**。
- 覆盖能力：G1–G16 电气等价改版、负对照（端点 77 → 69）、ECO（G10–G12）、多模型（4 家官方网关 + 方舟聚合 11 个 model id = 15 个同题复跑 PASS）、G19 真搬移（`move+reattach`）。
- G19 真搬移（`move+reattach`，证据 `evidence/mode_a_reattach/s1_5/`）：真正移动 scope 内 **U2**（`1580,350 → 1500,350`，dx=-80, dy=0），对 8 个引脚（6 已连 + 2 个 NC 脚）各画 40 mil stub + 同网名 flag 重连；`status=PASS / verdict=COMMIT / intentSource=llm`，before / after / readback 均 **16 网 / 77 端**，`equivalent=true`、`moved_ref=U2`、`intent_fulfilled=true`、`pinLanding.orphan=[]`、`persisted=true`。**仅 U2 一个器件，不是全部 I²C 器件聚拢**。
- 视频分段：**B01–B08**（原理图段，已录制并冻结）；B09–B14 为既有 PCB 段素材，同样保持零改动。

## 口径 B：高阶板 · hs_bga（81 元件 / 45 网 / 328 引脚，6 铜层 / 144 球 BGA）

- 唯一事实表：`evidence/hs_bga/facts.json`；证据索引 `evidence/hs_bga/README.md`，全树哈希 `evidence/hs_bga/MANIFEST.sha256.json`。
- 板卡规模：**81 元件 / 45 网 / 328 引脚**（真实 `lceda-pro` 导出；3 页原理图 `POWER_USB` / `MCU_CLK` / `IO_MECH`）；**6 铜层**（层 id `[1,2,15,16,17,18]`，叠层总厚 62.99 mil = 1.6 mm）；`U4` STM32F446ZEJ6 UFBGA144（10×10 mm / 0.8 mm，ST 官方球位）共 **144 球**（12×12，pitch 31.5 mil，球径 15.7 mil）；U5 为真实 USBLC6-2SC6（SOT-23-6）；板框 2800×2200 mil。
- 真实 PCB 闭环：**`verdict=COMMIT`**，关键网布通率 **11/14 = 78.57%**（P5；未布通 `SD_D0` 2/3、`SD_D1` 1/3），P6 网表 digest 相等且 DRC 46→38（D004 45→37、D006 1→1），P10 DFM error 2→1、违规 148→0，落盘 `persisted=true`；强制回滚 **`ROLLBACK`** 且 P7 通过（字节 sha256 / 语义指纹 / 叠层摘要均回到 before）。
- 制造一致性：M5 L1–L4 **PASS**，`layerCount=6`，内层 15–18 Gerber 存在且非空，负对照 **17/17**。
- 成本模型（S6，AI 直接成本口径，单价为假设）：实测 LLM 0 次调用、算力 136.27 s；`C_total` 基准 ¥0.114 / 高假设 ¥1.136（不含 EDA 授权与人工工时，非报价）。
- 高速能力：阻抗 / 差分 / 等长 / 参考平面 / 串扰五份报告；当前无铺铜，档位诚实标为 `declared only`。
- 视频分段：**B15–B21** 已生成工具样片（静态证据页 + Chrome kiosk 抓帧，数字读自 `facts.json`，存 `录制素材/hs_bga/`，非实时操作录屏；分镜/口播/字幕见 `evidence/hs_bga/s5/storyboard.md`，抽帧核对见 `evidence/hs_bga/s5/frame_check.json`）。
- 布局整改（2026-12-20 真实器件/球位批次）：去耦 20 对（C6–C23 3V3 / C32 / C33）到 U4 最近焊盘 **39–196.4 mil，全部 ≤200，R3 告警 0**（C9/C23 已按真实 VDD 球位挪近）；晶振/串阻/Flash/ADC 就近摆放；SDIO 组在板右；
  原理图 10 个模块框选并按功能标注中文类型与说明（3 页 10 框 / 10 中文标题 / 19 行中文说明 / 3 条页面注记），**文字—文字 / 文字—元件 / 文字—走线零重合**；真实客户端截图 `evidence/hs_bga/schematic/views/`。
- 未声称：全板 100% 布通、自动铺铜（R1/R2 skip）、高速规则被 EDA 强制、下单打板验证；详见 `evidence/hs_bga/s3/s3_report.md` 与 `evidence/hs_bga/README.md` §5。

## 安装与真实联调前置

```bash
pip install pytest jsonschema httpx
# 真实联调：嘉立创 EDA 专业版 v4.1.70+（本机实测 4.1.128.eafc08c8，CLI 内置）
```

真实门所需环境变量（无任何个人绝对路径硬编码）：

```bash
export LCEDA_PRO_EXE="/path/to/lceda-pro.exe"
export EPRJ3_PRISTINE_DIR="/path/to/examples/pen_mb"   # 只读母本（本仓库原创 pen_mb 板）

# 模型 provider：任选一家（默认 DeepSeek，向后兼容）
export DEEPSEEK_API_KEY="..."                              # 只从环境变量读取
# export LLM_PROVIDER=kimi    && export KIMI_API_KEY="..."    && export KIMI_MODEL="kimi-k3.1-pro"
# export LLM_PROVIDER=zhipu   && export ZHIPU_API_KEY="..."   && export ZHIPU_MODEL="glm-5.3"
# export LLM_PROVIDER=minimax && export MINIMAX_API_KEY="..." && export MINIMAX_MODEL="MiniMax-M3.1-Flash"
# export LLM_PROVIDER=ark     && export ARK_API_KEY="..."     && export ARK_BASE_URL="https://ark.cn-beijing.volces.com/api/plan/v3"

# 或从 WorkBuddy 的 models.json 注入（密钥不经 stdout）
python scripts/load_models_env.py --provider kimi-k3.1-pro -- pytest cases/ -q
```

注意：**没有顶层 `format` 子命令**，`format validate` 不存在；结构校验使用仓库内自带的 `scripts/validate.js --dir <工程目录> --json`（含 `scripts/lib/` 依赖，已随仓库分发）。

## 可运行案例（3 个，含预期结果）

> 以下三条命令均为**离线**可跑（不需要 EDA 客户端、不需要 API Key）。2026-12-22 实测输出。

**案例 1 · 原理图段全量离线回归**

```bash
pytest cases/ -q
```

预期结果：`147 passed, 26 skipped`（3 页 hs_bga 布局度量、多模型/真实门等需真实环境的用例按设计 skip，不报错）。

**案例 2 · PCB 段全量离线回归**

```bash
pytest pcb_cases/ -q
```

预期结果：`137 passed, 17 skipped`（真实客户端/真实 LLM 门按设计 skip）。

**案例 3 · 三页原理图零重合度量（真实生成工程 `examples/hs_bga`）**

```bash
python scripts/sch_layout_metrics.py examples/hs_bga/sch/Schematic1
```

预期结果：三页的 `total` 里 `TT / TB / TW / WB / BB / outParts / outTexts` **全部为 0**，且每页明细的 `PT / PX / LA / LO` 也均为空数组（`[]`）；同时可见 `POWER_USB` / `MCU_CLK` / `IO_MECH` 三页的 `page_size`。
（需要真实 EDA 的等价用例：`RUN_REAL_CLI=1 LCEDA_PRO_EXE="<lceda-pro.exe>" pytest cases/test_hs_bga_loop.py::test_real_cli_schematic_loop -q` → 预期 `1 passed`；未设置 `LCEDA_PRO_EXE` 时 skip。）

**可选 · 证据一致性自检**

```bash
python scripts/hs_bga_evidence_manifest.py --verify
```

预期结果：全部文件哈希匹配（`match`），无 `MISMATCH`。


## 核心能力

1. **意图编译**：LLM-first（OpenAI 兼容 REST，provider 可切换：DeepSeek / Kimi / 智谱 / MiniMax / 火山方舟（另有通义预设，未实测），或任意兼容端点；已实测清单见 `evidence/cross_model.md`）+ 确定性规则兜底，产出锁定约束、scope、断言；结构化契约校验拒绝虚构位号/网络名。
2. **真实 CLI 闭环**：`doctor → open headless → invoke 导出网表 → 可逆负对照 → 回退 → 布局改动 → 保存 → 读回 → DRC/结构校验 → session close --destroy`。
3. **反循环论证**：before/after 网表全部由真实 CLI 导出；负对照（真实改位号）必须使 diff≠0，证明 diff 不是"构造上恒为 0"。
4. **护栏真实执行**：端点保持、写后读回、意图断言、落盘门禁在真实路径逐项执行并留证；危险布局改动被正确 ROLLBACK。
5. **全程留证**：快照 → 意图 → 规划 → 护栏 → 执行 → 读回 → diff → 通过/回滚，每步有证据文件。
6. **决策边界清晰**：AI 只把用户已想好的设计意图编译成受约束的变更并落地；拓扑结构与芯片/器件选型由人决定，AI 不替人做选型决策。

## PCB 阶段：受约束自动布线与审查护栏

> 双阶段叙事的第二段。PCB 验收走**独立 P1–P10 段**（与原理图 G1–G18 不混算），逐项状态见 `ACCEPTANCE.md` 的 P 段与 `evidence/pcb/M4_FINDINGS.md`。

**已验证范围**：在自绘 INA199 演示板（21 件 / 55 焊盘 / 14 网）上，用真实 `lceda-pro` CLI 跑通「LLM 生成约束（禁坐标、过 schema/护栏）→ 翻译 `engineConfig` → 官方 `startAutoRouting`（关键信号）→ 离线 DRC/DFM 护栏 → 字节级回滚 → 制造数据导出与四级一致性校验」。两轮实测：4 网布通率 71.43%（5/7），第二轮 7 网 70.0%（14/20）；网表 digest 相等，DRC 同口径不增，DFM 25 项 0 违规，回滚后 sha 回到 before。M5 在第二轮布线后板上导出 Gerber（8 层+GDD）/钻孔/BOM/PnP 并做 L1–L4 校验 **4/4 PASS**（L3：去重后 17 孔 == 9 过孔 + 8 THT，逐孔径一致；负对照 13/13）。证据在 `evidence/pcb/M4/`（`run-*/`、`round2/`、`constraints/`）与 `evidence/pcb/M5/`。

**明确在研 / 未验证**：自动铺铜（GND 平面）未落地（D006=1 保留）、全板布线未做、`keepouts` 的 Region API 未实测、`priority`/`layer_dirs`/`gap` 效果未单独度量、DFM 为 `offline-parse` 移植阈值自算（未做官方扩展在线交叉）、M5 制造数据未实际下单/打板（L3 未逐孔比坐标、4 层/NPTH 未验证）、P7 主证据为 `force_rollback=True` 注入（另有真实失败 `guard_failed` 自动回滚证据 `M4/failure_rollback/`）、Q6 在线 DFM 已探测但官方 `PCB_Dfm` 返回 `NOT_PRIVATE`（仅私有化构建可用）；PCB 约束链多模型补测的 intent 网名枚举度 1.0（强提示，不宣称弱意图泛化）。布通率是**下界**（铺铜不参与连通判定）；命令组 `rollbackCommandGroup` 实测残 2 条线，故回滚主路径为字节级恢复。

```bash
pytest pcb_cases/ -q                       # 离线：S0 探针 + M1 审查 + M2 约束 + M3 板 + M4 编排 + M5 制造（137 passed / 17 skipped）
RUN_REAL_CLI_PCB=1 pytest pcb_cases/ -q    # 真实 EDA 门（需 LCEDA_PRO_EXE）
RUN_REAL_LLM_PCB=1 pytest pcb_cases/test_pcb_m4_constraints.py -q   # 真实 LLM 约束链（deepseek-flash）
RUN_REAL_CLI_PCB=1 pytest pcb_cases/test_pcb_m5_mfg.py::test_real_m5_manufacture_export -q   # M5 制造数据导出 + L1–L4
```

## 测试与证据分层

| 层级 | 命令 | 说明 |
|---|---|---|
| 离线单元测试 | `pytest cases/ -q` | 验证逻辑正确性；**不构成真实 EDA 联调证据** |
| 真实 CLI 闭环 | `RUN_REAL_CLI=1 pytest cases/test_cli_loop.py -q` | 需客户端；未设置则 skip |
| 真实 LLM 调用 | `RUN_REAL_LLM=1 pytest cases/test_llm_client.py -q` | 需对应 provider 的 key 变量；未设置则 skip |
| 多模型真实闭环（聚合网关） | `RUN_REAL_CLI=1 RUN_REAL_LLM=1 pytest cases/test_multi_model_loop.py -q` | 每个 model id 独立工作副本与独立证据目录 |
| 多模型真实闭环（厂商官方网关） | `RUN_REAL_CLI=1 RUN_REAL_LLM=1 pytest cases/test_official_providers.py -k real_cli -q` | Kimi / 智谱 / MiniMax 直连 |
| 密钥泄漏硬门 | `pytest cases/test_no_secrets.py -q` | 扫工作区 / 已跟踪 / 证据三面 |

一键全跑（含真实门）：`RUN_REAL_CLI=1 RUN_REAL_LLM=1 pytest cases/ -q`

### 关键证据文件

| 文件 | 含义 |
|---|---|
| `evidence/netlist_before.json` / `netlist_after_*.json` | 真实 CLI 导出的 before/after/回退/读回网表 |
| `evidence/negative_control.json` | 真实改位号使 diff≠0、can_save=False，打破循环论证 |
| `evidence/layout_hazard_probe.json` | 单独移动 U2（MPU-6050 模块）使有线引脚 8→0、77 端→69 端，护栏正确 ROLLBACK |
| `evidence/guard_real_path.json` | 真实路径端点/读回/意图/落盘汇总门禁 |
| `evidence/real_loop_report.json` | 真实闭环总报告（含 `netlistStats` 三组数字、DRC/结构相对基线判定、落盘判定） |
| `evidence/disk_persistence.json` | 落盘证据：母本 / preRun / preSave / postSave 四重 sha256 指纹 |
| `evidence/layout_decision.json` | 布局载波选择依据（LLM scope 中有引脚元件被拒绝，改用 0 引脚图元） |
| `evidence/llm_call.json` | DeepSeek 真实调用契约与响应留证（canonical，`mode=llm`） |
| `evidence/llm_call_fallback.json` | fallback 诊断留证（sidecar，不覆盖 canonical） |
| `evidence/multimodel/<provider>_<model>/` | 多模型实测证据，每个 model id 一套完整闭环（含 `llm_call.json`、`real_loop_report.json`、网表、负对照）。官方直连 3 家的网表与日志为 gzip，附 `MANIFEST.sha256.json` 可不解压核验 |

## 关键工程发现（真实 CLI 实测）

原理图引脚与导线按**坐标重合**连接。单独移动有引脚的元件会让引脚脱离导线：

- U2（MPU-6050 模块，8 个有线引脚）移动 200 单位：8 个有线引脚全部脱线（8→0），端点 77→69（网络数仍 16、其中 4 个网络成员缺失），护栏正确 ROLLBACK。
- 同类现象在历史样例上也实测过：即使 R1 只移动 1 单位，netlist 也不等价。

因此 Mode A 的安全布局改版必须**连同导线一起搬移**，或改用网络标签连接；绝不能用"只改元件坐标、网表必然不变"的离线模拟来证明电气等价。本轮 COMMIT 路径使用 `MH1`（安装孔，自绘 raw 符号矩形 + 空焊盘、0 电气引脚）作为布局载波，diff=0 且落盘可核验；危险路径单独作为安全探针留证。

DRC/结构门禁采用**相对基线**口径：pen_mb 母本基线为 DRC 0 / 结构 0，门禁仍只判"新增错误"；历史样例 `esp32-s31` 自带 `DIFFERENCEPAIRINPAIR` 等 DRC 错误与 1106 条结构告警，同样按相对基线口径处理，不谎称"绝对 0 错误"。

## 目录结构

```
skills/SKILL.md          Agent Skill 定义
src/                     核心实现（netlist_diff / orthogonal_check / intent_compiler / llm_client / cli_bridge / schema_check / agent）
scripts/                 invoke 脚本（导出网表 / 位号负对照 / 布局改动 / 保存核验 / DRC）
                         工具脚本（load_models_env 注入配置 / check_no_secrets 脱敏检查 / pack|unpack_evidence 证据打包）
                         证据重建脚本（rebuild_facts 重建 facts.json / run_real_pcb_loops 重跑 COMMIT+ROLLBACK /
                         hs_bga_evidence_manifest 哈希清单 / sch_layout_metrics 原理图零重合度量 / run_client_drc 真实 DRC）
cases/                   pytest 案例（原理图阶段：真实 CLI / LLM / 密钥硬门）
pcb_cases/               PCB 阶段 pytest 案例（S0 探针 / M1 审查 / M2 约束 / M3 板 / M4 编排 / M5 制造）
fixtures/                脱敏基线（仅单元测试）
evidence/                运行证据（真实 CLI/LLM 与离线测试分层标注）
ACCEPTANCE.md            逐项验收表
PUSH_CHECKLIST.md        推送前检查清单与失败处理
```

## 已知限制

- **Mode A 真搬移的边界（`move+reattach` 目前只验证了 U2 一个器件）**：`safe-carrier` 默认模式移动的是 0 引脚图元 `MH1`（安装孔，canonical 证据仍是 `evidence/real_loop_report.json` 的 MH1 版）；S1.5 新增的 `move+reattach` 模式真正移动了 scope 内的 **U2**（dx=-80, dy=0）并重连 8 个引脚（含 2 个 NC 脚），证据在 `evidence/mode_a_reattach/s1_5/`。**未声称**：任意器件/任意位移的通用能力、把 I²C 全部器件都已聚拢（仅 U2 一个）。不重连直接移动 U2 的危险探针仍正确 `ROLLBACK`（有线引脚 8→0、端点 77→69）。stub 坐标来自离线几何扫描 `scripts/analyze_u2_geometry.js`（`evidence/mode_a_reattach/s1_1/analysis.json`：34 个候选位移、15 个全 clear、chosen dx=-80）。
- **决策边界与搜库字段边界**：本项目不做拓扑/芯片选型决策；器件必须来自用户给定型号并由真实商城搜库核验，搜不到即 REJECT。搜库结构化字段只有 `uuid / title / displayTitle / description / attributes / symbol / footprint`，`attributes` 含 `Supplier Part`（料号）、`Value`、`Package`，但**不含电压/容值/精度/库存/价格**，因此选型权衡无法从结构化字段自证。
- **Mode B（ECO）的真实边界是「同封装替料」，不是「跨封装换型」**：`replace` 的容差为「引脚号集合完全一致 + 符号体宽/高偏差各 ≤5%」。实测 7 个 14 脚 IMU 无一同时满足（如 QMI8658C 高偏差 25%），跨封装（14 脚→25 脚）一律 `REPLACE_REJECTED`。本轮案例因此落在同封装无源件（pen_mb 的 C3 100nF→1µF，0603/2 脚；自绘电容符号与官方 0603 电容符号同外框 21×17，满足 ≤5% 容差）。另：所有器件 `pins[].direction` 实测均为 `Undefined`，故 G10 按引脚名语义 + 别名表判定，**未声称电气类型匹配**。证据见 `evidence/eco/`（`S0_FINDINGS.md` 记录容差实测过程）。
- 离线测试基于历史快照验证逻辑，不能替代真实 EDA 联调。
- 多模型（阶段 4 同题复跑，代码冻结提交 `38fd767`）：在 pen_mb 上实测 **4 家厂商官方网关直连**（DeepSeek `deepseek-flash`、Kimi `kimi-k3.1-pro`、智谱 `glm-5.3`、MiniMax `MiniMax-M3.1-Flash`）+ **火山方舟 Code Plan 聚合网关 11 个 model id**（`doubao-seed-2.1-pro` / `glm-5.4` / `glm-5.3` / `glm-5.2` / `kimi-k3.1-pro` / `kimi-k3.1` / `kimi-k3` / `kimi-k2.6` / `kimi-k3-pro` / `minimax-m4` / `claude-sonnet-4`），**15/15 全部 PASS/COMMIT/llm**；逐条记录见 `evidence/cross_model.md` §8，机器口径表 `evidence/multimodel_coverage.json`，证据 `evidence/multimodel_s4/`。
  **口径**：按独立厂商官方网关计 **4**、按 model id 计 **15**（官方 4 + 聚合 11）；聚合网关与官方网关**分开列示、不混算**；`evidence/multimodel/` 下的旧目录为 2026-12-19 历史样例（esp32-s31）证据，原样保留、不并入本表。
- **刻意选用非最先进型号**：本项目看重普及性与兼容性，因此验证目标是"通用模型能否被护栏接住"，而非"最强模型能做什么"。设计上因此不强制结构化输出、不猜 `reasoning_effort`、不依赖 tool calling。
- 各厂商参数差异是真实存在的，`chat()` 会**自动降级**（识别 400 后按阶梯退让，上限 4 步，全部记入证据 `adaptations`）：`kimi-k3.1-pro` 只接受 `temperature=1`；`MiniMax` 系不支持 `response_format=json_object`；智谱只给 base URL（需补 `/chat/completions`）。手动开关 `LLM_TEMPERATURE` / `LLM_NO_RESPONSE_FORMAT` 仍可强制覆盖，`LLM_ADAPTATIONS=0` 可关闭自动降级。
- `onlyReasoning` 模型（思考不可关闭）存在截断风险：`chat()` 会读 `finish_reason`，`length` 时抛明确的 `truncated` 错误（区别于"返回的不是 JSON"），并可用 `LLM_MAX_TOKENS` / `LLM_TRUNCATION_RETRY=1` 兜底。
- headless `save()` 返回 true 不等于落盘成功；目录式 `.eprj3` 的双向同步会在 mutate 阶段**提前**自动写盘，因此落盘判定以「postSave 与只读母本的 sha256 差异」为准（`evidence/disk_persistence.json`），不看 `save()` 布尔值，也不依赖可能为空的 preSave→postSave 窗口。
- 扩展外部交互权限未启用时，`existsPathInFileSystem` 等文件系统探针会 `throw`；这不影响目录式工程的自动同步，也不作为落盘依据。
- 工作副本必须每轮从母本重置（`workspace.reset_workspace`）。复用被污染的副本会让 "before" 失真，并使危险探针误报 `MISSED_HAZARD`。

## 可选阶段 5：负结果与小基准（eval/）

- **负结果**：`NEGATIVE_RESULTS.md` 按「结论 / 证据 / 根因 / 已试替代」四栏记录本项目 12 条真实负结果（改位号负对照、危险探针、未用球悬空被 ERC 拒、跨封装替料被拒、载体边界、非全板布通、客户端 Import Changes、高速 declared only、等），每条带证据路径与证据等级（`raw_json` / `report_section`），由 `eval/test_negative_results_evidence.py` 自动核对，防手抄漂移。
- **小基准 `eval/`**：5 题（E1–E5），**离线确定性判分、0 LLM 裁判**（只调 `src/` 纯函数）；每题 = 意图 + 输入快照 + 检查脚本 + 期望判定。`python -m pytest eval/ -q` 跑参考解（5/5 通过）与内置负例（41/41 被判 FAIL）；`python eval/grader.py --answers <dir>` 可给外部答案打分。
- **canary 与隐藏层**：公开题与判据全部公开并内嵌原创 canary（`eval/canary.txt`）；另有一组本地私有隐藏变体（不进仓库），仓库只留 `evidence/eval_s5/hidden_commitment.json` 的 SHA-256 承诺——外部可校验承诺未被篡改、公开判分器未被替换，但**不能重跑隐藏层**。
- **未收录另一毕设项目的 InfoNCE 塌缩附录**（跨项目证据不在本仓库、外部不可核验），只记录本项目负结果；真人盲审未做，如实标在 `evidence/eval_s5/blind_review_record.json`。
- 入口：`eval/README.md`。本阶段只新增 `eval/`、`NEGATIVE_RESULTS.md`、`evidence/eval_s5/`，不改代码冻结提交 `38fd767` 之后的源码目录。
