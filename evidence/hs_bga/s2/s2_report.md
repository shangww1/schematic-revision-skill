# S2 实施报告 · 高速能力（2026-12-19）

> 依据：`probe_report.md`（P0 GO）与 S1 产出（`examples/hs_bga/`，6 层 1.6mm 叠层）。
> 本阶段完成 highspeed.js + 约束 schema + 约束校验/翻译/意图扩展 + 五份度量报告。

## 1. 步骤完成情况

| 步骤 | 内容 | 结果 |
|---|---|---|
| S2-1 | `scripts/lib/highspeed.js`：微带/带状线阻抗闭式公式 + 二分法反解；差分 Zdiff 与反解；叠层读取；等长/参考平面/串扰；五类报告函数 | 完成，`--selftest` **12/12** 通过 |
| S2-2 | `rules/pcb-constraint-schema.json`：新增 `impedance[]` / `length_groups[]` / `reference_planes[]` / `stackup[]`，并给 `diff_pairs[]` 增 `target_impedance_ohm` / `gap_mil` / `length_tolerance_mil` | 完成，schema 校验通过 |
| S2-3 | `src/pcb_constraints.py`（board 校验 + LLM 提示词规则 10/11）、`src/pcb_translate.py`（FIELD_MAP_SPEC 增 5 行 `declared_only`、`_present_fields`、`counts`、告警）、`scripts/lib/intent.js`（I009–I012） | 完成 |
| S2-4 | `scripts/highspeed_report.js` + `evidence/hs_bga/s2/` 五份报告 | 完成 |

## 2. 算法（闭式近似，非 2D 场解）

- 微带 `Z0 = 87/√(Er+1.41)·ln(5.98·H/(0.8·W+T))`
- 带状 `Z0 = 60/√Er·ln(4·b/(0.67π·(0.8·W+T)))`
- 差分 `Zdiff = 2·Z0·(1 − 0.48·e^(−0.96·S/H))`
- 反解：二分法（80 次迭代，误差 < 0.01 Ω，见自测 `microstrip inverse` / `stripline inverse` / `diff pair inverse`）

## 3. 真实 hs_bga 五份报告（`evidence/hs_bga/s2/`）

**口径**：`hs_bga` 为 placement-only（`build.js` 不布线不铺铜），故所有报告均为
**`declared only` / `no_copper`**，只做"叠层 → 线宽解算"的声明级估算，不谎称 measured。

| 报告 | 内容 |
|---|---|
| `impedance_report.json` | 12 个单端网（SDIO 6 + QSPI 6，目标 50 Ω），每网给逐层解算表 |
| `diff_pair_report.json` | USB 差分对（90 Ω diff，gap 6 mil），逐层反解线宽 |
| `length_match.json` | 3 个等长组：USB_HS（±5 mil）、SDIO（±20）、QSPI（±20） |
| `reference_plane.json` | 2 个参考平面：GND@layer15、3V3@layer18（当前无铺铜 → `no_copper`） |
| `crosstalk.json` | 规则"边沿间距 < 3H 且平行重叠 ≥ 50 mil"；无铜 → `no_copper`，0 对 |

### 3.1 叠层几何（`highspeed.readStackup` 实测，来自 `examples/hs_bga/pcb/PCB1.epcb2`）

| 层 | 类型 | 几何 | H (mil) | Er | T (mil) |
|---|---|---|---|---|---|
| 1 (Top) | microstrip | 参考 L2(15) | 13.5 | 4.3 | 1.379 |
| 15 (Inner1) | stripline | 相邻 L1/L3 | 21.5 | 4.3 | 1.378 |
| 16 (Inner2) | stripline | 相邻 L2/L4 | 16.0 | 4.3 | 1.378 |
| 17 (Inner3) | stripline | 相邻 L3/L5 | 16.0 | 4.3 | 1.378 |
| 18 (Inner4) | stripline | 相邻 L4/L6 | 24.434 | 4.43 | 1.378 |
| 2 (Bottom) | microstrip | 参考 L5(18) | 16.434 | 4.5 | 1.378 |
| 总厚 | — | — | **62.99 mil = 1.6 mm** | | |

### 3.2 关键解算结果

- **50 Ω 单端**（SDIO / QSPI，设计声明宽 8 mil）：最接近的层是 **L18 内层 8.31 mil**；L16/L17 需 5.03、L15 需 7.35；表层微带需 23.8–28.7 mil。
- **90 Ω 差分对**（USB，gap 6 mil）：L1 微带需 **14.96 mil**、L2 需 16.66；内层带状线仅 **1.94–2.84 mil**。
- ⚠️ **工程提示**（如实记录）：内层带状线 90 Ω 差分所需线宽 1.94–2.84 mil 低于工艺最小 3.54 mil（`min_trace_width_mil`），故 USB 差分对**应走 L1/L2 微带**（约 15–17 mil）或改叠层介质厚度；这是 S2 解算发现的真实约束，供 S3 约束与布线参考。

### 3.3 差分阻抗语义修正（重要）

原设计 `nets.USB_DP.impedance = 90` 对差分对成员表示的是**差分目标**（USB2.0 HS = 90 Ω 差分），而非单端 90 Ω。
`highspeed_report.js` 已按此语义拆解：差分对成员不进单端 `impedance` 列表，而写入 `diffPairs[].targetZdiff`。
（若按单端 90 Ω 解，会得到 0.5 mil 这类不可制造的参数。）

## 4. 约束链扩展（S2-3）

- 样本：`constraints_sample.json`（6 层板：4 个 net_class、6 个 layer_dir、1 差分对 + 3 新字段、12 个 impedance 目标、3 个等长组、2 个参考平面、11 行叠层）
- `pcb_constraints.check_constraints(...)` → **passed=true**（schema / geometry / board 三层全过）
- `pcb_translate.translate(...)` → `engineConfig` 只有 `classes / extraPairs / layers / pairClasses / skipNets`；
  新字段 **不进 engineConfig**，`field_map` 5 行 `tier=declared_only`、`present=true`；`skipped` 记录 19 条声明；`warnings` 含"declared_only"提示
- 板况校验新增负向拦截：`UNKNOWN_NET`（impedance 网名）/ `UNKNOWN_LAYER`（reference_planes、impedance layer_id）/ `LENGTH_GROUP_TOO_SMALL` / `IMPEDANCE_RANGE` / `DUPLICATE_GROUP_NAME` / `STACKUP_KIND`
- `intent.js`：I009（阻抗网不存在/越界）、I010（差分对缺成员或成员未用）、I011（等长组 <2 个有效成员）、I012（参考平面层不是已启用铜层，warn）

## 5. 自测与测试

| 测试 | 结果 |
|---|---|
| `node scripts/highspeed_report.js --selftest` | **12/12**（公式 3 + 反解 3 + 并行间距/点在多边形 2 + 合成铜线实测 5：impedance measured、diff pair measured、length group measured、reference plane coverage measured、crosstalk detects close pair） |
| `pytest cases/test_hs_bga_highspeed.py` | **11 passed** |
| `pytest cases/`（全量离线） | **115 passed, 25 skipped**（上一阶段 104 passed → 新增 11） |

自测中的"实测"部分使用**合成铜线夹具**（临时副本追加 LINE/VIA/POUR 记录，跑完即删），仅证明测量路径可用；不构成对 `hs_bga` 已布线的声称。

## 6. 已知环境问题（非本次改动）

`pcb_cases/test_pcb_m2_translate.py` / `test_pcb_m2_constraints.py` 在本副本有 28 个 error：fixture 依赖 `.work/probe-persist/pcb/PCB2.epcb2`（INA199 探针板工作副本），本副本创建时未复制 `.work`，属**既有环境缺口**；`cases/` 全量仍绿。

## 7. 证据文件

| 文件 | 内容 |
|---|---|
| `impedance_report.json` | 12 个单端目标 + 逐层解算表 |
| `diff_pair_report.json` | USB 差分对 + 逐层反解 |
| `length_match.json` | 3 个等长组 |
| `reference_plane.json` | 2 个参考平面覆盖检查 |
| `crosstalk.json` | 串扰规则与结果 |
| `summary.json` | 计数与档位汇总 |
| `constraints_sample.json` / `translation_sample.json` | 6 层约束链样本与翻译结果 |
