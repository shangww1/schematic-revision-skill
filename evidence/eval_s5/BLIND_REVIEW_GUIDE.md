# BLIND_REVIEW_GUIDE — 给同学的一页复跑指引（`eval/` 小基准）

> 目的：请一位没参与开发的同学，在全新环境里按 `eval/README.md` 原样复跑一遍，看看**外部人能不能跑通**、
> 花多久、卡在哪。这是**可选**的真人盲审；没有真人复跑时，`blind_review_record.json` 如实标 `realHumanReview: false`。

## 1. 准备（约 3 分钟）

```bash
git clone https://github.com/shangww1/schematic-revision-skill.git
cd schematic-revision-skill
python -m pip install pytest jsonschema      # 不需要 node / EDA / 任何模型 key
```

## 2. 跑一遍（约 1 分钟）

```bash
python -m pytest eval/ -q                     # 期望：21 passed
python eval/grader.py --reference             # 期望：total=100，cases_passed=5/5
python eval/run_eval.py --check               # 期望：CHECK OK ... reference 5/5, negatives blocked 41/41
```

## 3. 看题（可选）

- 题面与答案格式：`eval/cases/E1/prompt.md` … `E5/prompt.md`
- 总说明：`eval/README.md`
- 负结果：根目录 `NEGATIVE_RESULTS.md`

## 4. 请记下并回传这 6 项

| 项 | 你的记录 |
|---|---|
| 操作系统 + Python 版本 |  |
| 从 clone 到跑完 `pytest eval/` 的耗时 |  |
| 遇到的报错 / 卡点（原文复制） |  |
| 是否 21 passed | 是 / 否 |
| `grader.py --reference` 的 total |  |
| 哪一步最费解（文档没写清的地方） |  |

把结果发给项目作者即可（作者会把真人复跑记录补进 `evidence/eval_s5/blind_review_record.json`）。
