# 目标验收表

> 逐项对应立项目标与评审"对照立项目标逐项核验"的要求。证据文件在 `evidence/`。
> 状态区分：**已验证（本轮）**=有真实 CLI/LLM 证据；**单元测试**=仅离线逻辑验证；**下一轮**=本轮未实现；**未实测**=不得宣称。

| 编号 | 目标 | 量化验收 | 证据文件 | 状态 |
|---|---|---|---|---|
| G1 | 电气等价 | 真实 CLI 改版前后成员级 diff=0（`layoutDiff.equivalent=true`）；before/after 均为 16 网 / 77 端（24 元件 / 1 页，pen_mb） | `evidence/real_loop_report.json`（`netlistStats`）、`evidence/netlist_before.json`、`evidence/netlist_after_layout.json` | 已验证（本轮） |
| G2 | 正交走线 | 100% wire 满足 dx=0 或 dy=0（离线护栏） | `evidence/logs/reject.log` | 单元测试 |
| G3 | 端点保持 | 改版后 `check_stub_integrity.passed=true`，无端点丢失 | `evidence/guard_real_path.json` | 已验证（本轮） |
| G4 | 写后读回 | 保存后重新导出网表，读回哈希与改版后一致（16 网 / 77 端） | `evidence/guard_real_path.json`、`evidence/netlist_readback.json` | 已验证（本轮） |
| G5 | 落盘安全 | 负对照 diff≠0 时 can_save=False；危险布局 ROLLBACK（U2 有线引脚 8→0，端点 77→69） | `evidence/negative_control.json`、`evidence/layout_hazard_probe.json` | 已验证（本轮） |
| G6 | 意图约束 | LLM 输出结构化契约；虚构网络/位号被拒；断言在真实路径执行 | `evidence/llm_call.json`、`evidence/guard_real_path.json` | 已验证（本轮） |
| G7 | 端到端可编辑 | `validate.js` 与 DRC **不得新增错误**（基线问题如实记录，口径见下注） | `evidence/logs/cli_validate_structure*.json`、`evidence/logs/cli_drc*.json`、`evidence/real_loop_report.json` | 已验证（本轮） |
| G8 | 可复现 | `pytest cases/ -q` 全绿（真实用例按 env gate 运行或 skip 记 BLOCKED） | `pytest -q` 输出 | 单元测试 |
| G9 | 多模型 | ≥2 个 model id 驱动同一流程，全部通过案例 1–6 与真实闭环；含**厂商官方网关直连** | `evidence/cross_model.md` §8、`evidence/multimodel_s4/*/real_loop_report.json`、`evidence/multimodel_coverage.json` | 已验证（阶段 4 同题复跑：4 家官方网关直连 4 个 model id + 方舟 Code Plan 聚合网关 11 个 model id，共 15 个全部 PASS/COMMIT/llm，`version_sha=38fd767`；旧 `evidence/multimodel/` 为历史样例 esp32-s31 证据，原样保留不混算） |
| G10 | 受控电气变更（ECO） | 器件重选+引脚重映射，引脚映射逐脚落到实测网表 | `evidence/eco/*/eco_guards.json` | 已验证（本轮 pen_mb，C3 100nF→1µF 同封装 0603 替料，`CL10A105KB8NNNC`/C15849） |
| G11 | ECO 记录逐项核验 | 实测网表 diff 与 ECO 计划变更一一对应 | `evidence/eco/*/eco_guards.json` | 已验证（本轮 pen_mb，16 网/77 端零变化，`diff_match=true`） |
| G12 | BOM 联动 | bom_delta 与元件变更一致 | `evidence/eco/*/eco_contract_final.json` | 已验证（本轮，replace 记 1 出 1 进） |
| G13 | 真实 CLI 接入 | doctor / open headless / invoke 导出 / 可逆负对照 / 读回 / DRC / 结构校验 / session destroy 全流程 | `evidence/logs/cli_*.json`、`evidence/real_loop_report.json` | 已验证（本轮） |
| G14 | LLM 进核心链路 | 真实闭环 `intentSource=llm`；`llm_call.json` 为 `mode=llm/success=true`；无密钥泄漏 | `evidence/llm_call.json`、`cases/test_llm_client.py` | 已验证（本轮） |
| G15 | 落盘可核验 | `persisted=true` 且 `differsFromPristine` 非空（母本 sha256 差异） | `evidence/disk_persistence.json` | 已验证（本轮） |
| G16 | 工作区卫生 | 每轮从只读母本重置；复用污染副本必须被 `is_clean` 识别 | `evidence/real_loop_report.json`（`workspaceReset`）、`cases/test_workspace.py` | 已验证（本轮） |
| G17 | 生成能力探针（历史样例 esp32-s31，未在 pen_mb 复测） | 在 244 元件 / 176 网样例工程上新增 1 元件 + 1 导线 + 1 网络标签：新位号入网表、网络 176→177、既有网络 `removed=0`/`changed=0` | `evidence/generation/spike/spike_summary.json`、`probe_wire.json`、`netlist_{before,after}.json.gz` | **已验证（本轮）** |
| G18 | 子系统级增量生成（历史样例 esp32-s31，未在 pen_mb 复测） | 中文构想 → 器件拆解 → 系统库真实搜库（SHTC3 温湿度芯片，非 ADC 冒充）→ 副本内放置 → 三层护栏（锁定网全等 / 接入网按计划增员 / 新网自洽）+ 3 个负对照 + 非循环论证 + **契约与放置三方一致性交叉校验** + DRC 无新增 + `verdict=COMMIT` + `persisted=true`。实测：176 网不变、端点 759→763（+4 对应 4 个 attach）、DRC 新增 0 / 结构新增 0、after 与 readback 哈希相等；`resolve.json` / `gen_contract.verification` / `gen_placement.sch[0]` 三处均为 SHTC3 / C9900176667 / 5 脚，`crossCheck` 为空 | `evidence/generation/run/run-gen-5709308/run_loop_report.json`、`gen_contract.json`、`resolve_compiler.json`、`gen_guards_report.json`、`gen_placement.json`、`netlist_{before,after,readback}.json.gz`、`evidence/generation/existing_net_attach/summary_wire-only.json`、`evidence/generation/candidates/temp_humidity_resolve.json` | **已验证（本轮）** |
| G19 | Mode A 真搬移（`move+reattach`，仅 U2 一个器件） | 真正移动 scope 内 **U2**（`1580,350 → 1500,350`，dx=-80, dy=0），对 8 个引脚（6 已连 + 2 个 NC 脚）各画 40 mil stub + 同网名 flag 重连；`status=PASS / verdict=COMMIT / intentSource=llm`，before / after / readback 均 **16 网 / 77 端**，`layoutDiff.equivalent=true`，`moved_ref=U2` 且位移≠0，`intent_fulfilled=true`，`pinLanding.orphan=[]` 且 `kept=77`，`persisted=true`，beforeHash=readbackHash；负对照 `equivalent=false`；DRC / 结构新增 0；stub 几何校验 8/8 通过。**仅 U2 一个器件，不是全部 I²C 器件聚拢** | `evidence/mode_a_reattach/s1_5/real_loop_report.json`、`layout_decision.json`、`pinLanding`（同报告内）、`negative_control.json`、`evidence/mode_a_reattach/s1_1/analysis.json`、`cases/test_mode_a_reattach.py` | **已验证（本轮）** |
| G20 | 规格门 + 规则基线（阶段 2） | 用户意图 → 机器可检契约：`spec_gate`（8 类原因码，不过 → `SPEC_REJECTED`，APPLY 前拦截、未调任何 mutate/save）+ `criteria_check`（14 类判据、严格 `is True`、证据自洽防伪造）+ 规则哈希基线（5 文件 sha256 + R1–R5 阈值快照，改阈值/禁用规则/禁用类别 → 拒绝，`allowed_disabled_categories=[]`）+ P5/P6/P10 detail 带 `rule_set_sha256 / disabled_categories / constraint_gate`；离线注入负样本 23 条全部 REJECT 带原因码；两份现有证据 `criteria_check` 全绿 | `src/revision_spec.py`、`src/rule_baseline.py`、`rules/pcb-rules.baseline.json`、`cases/test_revision_spec.py`、`cases/test_rule_baseline.py`、`evidence/hs_bga/pcb/commit/pcb_run_report.json`（P5/P6/P10 detail）、`evidence/hs_bga/s2/summary.json`（scope） | **已验证（本轮：离线注入 + 规则基线守卫）** |
| G21 | 类型化动作 + 附加几何检查 + 同题多模型口径（阶段 3） | 23 处裸脚本调用收敛为 18 个登记动作（`rules/action-registry.json`；`CLIBridge.invoke_action` 查表 + 参数校验 + `steps/<ts>/<seq>_<action>.json`；`grep -rn "\.invoke(" src/ \| grep -v invoke_action` 仅剩兼容层 1 行并标 deprecated）；hs_bga 附加几何检查（碎线/长斜线/T 分叉/穿器件/盘中孔/板边距，阈值取 `board-profile` 的 `extra_checks`；**warn-only、不参与 P6 门**）：碎线 0 / 长斜线 0 / 盘中孔 0 / 板边距 0，穿器件 7、T 分叉 5 如实告警；多模型同题口径表 8 行（官方 4 + 聚合 4；字段含 `version_sha / sample_id / gateway_type / model_id / 是否同题复跑`；有 key 标 `PENDING_STAGE4_RERUN`、无 key 标 `NOT_PROVIDED`，阶段 3 未声称已全量复跑；仅 `official:deepseek-flash` 单家冒烟 PASS/COMMIT/llm，证据写 `.work` 不入库） | `rules/action-registry.json`、`src/action_registry.py`、`src/cli_bridge.py`、`scripts/pcb_extra_checks.js`、`evidence/hs_bga/pcb/extra_checks.json`、`scripts/run_multimodel_loop.py`、`evidence/multimodel_coverage.json`、`evidence/MULTIMODEL_COVERAGE.md`、`evidence/action_steps_sample/`、`cases/test_action_registry.py`、`cases/test_pcb_extra_checks.py`、`cases/test_multimodel_coverage.py` | **已验证（本轮：离线注入 + 真实门 1 次 + 单家冒烟）** |
| G22 | 阶段 4：统一真实重跑 + B15–B21 工具样片 + 多模型 S4 同题复跑 | ① hs_bga 统一重跑（staging → 门禁 → 提升）：原理图闭环 81/328/45 哈希相等结构 0/0、ERC 0/0/0、客户端 DRC 328 No Connection + 1 Import Changes、PCB `COMMIT`（P5/P6/P10）、强制 `ROLLBACK`（P7）、M5 L1–L4 PASS（6 层、负对照 17/17），**与 B 批次零数字漂移**（11/14 = 78.57%、DRC 46→38、DFM 2→1）；② B15–B21 七段工具样片（静态证据页 + Chrome kiosk 抓帧，1920×1280，数字读自 `facts.json`，含 `#嘉立创EDA AI生态热身赛`，mp4 存 `录制素材/hs_bga/` 不入库；分镜 `s5/storyboard.md`、抽帧核对 `s5/frame_check.json`）；③ 多模型同题复跑 **15/15 PASS**（官方网关 4 + 方舟 Code Plan 聚合网关 11，含 `glm-5.3/5.2`、`kimi-k3.1/k3/k2.6/k3-pro`、`claude-sonnet-4` 等新开放模型），`version_sha=38fd767`（代码冻结提交，其后提交仅证据/文档，`test_s4_evidence.py` 守卫 `git diff` 为空）；④ pen_mb 当前代码验证：`mode_a_stage4` safe-carrier / move+reattach 两模式 COMMIT + ECO COMMIT（写非冻结新目录） | `scripts/run_s4_rerun.py`、`scripts/s5_build_pages.py`、`scripts/s5_record.py`、`scripts/write_regression_report.py`、`evidence/hs_bga/s5/*`、`evidence/multimodel_s4/*`、`evidence/multimodel_coverage.json`、`evidence/cross_model.md` §8、`evidence/mode_a_stage4/`、`evidence/eco_stage4/`、`cases/test_s4_evidence.py` | **已验证（本轮）** |
| G23 | 可选阶段 5：负结果文档 + 离线小基准（eval/）+ 隔离复跑 | ① `NEGATIVE_RESULTS.md` 12 条四栏负结果（每条带证据路径与证据等级，`eval/test_negative_results_evidence.py` 自动校验）；② `eval/` 5 题（E1–E5）离线确定性判分、0 LLM 裁判：参考解 5/5 PASS、内置负例 41/41 判 FAIL（`pytest eval/ -q` 21 passed）；③ 原创 canary + 本地私有隐藏变体哈希承诺（`evidence/eval_s5/hidden_commitment.json`，外部不可重跑只能验承诺）；④ 隔离 clone 自复跑记录（`realHumanReview=false`，如实标注真人盲审未做）；不改代码冻结提交 `38fd767` 之后的源码目录 | `eval/`、`NEGATIVE_RESULTS.md`、`evidence/eval_s5/`、`eval/negative_results_manifest.json` | **已验证（本轮）** |

> **结构校验口径**：`validate.js` 逐条输出总数为 `structure.totalErrorCount`；
> `structure.dedupBaselineErrorCount` 是"规则+对象"去重后的基线集合，**只用于判定新增错误**。
> 两者不是同一口径，不能互相替代。DRC 同理由 `drc.baselineErrorCount` 与 `drc.newErrors` 分开记录。
> 本轮 pen_mb 母本基线：DRC 0 / 结构 0（新增 0）；历史样例 esp32-s31 基线为 DRC 1 条（`DIFFERENCEPAIRINPAIR`）/ 结构逐条 1106、去重 726。

> **G10–G12 口径（本轮实测边界，不夸大）**：
> 1. **`replace` 的真实语义是「同封装替料」，不是「跨封装换型」**。实测容差为三条硬规则：
>    引脚号集合完全一致、符号体宽度偏差 ≤5%、符号体高度偏差 ≤5%。测了 7 个 14 脚 IMU，
>    **没有一个**能同时满足后两条（如 QMI8658C 宽偏差 0%、高偏差 25%），故本轮案例
>    落在同封装无源件上（pen_mb 的 C3 100nF→1µF，均 0603 / 2 脚；自绘电容符号外框 21×17 与官方 0603 电容一致）。
> 2. **G10 的「电气属性匹配」按引脚名语义判定，未声称电气类型匹配**。实测所有器件
>    `pins[].direction` 均为 `Undefined`（含三极管、电容、二极管、LDO），电气类型数据源
>    为空，因此判据是「引脚名语义 + 别名表（`rules/eco-pin-rule.json`）+ 对照实测网表核验落点」，
>    证据里逐行标 `basis: pin-name-semantic`。
> 3. **`replace` 保留走线**：实测替换后 16 网 / 77 端一字不变，定位脚网络归属不变，
>    因此同封装替料**不需要断线重接**，规避了「先断线再接线」的错连风险。
> 4. **身份保持**：`replace` 后 `primitiveId` 与位号均不变（`identityPreserved=true`），
>    优于会丢 Unique ID 的 `remove+add` 降级路径。
> 5. **型号/料号冲突即拒**：实测模型曾写 `new_part=CL05A105KA5NQNC`（1µF）却把料号写成
>    `C19702`（实为 10µF），搜库按料号精确查会静默换错料。已在 resolve 后加独立校验
>    `resolve_identity`，冲突一律 REJECT，不做「二选一碰运气」。

> **决策边界口径**：AI 仅执行"已想好方案 → 受约束变更"的编译与落地；拓扑结构与芯片/器件选型属人的决策，不在本项目的自动化范围内。G18 中的器件由用户给定型号，经真实商城搜库（`getByLcscIds` 料号精确 / `batchSearchDevices` 关键字）核验后才落地，**不是** AI 自主选型。ECO（Mode B）同理：换哪个型号由用户给定，AI 只做契约编译、引脚映射自动求解与落地核验。

> **G9 脚注（口径不叠加）**：上表 G9 在 pen_mb 上阶段 4 同题复跑实测「4 家官方网关直连 + 方舟 Code Plan 聚合网关 11 个 model id，共 15 个全部 PASS」（`evidence/multimodel_s4/`）；另有两组**独立**的多模型证据（历史样例 esp32-s31 的 G18 生成闭环），各自计数、**不并入上述 15 个**：
> - `cross_model.md` §1.4：G18 **生成闭环**，4 家厂商官方网关直连，4 个 model id；
> - `cross_model.md` §1.5：G18 生成闭环经**火山方舟 Code Plan** 聚合网关，4 个 model id
>   （`doubao-seed-2.1-pro` / `kimi-k3.1-pro` / `glm-5.4` / `minimax-m4.1`），四家均 `COMMIT`。
>
> 三组口径互不换算，也不得相加成「16 个模型」。`kimi-k3.1-pro` 在 §1.4 与 §1.5 各出现一次，
> 属**不同接入路径**，不合并为一条。

## PCB 独立验收段 P1–P10

> PCB 走独立 P 段，不与 G1–G18 混算。状态分档同前文：已验证 / 单元测试 / 下一轮 / 未实测。

| 编号 | 判据 | 证据 | 状态 |
|---|---|---|---|
| P1 | 审查器在 `PCB2.epcb2` 上产出可复现几何与规则结果（含 sha256） | `evidence/pcb/M1/review_before.json`、`geometry_before.json` | 已验证 |
| P2 | 负对照：故意错配必须被规则检出 | `evidence/pcb/M1/negative_control.json`（`allBlocked=true`） | 已验证 |
| P3 | LLM 约束 100% 过 schema + 护栏，出现坐标/路径即拒 | `evidence/pcb/M2/constraints.json`、`bad_constraints.json`（16/16）、`evidence/pcb/M4/multimodel/` | 已验证（PCB 约束链 3 家厂商 deepseek-flash / kimi-k3.1-pro / glm-5.3 均 1 次通过且 equiv=true；intent 网名枚举度 1.0，不宣称泛化） |
| P4 | 约束 → `engineConfig` 翻译正确 | `evidence/pcb/M2/translation.json`、`M4/constraints/translation.json` | 已验证 |
| P5 | 官方 `autoRouting` 跑通，布通率可量化 | `evidence/pcb/M4/run-*/commit/route_rate_after.json`（71.43% / 70.0%） | 已验证（4/7 网，非全板） |
| P6 | 布线后 DRC 违规数不增、网表一致（逐码 + 严重度门禁） | `drc_before/after.json`、`netlist_*.json`、`pcb_run_report.json` | 已验证（14→12 / 14→11） |
| P7 | 失败后 `.epcb2` 回到 before 指纹 | `rollback.json`、`disk_persistence.json`、`M4/failure_rollback/run-*/`（真实失败）、`M4/run-*/rollback/`（强制回滚） | 已验证（① 真实失败：收紧 R5 min_track=20mil → P6 guard_failed → 自动 ROLLBACK，`forced=false`、`sha_equal/semantic_equal=true`、回滚后另开会话读回 `eda_readback.json` ok、lines=0；② `force_rollback` 注入运行；命令组 rollback 路径残 2 条线，主路径=字节级恢复） |
| P8 | 制造数据最小集 + 四级一致性 L1–L4 | `evidence/pcb/M5/{manufacture_consistency.json,negative_control.json,manufacture/*}` + `M5_FINDINGS.md` | 已验证（4/4 PASS：L1 在线/离线网表 55 引脚相等；L2 Gerber 8 层+GDD 无缺/无空；L3 去重后 17 孔==9 过孔+8 THT，逐孔径一致；L4 位号 21 三方一致；负对照 13/13；未实际下单/打板） |
| P9 | `pytest cases/ -q` 零回归 | CI 输出（104 passed / 25 skipped） | 已验证 |
| P10 | DFM 硬门：25 项 before/after 结构化结果且违规不增 | `dfm_before.json` / `dfm_after.json`（25/25 success，0 违规）、`evidence/pcb/Q6/online_dfm_crosscheck.json` | 已验证（offline-parse；Q6 在线对照**已探测**：官方 `PCB_Dfm.getDfmAvailability()` 返回 `available=false / reason=NOT_PRIVATE`，属构建限制，离线口径维持并如实标注） |

> 本项目同时包含两块板：`pen_mb` 原理图段（口径 A）与 `hs_bga` 高阶板（口径 B）。
> 两套数字各有独立证据源，**禁止相加、换算或跨小节引用**；串用会被 `cases/test_numbers_consistency.py` 守卫拦下。

## 口径 A：原理图段 · pen_mb（24 元件 / 16 网络 / 77 绑定端）

- 适用验收：G1–G16（原理图电气等价 / 负对照 / ECO / 多模型）、G19（真搬移 `move+reattach`，仅 U2 一个器件）与 P 段中的 INA199 演示板条目（21 件 / 55 焊盘 / 14 网，独立于两块主板的规模数字）。
- G19 证据：`evidence/mode_a_reattach/s1_5/`（真实闭环 MVP：移动 U2 dx=-80 + 8 脚 stub/flag 重连，16 网 / 77 端 diff=0）；canonical 冻结证据 `evidence/real_loop_report.json` 仍为 `safe-carrier`（MH1）版，未改动。
- 关键数字：**24 元件 / 16 网络 / 77 绑定端**（before / afterLayout / readback 三组一致，即 **16 网 / 77 端**）；危险探针端点 77 → 69 被正确 ROLLBACK。
- 证据：`evidence/real_loop_report.json`、`evidence/guard_real_path.json`、`evidence/layout_hazard_probe.json`、`evidence/eco/`、`evidence/multimodel/`。
- 视频分段：**B01–B08**（已录制，冻结不动）；B09–B14 为既有 PCB 段素材。

## 口径 B：高阶板 · hs_bga（81 元件 / 45 网 / 328 引脚，6 铜层 / 144 球 BGA）

- 适用验收：高阶板 `hs_bga` 的生成/叠层/高速声明与 PCB 真实闭环；证据入口 `evidence/hs_bga/README.md`，权威数字 `evidence/hs_bga/facts.json`。
- 规模事实：**81 元件 / 45 网 / 328 引脚**（真实 `lceda-pro` 导出，3 页）；**6 铜层**（层 id `[1,2,15,16,17,18]`，1.6 mm / 62.99 mil）；`U4` STM32F446ZEJ6 UFBGA144（ST 官方球位）共 **144 球**；`U5` 为 USBLC6-2SC6（SOT-23-6）；板框 2800×2200 mil。
- PCB 闭环验收（真实 EDA）：**`verdict=COMMIT`**；P5 布通率 **11/14 = 78.57%**（余 `SD_D0`、`SD_D1` 部分段）；P6 网表 digest 相等、DRC 46→38（D004 45→37、D006 1→1）、焊盘 328 不丢；P7 强制回滚 `ROLLBACK` + 叠层摘要相等；P10 DFM error 2→1、违规 148→0、BGA 项 success；落盘 `persisted=true`。
- 制造一致性（P8 六层）：L1–L4 **PASS**，`layerCount=6`，内层 15–18 Gerber 非空，负对照 17/17。
- 成本模型（S6）：`evidence/hs_bga/cost/{cost_model.json,cost_report.md}`；实测 LLM 0 次 / 算力 136.27 s，`C_total` 基准 ¥0.114、高假设 ¥1.136（单价为假设，非报价；不含 EDA 授权与人工工时）。
- 布局与标注：去耦 20 对（C6–C23 3V3 / C32 / C33，按真实 VDD 球位）39–196.4 mil 全部 ≤200，告警 **0**；SDIO 组在板右（布通 11/14）；原理图 3 页 10 个模块框 + 中文类型标题 + 19 行中文说明 + 3 条页面注记（真实客户端截图见 `evidence/hs_bga/schematic/views/`）；`scripts/sch_layout_metrics.py` 实测 TT/TB/TW/WB/BB/PT/PX/LA/LO/越框全部为 0，可见电源文本标签 0。
- 高危声明：高速五报告为 `declared only`（无铺铜）；入口缩颈 3.75 mil 属工艺折衷；等长未达标（见 s3 报告）；PCB 客户端 DRC 除 328 条未布线 No Connection 外，另有 1 条 Netlist Error（rule=Import Changes）——生成工程未经客户端「导入变更」同步的聚合提示，逐引脚网表 0 差异已复核（见 facts.json clientDrc.pcb.note）。
- 视频分段：**B15–B21** 已生成工具样片（静态证据页 + Chrome kiosk 抓帧，数字读自 `facts.json`，存 `录制素材/hs_bga/`，非实时操作录屏；分镜/口播/字幕见 `evidence/hs_bga/s5/storyboard.md`，抽帧核对见 `evidence/hs_bga/s5/frame_check.json`）。

## 验收方法

1. 离线案例由独立 pytest 文件驱动，命令见 README；真实 CLI/LLM 案例需 `RUN_REAL_CLI=1` / `RUN_REAL_LLM=1`，否则 skip 并标注 BLOCKED，**不得用离线结果冒充**。
2. 断言失败即判该目标未达成；证据文件由测试运行自动生成。
3. 负对照门是硬门：真实改动必须使 diff≠0；若 diff 仍为 0，说明循环论证未破，禁止宣称 G1/G5。
4. 危险布局探针必须被 ROLLBACK：本轮 pen_mb 的 U2（MPU-6050 模块，8 个有线引脚）移动 200 单位后 8→0 个有线引脚、端点 77→69，证明护栏能识别"元件脱离导线"的真实电气破坏。
5. DRC/结构门禁采用相对基线口径：pen_mb 基线 DRC 0 / 结构 0；历史样例 esp32-s31 自带 `DIFFERENCEPAIRINPAIR`（1 条）与结构告警（逐条 1106 / 去重 726），只拦新增错误，不谎称绝对零错误。
6. 多模型验证使用**同一作品版本、同一组测试样例、同一条意图**（"把 I2C 相关器件聚拢，其它别动"），每个 model id 跑一次完整真实 CLI 闭环，通过标准为：`status=PASS`、`verdict=COMMIT`、`intentSource=llm`、`layoutDiff.equivalent=true`、负对照 `equivalent=false`、`diskEvidence.persisted=true`。
   **口径说明**：「同一条意图」指**输入意图**相同；多模型这 4 条闭环实际执行的布局载波是 0 引脚图元 `MH1`（安装孔，`safe-carrier` 模式），scope 内有引脚元件未移动，故这些 `layoutDiff.equivalent=true` 证明的是"改布局不破坏电气"的护栏，**不等于已经完成器件聚拢**（见 `evidence/layout_decision.json` 与 README「已知限制」）。单器件真搬移 `move+reattach` 的证据见 G19（`evidence/mode_a_reattach/s1_5/`，仅 U2 一个器件）。
   阶段 4 同题复跑在 pen_mb 上实测 **4 家厂商官方网关直连**：DeepSeek `deepseek-flash`、Kimi `kimi-k3.1-pro`、智谱 `glm-5.3`、MiniMax `MiniMax-M3.1-Flash`。
   另：**1 个聚合网关**（火山方舟 Code Plan）下 11 个 model id（`doubao-seed-2.1-pro` / `glm-5.4` / `glm-5.3` / `glm-5.2` / `kimi-k3.1-pro` / `kimi-k3.1` / `kimi-k3` / `kimi-k2.6` / `kimi-k3-pro` / `minimax-m4` / `claude-sonnet-4`）阶段 4 已在 pen_mb 同题复跑通过，单独列示、不与官方网关混算；`evidence/multimodel/` 旧目录为历史样例 `esp32-s31` 证据，原样保留。逐条实测记录见 `evidence/cross_model.md` §8。
7. 密钥只经环境变量注入（`DEEPSEEK_API_KEY` / `KIMI_API_KEY` / `ZHIPU_API_KEY` / `MINIMAX_API_KEY` / `ARK_API_KEY` 等），证据文件字段白名单脱敏。
   `scripts/check_no_secrets.py` 提供四层检测（精确 key / 滑段 / 格式正则含 `ve-` 与 `id.secret` / 高熵兜底），覆盖 worktree、tracked、history、evidence、stdin 五个扫描面；`cases/test_no_secrets.py` 作为硬门，0 命中。
8. 落盘结论以 `disk_persistence.json` 的 sha256 差异为准；`save()` 返回值与 `probeError` 均不作为依据。

