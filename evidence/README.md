# 证据分层说明

本目录的证据分三层，**不得混用**：

> **路径占位符约定**：证据里的绝对路径一律脱敏为
> `<REPO>`（本仓库根）、`<PRISTINE>`（只读母本工程）、`<HOME>`（用户家目录）、`<WORKSPACE>`（工作区）。
> 由 `src/redact.py` 在写入时替换，覆盖正斜杠 / CLI 翻倍 `//` / 反斜杠 / JSON 转义 `\\` 四种形态。
>
> **历史已重写（2026-12-10）**：早期提交曾含真实用户名路径，已用 `filter-branch` 清除并强制推送，
> 旧 SHA 作废。若你手上有旧克隆，请重新 clone。核对方式：`python scripts/check_no_secrets.py --scope personal`。

## 1. 真实 CLI 证据（本轮新增，最高优先级）

由 `lceda-pro` 对原创母本 `pen_mb.eprj3`（`examples/pen_mb/`，24 元件 / 16 网 / 77 端）副本的真实操作产生：

| 文件 | 说明 |
|---|---|
| `logs/cli_*.json` | 每次 CLI 调用的原始 stdout/stderr 信封留证 |
| `netlist_before.json` | 真实 CLI 导出的基线网表 |
| `netlist_after_negative.json` | 真实改位号后导出（负对照，diff≠0） |
| `netlist_after_revert.json` | 回退后导出（diff=0） |
| `netlist_after_layout.json` | 安全布局改动后导出（diff=0） |
| `netlist_readback.json` | 保存后读回导出（哈希一致） |
| `negative_control.json` | 循环论证破除证明 |
| `layout_hazard_probe.json` | 危险布局被护栏 ROLLBACK 的安全测试 |
| `guard_real_path.json` | 真实路径护栏汇总 |
| `real_loop_report.json` | 真实闭环总报告（含 DRC/结构相对基线判定、网表规模、落盘判定） |
| `disk_persistence.json` | 落盘证据：preSave / postSave 指纹差异 + 与母本的差异（替代无效的 `diskChangedFiles`） |
| `layout_decision.json` | 布局载波选择依据：LLM scope 中有引脚元件被拒绝，改用 0 引脚真实图元 |

## 1.1 工作区卫生（本轮新增的真实教训）

真实闭环与危险探针都要求 `pristine_dir`，运行前先从只读母本重置工作副本。

不加这一步会出真问题：上一轮移动 U2 后的状态被保存进 `ESP32-S31.esch2`，
下一轮导出的 "before" 就变成被污染后的数字（如危险探针实测端点 **77 → 69**；母本为 **16 网 / 77 端**），
于是危险探针"再移 200 单位"检测不到新破坏，误报 `MISSED_HAZARD`。

这也解释了历史上评审看到的数字矛盾（母本 16 网/77 端与污染后 69 端并存）：根因是工作副本被污染，
不只是文档口径问题。现在 `real_loop_report.json` 的 `netlistStats` 会同时给出
before / afterLayout / readback 三组数字，并附 `workspaceReset` 溯源。

## 2. 真实 LLM 证据

`llm_call.json` 是 **canonical 证据**：只记录真正驱动已验收改版的那一通 DeepSeek 调用，
`mode=llm`、`success=true`。字段白名单为
`provider/model/api_version/endpoint/timestamp/success/mode/fallback_reason/latency_ms/usage/prompt/response_raw/compiled/context_summary/finish_reason/reasoning_chars/adaptations/derived_fields`。
**不含 `apiKey` / `Authorization`**。

脱敏检查由 `scripts/check_no_secrets.py` 负责，四层检出（精确 key / 滑段 / 格式正则含
`ve-` 与 `id.secret` / 高熵兜底）、五个扫描面（worktree / tracked / history / evidence / stdin）。
注意：厂商 key 格式不统一（Kimi 是 `sk-ms-`、MiniMax 是 `ve-`、智谱是 `id.secret`），
只靠 `sk-` 正则会漏检，因此以"从配置读真实 key 做精确匹配"为主。
`cases/test_no_secrets.py` 是硬门；`cases/test_llm_client.py::test_no_secret_leak` 复用同一套规则。

`llm_call_fallback.json` 是 **sidecar 诊断证据**：离线测试、无 key 调用或真实调用失败时的
fallback 记录。它不会覆盖 canonical 证据，以免把成功留证冲成 `mode=fallback`。

`context_summary` 记录本次调用实际看到的网表窗口：`focus_tokens` / `focus_nets` 证明
SDA/SCL 等意图点名网络被强制前置，不受字母序截断影响。模型统一为 `deepseek-flash`
（WorkBuddy `models.json` 中的 DeepSeek-V4.1-Flash id）。
因为该模型是推理模型，`max_tokens` 默认 8000：预算过小时 `reasoning_content` 会吃满额度、
`content` 为空，契约无法解析，属于已知失败模式（见 sidecar）。

### 2.1 多模型证据（`multimodel/`）

`evidence/multimodel/<provider>_<model>/` 存放各模型的完整闭环证据，
每个 model id 一套独立目录，互不覆盖：

| 文件 | 说明 |
|---|---|
| `llm_call.json` | 该模型真实意图编译留证（`mode=llm`、`provider`、`model`、`adaptations`、`reasoning_chars`、`derived_fields`） |
| `real_loop_report.json` | 该模型的真实闭环总报告 |
| `netlist_*.json` | 该模型闭环各阶段真实网表（存档为 `.json.gz`，用 `unpack_evidence.py` 还原） |
| `negative_control.json` / `guard_real_path.json` / `disk_persistence.json` | 负对照、护栏、落盘证据 |
| `logs/cli_*.json` | 该模型闭环的 CLI 调用日志（独立 log_dir，避免日志名冲突；存档为 `.json.gz`） |
| `MANIFEST.sha256.json` | 原始文件名 → 压缩包 / 原始 sha256 / 压缩前后字节 |

**统一的证据形态（7 个目录一致）**：

| 类别 | 形态 | 原因 |
|---|---|---|
| 结论性证据（`real_loop_report` / `negative_control` / `guard_real_path` / `disk_persistence` / `llm_call` / `layout_decision`） | 明文 JSON | 评审可直接打开核验 |
| 大体积证据（`netlist_*.json` / `logs/cli_*.json`） | `.json.gz` + `MANIFEST.sha256.json` | 每套 5.6MB → 约 670KB（-88%） |

压缩形态**不依赖解压即可核验**：`MANIFEST.sha256.json` 记录的是**压缩前内容**的 sha256。

```bash
python scripts/unpack_evidence.py --all --verify   # 还原并对照 sha256
python scripts/pack_evidence.py --all              # 重新压缩（幂等）
```

**canonical 仍只有一份**：`evidence/llm_call.json` 始终是 DeepSeek 的那一通调用。
多模型证据靠目录隔离，不会写入 canonical；`provider_evidence_path()` 的判据是
「完整路径是否等于 canonical」，显式传入的隔离路径一律原样返回。

## 3. 离线单元测试产物（不构成真实 EDA 联调证据）

`integrity.json`、`intent_mapping.json`、`equivalence_report.json`、`diffs/equivalence.json`、
`logs/readback.log`、`logs/reject.log`、`logs/validate.log`、`cross_model.md`
均由 fixtures 驱动，仅验证代码逻辑。

## 基线工程自带问题（如实记录）

- DRC：`DIFFERENCEPAIRINPAIR`（MIC/USB 差分对）等，基线即存在。
- `validate.js`：示例工程自带 1106 条 `LINE references missing WIRE` 结构告警。
- 门禁口径：**不得新增错误**，不宣称"绝对 0 错误"。


## 4. PCB 阶段证据（P1–P10，与原理图 G 段独立）

- `pcb/S0/`：8 项 API 探针（决定 M3 造板路线）；`pcb/S0_FINDINGS.md`
- `pcb/M1/`：审查器 R1–R5 + DFM 25 项 before 基线 + 负对照（`negative_control.json`）；`M1_FINDINGS.md`
- `pcb/M2/`：约束链（LLM 约束 / 翻译 / 16 条负对照）；`M2_FINDINGS.md`
- `pcb/M3/`：INA199 before/after 板的离线构建与在线打开验证；`M3_FINDINGS.md`
- `pcb/M4/`：官方 `startAutoRouting` 两轮（4 网 / 7 网）、约束链、`rollback_probe.json`；`M4_FINDINGS.md`、`M4_PRECHECK.md`、`M4_ROLLBACK_PRECHECK.md`
- `pcb/M5/`：制造数据（`manufacture/{gerber.zip,bom.csv,pnp.csv,netlist_online.json,layers.json,vias_online.json,offline_*}`）+ `manufacture_consistency.json`（L1–L4）+ `negative_control.json`（13 例）+ `pcb_mfg_report.json` + `logs/`；`M5_FINDINGS.md`
- `pcb_cases/`（仓库根）：上述各阶段的 pytest；`RUN_REAL_CLI_PCB=1` / `RUN_REAL_LLM_PCB=1` 才跑在线门，离线默认 skip 并标注，**不得用 offline-parse 冒充在线结果**。

口径：`drc_*.json` 的 `tier=offline-parse`（`scripts/pcb_drc_full.js --mode routed` 保证 before/after 同规则集）；DFM 25 项同为移植阈值自算；Q6 已探测官方 `PCB_Dfm.getDfmAvailability()` 返回 `NOT_PRIVATE`（无在线对照）。大文件板快照用 `.gz`，每个运行目录有 `MANIFEST.sha256.json` 覆盖全部文件。
- `pcb/M4/multimodel/`：PCB 约束链多模型（3 家）补测 + `summary.json`（含 intent 枚举度/knownLimitation）。
- `pcb/Q6/online_dfm_crosscheck.json`：官方 `PCB_Dfm.getDfmAvailability()` 探测结果（`available=false / NOT_PRIVATE`）；`pcb/M4/failure_rollback/run-*/`：真实失败（guard_failed）自动回滚证据 + `eda_readback.json`。

---

## 口径 A：原理图段 · pen_mb（24 元件 / 16 网络 / 77 绑定端）

- 本文件 §1–§3 的 `evidence/` 根目录证据、`evidence/multimodel/*`、`evidence/eco/*` 均属此口径。
- 规模口径：**24 元件 / 16 网络 / 77 绑定端**（`evidence/real_loop_report.json` 的 `netlistStats`）；危险探针实测 **16 网 / 77 端 → 77 → 69**。
- G19 真搬移证据：`evidence/mode_a_reattach/`（`s1_1/analysis.json` 几何勘察；`s1_2/` pen_mb 挂网探针 V1/V2；`s1_3/` 单步移动+重连；`s1_5/` 完整真实闭环 `move+reattach`：移动 U2 dx=-80、8 脚 stub/flag 重连、16 网 / 77 端 diff=0）。canonical 冻结证据 `evidence/real_loop_report.json` 仍为 `safe-carrier`（MH1）版，未改动。
- 视频分段：**B01–B08**（已录制并冻结）；B09–B14 为既有 PCB 段素材。

## 口径 B：高阶板 · hs_bga（81 元件 / 45 网 / 328 引脚，6 铜层 / 144 球 BGA）

- 全部证据在 `evidence/hs_bga/`：索引见 `evidence/hs_bga/README.md`，权威事实 `evidence/hs_bga/facts.json`，全树哈希 `evidence/hs_bga/MANIFEST.sha256.json`（`python scripts/hs_bga_evidence_manifest.py --verify` 可复核）。
- 规模与实测：**81 元件 / 45 网 / 328 引脚**（真实 `lceda-pro` 导出，3 页）；**6 铜层**（层 id `[1,2,15,16,17,18]`）；`U4` STM32F446ZEJ6 UFBGA144 共 **144 球**；`pcb/commit` 为 **`verdict=COMMIT`**（布通率 **11/14 = 78.57%**，DRC 46→38，DFM error 2→1，布局 R3 20 对告警 0），`pcb/rollback` 为 `ROLLBACK` 且 P7 通过，`pcb/m5` 为 L1–L4 **PASS**（`layerCount=6`，负对照 17/17）。
- `schematic/` 为真实 CLI 原理图闭环（3 页 / 81 件 / 328 引脚 / 45 网，before 与 readback 哈希相等）；`s4/` 为全量回归与冻结校验。
- 视频分段：**B15–B21** 已生成工具样片（静态证据页 + Chrome kiosk 抓帧，数字读自 `facts.json`，存 `录制素材/hs_bga/`，非实时操作录屏；分镜/口播/字幕见 `evidence/hs_bga/s5/storyboard.md`，抽帧核对见 `evidence/hs_bga/s5/frame_check.json`）。
