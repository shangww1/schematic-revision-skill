# S6 成本模型：`hs_bga` 的 AI 直接成本（`C_total = C_llm + C_compute`）

> 日期：2026-12-20；权威数据：`cost/cost_model.json`。
> **口径红线**：单价全部是**假设值**，不是任何厂商报价，不得用于对外询价/报价；
> 结论只在「仅 AI 直接成本」口径下成立 —— 计入 EDA 商业授权与人工工时后不可比。

## 1. 结论（先说结果）

- **`hs_bga` 本轮生成链的 LLM 成本实测为 0**：生成器 → 原理图闭环 → PCB 自动布线（`constraints=None`，
  `translation.json` 的 `source=key_nets`）→ M5 制造导出 → 真实 DRC，整条链路未发任何 LLM 请求。
- **唯一有量的是算力/墙钟**：6 个实测步骤合计 **136.27 s（2.271 min）**。
  - 基准假设（0.05 元/min）→ `C_total ≈ ¥0.114`
  - 高假设（0.5 元/min）→ `C_total ≈ ¥1.136`
- 若未来把「意图编译」一步换成 LLM（仓库内真实一次调用的实测 token：prompt 1115 / 缓存 896 / completion 474，
  合计 1589），单次成本约 **¥0.0011（基准）～¥0.0047（高假设）**，相对算力成本可忽略。

## 2. 实测输入

### 2.1 算力（墙钟，本轮真实计时）

| 步骤 | 秒 | 来源 |
|---|---:|---|
| `build_hs_bga_demo.js --force`（生成原理图 + PCB） | 4.20 | 本轮 `time` |
| `sch_layout_metrics.py`（离线几何度量） | 0.45 | 本轮 `time` |
| 真实 `lceda-pro` 原理图闭环（`test_real_cli_schematic_loop`） | 29.95 | 本轮 pytest |
| 真实 DRC 双跑（`run_client_drc.py`：`SCH_Drc` 逐页 + `PCB_Drc`） | 35.30 | 本轮 `time` |
| 真实 PCB 闭环 COMMIT（`run_pcb_route`） | 35.44 | `pcb/commit/pcb_run_report.json` `timingMs=35444` |
| 真实 M5 制造导出（`pcb_mfg.run_mfg`） | 30.93 | `pcb/m5/pcb_mfg_report.json` `timingMs=30930` |
| **合计** | **136.27** | `cost_model.json → measured.compute` |

### 2.2 LLM（实测 token）

- `hs_bga` 本链路：**0 次调用、0 token**（证据见 `measured.llm`）。
- 参考值（非 hs_bga 成本，仅用于敏感性）：`evidence/llm_call.json` 的一次真实 intent 编译调用
  （provider=deepseek，model=deepseek-flash）：prompt 1115（cache hit 896）/ completion 474 / total 1589。

## 3. 假设与两档情景

| 假设项 | 基准 | 高假设（上限） |
|---|---|---|
| 输入 token 单价（元/百万） | 0.5 | 2.0 |
| 缓存命中输入单价（元/百万） | 0.1 | 0.5 |
| 输出 token 单价（元/百万） | 2.0 | 8.0 |
| 算力单价（元/分钟） | 0.05（自有设备电费+折旧） | 0.5 |

| 情景 | `C_llm`（hs_bga） | `C_compute` | `C_total` |
|---|---:|---:|---:|
| 基准 | ¥0.000000 | ¥0.113558 | **¥0.113558** |
| 高假设 | ¥0.000000 | ¥1.135583 | **¥1.135583** |

## 4. 敏感性分析

| 因子 | 基准 → 高假设 | 对 `C_total` 的影响 |
|---|---|---|
| LLM 单价 | 0.5/2.0 → 2.0/8.0 元每百万 token | hs_bga 实测 0 次调用 ⇒ **无影响**；若引入 1 次参考调用则为 ¥0.0011 → ¥0.0047 |
| 算力单价 | 0.05 → 0.5 元/分钟（×10） | `C_total` 同比例 ×10（¥0.114 → ¥1.136） |
| 墙钟耗时 | 136.27 s → ×2（慢机/冷启动） | `C_total` 同比例 ×2 |

**结论**：在「仅 AI 直接成本」口径下，`hs_bga` 的单次生成成本几乎全部来自真实 EDA 墙钟（百秒量级），
LLM 费用可忽略（本链路为 0）。成本对算力单价与耗时高度线性，对 token 单价不敏感。

## 5. 未计入（因此不可与商业工具/人工报价比较）

- EDA 商业授权（嘉立创 EDA 专业版）；
- 人工设计、评审、调试工时；
- 打板费与元器件采购（BOM 参考价未做：价格随渠道/批次波动，且本目录红线要求不得写成真实报价）；
- 模型侧 GPU 折旧（本链路无 LLM、无训练）。

## 6. 重算方式

```bash
# 6 个步骤的墙钟直接来自本轮实测；重跑后按上面 §2.1 更新 measured.compute（秒数）
python - <<'PY'
# 例：改一项后重算
# C_compute = 合计秒/60 × 假设单价；C_llm 用 (miss×in + cached×in_cached + out×out_rate)/1e6
PY
```
