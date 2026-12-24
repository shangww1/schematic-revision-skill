# 多模型同题复跑口径表（阶段 3 建表；阶段 4 回填实测）

> 由 `scripts/run_multimodel_loop.py` 生成；本表只含口径与状态，**不含任何密钥内容**。
> 口径：同一作品版本（`version_sha` = git HEAD）、同一组测试样例（`sample_id`）、同一条意图；
> 官方网关与聚合网关分开列示、不混算；通过标准见 `ACCEPTANCE.md` G9。

- 当前 HEAD（建表时）：`7486fc64553b2f644d0add7fe5c4308091be24c1`
- sample_id：`pen_mb-24c-16n-77e`
- 统一意图：把 I2C 相关器件聚拢，其它别动

| 网关类型 | vendor | provider | model_id | 密钥（来源/状态） | 是否同题复跑 | version_sha | sample_id | 状态 | 证据目录 |
|---|---|---|---|---|---|---|---|---|---|
| official | DeepSeek | deepseek | `deepseek-flash` | models.json / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/deepseek_deepseek-flash` |
| official | 月之暗面 | kimi | `kimi-k3.1-pro` | models.json / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/kimi_kimi-k3.1-pro` |
| official | 智谱 | zhipu | `glm-5.3` | models.json / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/zhipu_glm-5.3` |
| official | MiniMax | minimax | `MiniMax-M3.1-Flash` | models.json / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/minimax_MiniMax-M3.1-Flash` |
| aggregator | 字节（火山方舟 Code Plan） | ark | `doubao-seed-2.1-pro` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_doubao-seed-2.1-pro` |
| aggregator | 智谱（火山方舟 Code Plan） | ark | `glm-5.4` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_glm-5.4` |
| aggregator | 月之暗面（火山方舟 Code Plan） | ark | `kimi-k3.1-pro` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_kimi-k3.1-pro` |
| aggregator | MiniMax（火山方舟 Code Plan） | ark | `minimax-m4` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_minimax-m4` |
| aggregator | 智谱（火山方舟 Code Plan） | ark | `glm-5.3` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_glm-5.3` |
| aggregator | 智谱（火山方舟 Code Plan） | ark | `glm-5.2` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_glm-5.2` |
| aggregator | 月之暗面（火山方舟 Code Plan） | ark | `kimi-k3.1` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_kimi-k3.1` |
| aggregator | 月之暗面（火山方舟 Code Plan） | ark | `kimi-k3` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_kimi-k3` |
| aggregator | 月之暗面（火山方舟 Code Plan） | ark | `kimi-k2.6` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_kimi-k2.6` |
| aggregator | 月之暗面（火山方舟 Code Plan） | ark | `kimi-k3-pro` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_kimi-k3-pro` |
| aggregator | Anthropic（火山方舟 Code Plan） | ark | `claude-sonnet-4` | env / PROVIDED | true | `7486fc64553b2f644d0add7fe5c4308091be24c1` | pen_mb-24c-16n-77e | PASS | `evidence/multimodel_s4/ark_claude-sonnet-4` |

## 状态汇总

| 状态 | 行数 |
|---|---|
| PASS | 15 |

> 说明：`PENDING_STAGE4_RERUN` = key 已提供、等待阶段 4 代码冻结后统一重跑；
> `NOT_PROVIDED` = 本机未提供 key（不得写成已复跑）；`PASS/FAIL` = 已按同题同版本实测回填。
> 实测时若某家失败，如实记录 FAIL 与原因，不隐藏、不重写成通过。
