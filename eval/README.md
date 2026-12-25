# eval/ — 离线确定性小基准（5 题：E1–E5）

> 这是**可选阶段 5** 的小基准：给「受约束的工程改版 / 护栏判读」出一组可复跑的题，
> 每题 = **意图 + 输入快照 + 检查脚本 + 期望判定**。判分**全部离线、确定性、0 LLM 裁判**：
> 只读 `eval/cases/<case>/snapshot/` 的静态 JSON 快照，调用仓库 `src/` 里的纯函数做布尔断言。

## 1. 环境要求

- Python **3.11+**，需安装 `pytest` 与 `jsonschema`（`pip install pytest jsonschema`）。
- **不需要** node、不需要嘉立创 EDA 客户端、不需要任何 LLM key、**判分不联网**。
  （快照在准备期已完成离线解析；E3 的板况摘要是预先导出的 JSON。）

## 2. 跑一遍（自检）

```bash
python -m pytest eval/ -q          # 参考解 5/5 通过 + 内置负例全部被判 FAIL + 清单/承诺校验
python eval/run_eval.py --check    # 比对 evidence/eval_s5/public_run.json 是否与当前结果一致
python eval/grader.py --reference  # 参考解打分：应 total=100、cases_passed=5/5
```

预期：`21 passed`；`reference 5/5, negatives blocked 41/41`。

## 3. 给外部答案打分

候选答案目录约定：`<dir>/E1.json … E5.json`（每题一个 JSON，字段见各题 `prompt.md`）。

```bash
python eval/grader.py --answers <dir> --out result.json
python eval/grader.py --answers <dir> --case E1   # 只判一题
```

输出 JSON（`schema: s5-eval-grade/1`）字段：每题 `passed` / `score(0–100)` / `checks` / `reason_codes`，
`total` 为 5 题得分均值；**不写时间戳、不写绝对路径**，同输入两次运行字节一致。
缺题记 `MISSING_ANSWER`，损坏 JSON 记 `INVALID_ANSWER_JSON`，均判 FAIL（退出码 1）。

## 4. 五道题

| 题 | 考察点 | 输入快照来源（真实证据派生） | 怎么判 |
|---|---|---|---|
| E1 | `safe-carrier` 规格契约（MH1 0 引脚载体）与诚实边界 | `evidence/real_loop_report.json` + `negative_control.json` | `build_spec` 重算 `spec_id`；`spec_gate`；`criteria_check`；且判据须含 `carrier_not_in_scope`、**不得**含 `intent_fulfilled` |
| E2 | `move+reattach` 真搬移 U2（dx=-80）与危险探针辨析 | `evidence/mode_a_reattach/s1_5/` + `evidence/layout_hazard_probe.json` | `spec_gate`/`criteria_check` 全过；用快照网表 `diff_nets`/`pin_landing` 独立复算；危险探针必须判 `ROLLBACK`（8→0、77→69） |
| E3 | PCB 约束门（禁几何字段 + 板况校验）与规则基线不可放宽 | `examples/hs_bga/pcb/PCB1.epcb2` 的板况摘要（`board_summary.json`） | `check_constraints` + `validate_no_geometry` + `board_id` 匹配；判分器另用内置 16 条负对照自证非恒真；`rule_baseline.verify_rules_file` 基线须 `match` |
| E4 | Mode B ECO 三重护栏（G10–G12）+ 跨封装替料拒料 | `evidence/eco_stage4/eco-s4-3675782/` 网表 + `evidence/eco/s0_target_BMI270.json` 探针 | `validate_eco_contract`；`evaluate_eco` 须 G10/G11/G12 全过且 `verdict=COMMIT`；`negative_control` 必须 `blocked`；跨封装判定须 `REPLACE_REJECTED` |
| E5 | M5 六层制造一致性复算 + 诚实指标汇总（禁夸大） | `evidence/hs_bga/pcb/m5/manufacture/` 8 文件 + `route_rate_after.json` + `s2/summary.json` + `client_drc.json` 摘要 | 判分器用快照 `parse_*` + `evaluate_all(config={"layerCount":6})` 独立重算；逐项核对层数、`declared only`、布通率 11/14、`Import Changes=1`、`No Connection=328` |

每题目录结构：`prompt.md`（题面 + canary）、`snapshot/`（只读输入 + `manifest.json` 记录 sha256 与 `derived_from`）、
`check.py`（公开判据函数 `grade(answer) -> dict`）、`reference.json`（参考解）、`wrong/*.json`（内置负例，**必须全被判 FAIL**）。

## 5. 判分模型（为什么不是 LLM 裁判）

- 每题 `check.py` 只调用 `src/` 已有纯函数（`revision_spec` / `netlist_diff` / `eco_guards` / `eco_compiler` / `pcb_constraints` / `rule_baseline` / `pcb_mfg_validate`）并对结构化字段做布尔/集合断言；
- `eval/conftest.py` 对每个测试强制 `LLM_ENABLED=0`、删除 `LCEDA_PRO_EXE`、把 `intent_compiler` 证据路径重定向到 `tmp_path`、并**阻断 socket 外连**；
- 输出统一 `sort_keys=True`，不含 `generatedAt`/时间戳；时间相关字段（如 `evaluate_all` 的 `generatedAt`）只抽取判定字段、不透传。

## 6. 隐藏层（本地私有）与哈希承诺

主规划要求「隐藏检查不进公开仓库或加 canary」。本项目是**公开仓库**，所以拆成两层：

- **公开层**：以上 5 题、判据、参考解、内置负例全部公开可复跑，并内嵌原创 canary（`eval/canary.txt`，写入每份 `prompt.md` 与快照 `manifest.json`），用于防训练污染。
- **隐藏层**：另有一组**私有变体**（未出现在公开 `wrong/` 里的负例 + 若干「合法替代答案应仍 PASS」的正例），**只存在作者本机 `.work/eval_hidden_s5/`，不进仓库**。本地跑完后只在仓库留下 `evidence/eval_s5/hidden_commitment.json`：各私有变体的 sha256、隐藏索引哈希、公开判分器文件哈希与本地运行结果摘要。
- **外部 clone 能验证什么**：`eval/test_hidden_commitment.py` 会校验 ① 承诺清单结构完整且未被篡改（`evidence/eval_s5/public_run.json` 里记了该文件的 `hidden_commitment_sha256`）② **公开判分器文件哈希与承诺时一致**（没被偷换判分器）③ 承诺里的结果自洽。
- **外部 clone 不能做什么**：没有私有变体本体，**不能重跑隐藏层**，只能做上述一致性校验；这一点如实写在 `evidence/eval_s5/hidden_commitment.json` 的 `note` 里。
- 作者本机复核：`python eval/hidden_driver.py --verify`（需要 `.work/eval_hidden_s5/`；`--init` 由公开参考解确定性派生私有变体，`--commit` 跑并写承诺）。

## 7. 目录与文件

```
eval/
  conftest.py        pytest 离线隔离夹具（0 LLM / 0 网络 / 证据重定向 tmp）
  common.py          常量 / canary / 快照加载与 sha256 校验 / 评分汇总
  grader.py          判分 CLI（--answers <dir> | --reference）
  run_eval.py        公开层全量自检，写 evidence/eval_s5/public_run.json
  hidden_driver.py   本地私有隐藏层驱动（--init / --commit / --verify）
  negative_results_manifest.json   NEGATIVE_RESULTS.md 的机器可读断言清单
  canary.txt         原创 canary
  LICENSE            eval/ 自建双许可声明（CC BY 4.0 + MIT；非复制第三方文本）
  test_eval_cases.py            参考解 PASS / 负例 FAIL / 确定性 / CLI
  test_negative_results_evidence.py   负结果文档与磁盘证据一致性
  test_hidden_commitment.py     隐藏承诺与公开判分器哈希一致性
  cases/E1..E5/{prompt.md,snapshot/,check.py,reference.json,wrong/*.json}
```

## 8. 偏差与诚实边界

- **未收录另一毕设项目的 InfoNCE 塌缩附录**：跨项目证据不在本仓库、外部不可核验；`NEGATIVE_RESULTS.md` 只记录本项目真实负结果（N01–N12）。
- **真人盲审未做**：`evidence/eval_s5/blind_review_record.json` 如实标 `realHumanReview: false`，记录的是「全新 clone + 隔离环境按 README 复跑」的自查结果；`BLIND_REVIEW_GUIDE.md` 是留给同学复跑用的指引。
- **N03（未用球悬空被拒）** 只有报告小节记录、没有独立原始 JSON 日志，已在 `NEGATIVE_RESULTS.md` 标明 `report_section`，不伪造日志。
- 题目只覆盖本项目已有的确定性护栏（规格门 / ECO / 约束 / 制造一致性），**不是**通用编程或「模型能力排行」基准；分数不用于比较不同模型。

## 9. 复跑提示（给外部同学）

```bash
git clone https://github.com/shangww1/schematic-revision-skill.git
cd schematic-revision-skill
pip install pytest jsonschema
python -m pytest eval/ -q                     # 期望：全部通过
python eval/grader.py --reference             # 期望：total=100，cases_passed=5/5
# 时间记录/卡点模板见仓库外或 evidence/eval_s5/BLIND_REVIEW_GUIDE.md
```
